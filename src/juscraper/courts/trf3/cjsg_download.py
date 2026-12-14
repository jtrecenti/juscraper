"""Download da busca de jurisprudência do TRF3 (``web.trf3.jus.br/jurisprudencia``).

O portal é ASP.NET MVC com estado na sessão do servidor. A sequência é fixa:

1. ``GET home/index/{n}`` abre a sessão (cookie ``ASP.NET_SessionId``) e escolhe
   a base. A base fica gravada na sessão, não no formulário: os campos do POST
   são os mesmos nas três abas.
2. ``POST Home/ResultadoTotais`` executa a busca e responde 302 para
   ``Home/ListaResumida/1?np=0``; o ``GET`` desse redirect já é a página 1 da
   lista.
3. ``GET Home/ListaResumida/2?np=N`` traz a página N da mesma busca.

Sem o passo 1 o POST cai em ``Home/SessaoExpirada``. Por isso cada chamada de
:func:`cjsg_download_manager` usa uma ``requests.Session`` própria: duas buscas
na mesma sessão disputariam o mesmo estado no servidor.

A lista resumida já traz, para cada documento, a ementa e o inteiro teor (em
blocos ocultos), então não há uma requisição por documento. O custo de uma
busca é de três requisições fixas (o ``GET`` da aba, o ``POST`` e o ``GET`` do
redirect, que traz a página 1) mais uma por página além da primeira.
"""
from __future__ import annotations

import logging
import math
import re
from functools import partial

import requests
from bs4 import BeautifulSoup, Tag

from ...core.anti_bot import BROWSER_HEADERS
from ...core.http import RequestFn
from ...core.tls_navegador import TLSNavegadorAdapter, montar_tls_navegador, tls_navegador_disponivel
from ...utils.pagination import (
    AvisoVazio,
    ConferenciaDePaginas,
    Contagem,
    PaginaEsperada,
    Paginas,
    Retomada,
    baixar_paginas_pedidas,
    exigir_pagina,
    extract_count_with_cascade,
    maior_pagina,
)
from ...utils.texto import chave_de_comparacao
from .._pje_api.download import guarda_anti_bot
from .cjsg_parse import SELETOR_DOCUMENTO, _texto, cjsg_parse_manager
from .cjsg_schemas import InputCJSGTRF3
from .download import TRIBUNAL

logger = logging.getLogger("juscraper.trf3.cjsg")

BASE_URL = "https://web.trf3.jus.br/jurisprudencia/"
INDEX_URL = BASE_URL + "home/index/{indice}"
SEARCH_URL = BASE_URL + "Home/ResultadoTotais"
PAGE_URL = BASE_URL + "Home/ListaResumida/2"
SESSAO_EXPIRADA_PATH = "Home/SessaoExpirada"
TAMANHOS_PAGINA = (10, 30, 50)

#: Nome do perfil HTTP da busca. O manager o envia em toda requisição e o
#: client declara a política com a mesma chave em ``TRF3Scraper.perfis_http``.
PERFIL_CJSG = "cjsg"

#: Aba do portal (``home/index/{n}``) e caixas de origem de cada base. As
#: monocráticas do TRF3 e as das Turmas Recursais saem da mesma aba e se
#: separam pelas caixas ``in_juizado_trf3`` e ``in_juizado_recursal``.
BASES: dict[str, tuple[int, dict[str, str]]] = {
    "acordaos": (0, {}),
    "turmas_recursais": (1, {}),
    "monocraticas": (2, {"in_juizado_trf3": "on"}),
    "monocraticas_turmas_recursais": (2, {"in_juizado_recursal": "on"}),
}

#: Valores de ``data_tipo``. Na aba de monocráticas o rótulo do 1 é "Decisão".
DATA_TIPO = {"publicacao": "0", "julgamento": "1"}

# Cabeçalhos de navegador. O portal fica atrás do bot manager da Akamai. Na
# medição, ``requests`` sem cabeçalhos (User-Agent ``python-requests``) ficou
# com a conexão pendurada, sem resposta; com User-Agent e Accept de navegador,
# mesmo sem os Sec-Fetch-*, a aba respondeu em 0,2 s. Os Sec-Fetch-* completam
# o perfil de navegador, sem efeito medido isoladamente. São os de
# :data:`~juscraper.core.anti_bot.BROWSER_HEADERS`, menos ``Accept-Encoding`` e
# ``Connection`` (ficam os do ``requests``) e com a navegação vinda do próprio
# portal (``Sec-Fetch-Site: same-origin``).
CJSG_HEADERS: dict[str, str] = {
    **{
        chave: valor
        for chave, valor in BROWSER_HEADERS.items()
        if chave not in ("Accept-Encoding", "Connection")
    },
    "Sec-Fetch-Site": "same-origin",
}


#: Nota do timeout na abertura da busca (``GET`` da aba ou ``POST``) feita sem o TLS de navegador.
NOTA_SEM_TLS = (
    "TRF3: o portal de jurisprudência não respondeu à abertura da busca, feita com o requests, "
    "sem o TLS de navegador. Em 09/12/2026, de IP residencial, o Akamai do portal deixou sem "
    "resposta até o timeout os pedidos do requests e atendeu os do curl_cffi. Instale o extra "
    "com pip install 'juscraper[tls]'."
)


def build_cjsg_session() -> requests.Session:
    """Cria a sessão isolada de uma busca, com os cabeçalhos de navegador.

    Com o extra ``juscraper[tls]`` instalado, monta o transporte com TLS do
    Chrome (:mod:`juscraper.core.tls_navegador`). Sem ele, a sessão fica com
    o ``requests``, que o Akamai do portal deixou sem resposta até o timeout
    de IP de datacenter (15/11/2026) e também de IP residencial (09/12/2026).
    O timeout da abertura da busca sem o extra leva :data:`NOTA_SEM_TLS`
    (:func:`cjsg_download_manager`).
    """
    session = requests.Session()
    session.headers.update(CJSG_HEADERS)
    if tls_navegador_disponivel():
        montar_tls_navegador(session, [BASE_URL])
    return session


def _texto_campo(valor: str | None, molde: str) -> str:
    """Aplica o molde de campo indexado do portal, ou devolve vazio.

    O JavaScript do formulário copia o texto da opção escolhida para os campos
    ocultos nesses moldes (``((NOME)).rel.``, ``(CLASSE).dclas.``,
    ``(ORGAO).org.``); o servidor ignora o ID numérico do dropdown e pesquisa
    só esse texto.
    """
    valor = (valor or "").strip()
    return molde.format(valor) if valor else ""


# O JavaScript do formulário reescreve "1a. seção" como "1A" antes de montar o
# filtro de órgão. Medido no portal: "QUINTA TURMA - 1A" encontra documentos,
# e "QUINTA TURMA - 1A. SEÇÃO", que é o que a coluna ``orgao_julgador`` mostra
# nos acórdãos antigos, encontra zero. Mesma expressão do JS
# (``/1a\.\s+se[cç][aã]o/gi``).
_PRIMEIRA_SECAO_RE = re.compile(r"1a\.\s+se[cç][aã]o", re.IGNORECASE)


#: A mesma troca sobre a chave de comparação, já em ASCII, minúsculas e com
#: os espaços juntados (:func:`_chave_orgao`).
_PRIMEIRA_SECAO_NA_CHAVE_RE = re.compile(r"1a\. secao")


def _orgao_indexado(orgao: str | None) -> str:
    return _PRIMEIRA_SECAO_RE.sub("1A", orgao or "")


def _opcoes_orgao(html: str) -> list[tuple[str, str]]:
    """Lê as opções do dropdown ``select#orgao`` da aba: (rótulo, nome indexado).

    O rótulo é o texto exibido (``"5ª Turma"``) e o nome indexado é o
    atributo ``data-val-jef`` (``"QUINTA TURMA"``). A opção "Selecione...",
    de valor ``0``, fica de fora. Cada aba tem o seu dropdown: o das Turmas
    Recursais lista outros órgãos.
    """
    soup = BeautifulSoup(html, "html.parser")
    opcoes: list[tuple[str, str]] = []
    for opcao in soup.select("select#orgao option"):
        if str(opcao.get("value") or "").strip() in {"", "0"}:
            continue
        rotulo = opcao.get_text(" ", strip=True)
        # Todas as opções medidas têm ``data-val-jef``. Numa que não tenha, o
        # JavaScript do formulário quebraria ao montar ``hdnOrgaoJef``; o
        # rótulo nos dois campos é o que a busca mandava antes desta leitura.
        opcoes.append((rotulo, str(opcao.get("data-val-jef") or rotulo).strip()))
    return opcoes


def _chave_orgao(texto: str) -> str:
    """Forma de comparação do órgão: :func:`~juscraper.utils.texto.chave_de_comparacao` e troca de "1a. seção".

    A troca vem depois da chave, para que o valor da coluna nos acórdãos
    antigos (``"QUINTA TURMA - 1A. SEÇÃO"``), a mesma forma com ``"1ª."`` e
    o ``data-val-jef`` da opção (``"QUINTA TURMA - 1a. SEÇÃO"``) cheguem à
    mesma chave, ``"quinta turma - 1a"``.
    """
    return _PRIMEIRA_SECAO_NA_CHAVE_RE.sub("1a", chave_de_comparacao(texto))


def _campos_orgao(orgao: str | None, opcoes: list[tuple[str, str]]) -> dict[str, str]:
    """Monta ``hdnOrgao`` e ``hdnOrgaoJef`` como o navegador, a partir da opção escolhida.

    O navegador grava em ``hdnOrgao`` o rótulo da opção e em ``hdnOrgaoJef``
    o nome indexado, e o servidor junta os dois com OU. Medido em 14/10/2026,
    com "medicamento" nos acórdãos: o par ``5ª Turma``/``QUINTA TURMA`` traz
    576 documentos; o rótulo nos dois campos traz 443, e o nome indexado nos
    dois, 133. ``hdnOrgaoJef`` sozinho é ignorado, e o servidor não aceita
    mais de um nome indexado no campo, por isso o texto tem que escolher uma
    opção só.

    O texto casa com o rótulo ou com o nome indexado de uma opção, sem
    diferença de acento, caixa e espaços (:func:`_chave_orgao`).

    Args:
        orgao: ``orgao_julgador`` do modelo.
        opcoes: Opções do dropdown da aba (:func:`_opcoes_orgao`).

    Returns:
        Os dois campos da opção que casou, nos moldes do formulário. Vazio
            sem órgão, sem opções lidas da aba, ou quando o texto não casa com
            nenhuma opção: nesse caso fica o que :func:`build_cjsg_payload`
            montou, o mesmo texto nos dois campos.

    Raises:
        ValueError: O texto casa com mais de uma opção, como o rótulo
            ``"5ª Turma"``, que no portal nomeia ``QUINTA TURMA`` e
            ``QUINTA TURMA - 1a. SEÇÃO``.
    """
    if not (orgao or "").strip():
        return {}
    if not opcoes:
        # Aba sem ``select#orgao`` é layout mudado, e não texto do usuário
        # que não casa: o mesmo texto nos dois campos ainda busca, mas perde
        # o par que o navegador manda e traz menos documentos (com
        # "medicamento", 443 para ``5ª Turma`` contra 576 do site), e um
        # rótulo ambíguo deixa de levantar erro. Por isso WARNING, e não o
        # INFO do texto sem correspondência. Levantar erro aqui derrubaria
        # toda busca com órgão por uma mudança de layout que ainda deixa o
        # filtro funcionar em parte.
        logger.warning(
            "TRF3 cjsg: o formulário da aba não trouxe o dropdown de órgão; "
            "o filtro %r vai sem a tradução do formulário e pode trazer menos "
            "resultados que o site.",
            orgao,
        )
        return {}
    chave = _chave_orgao(orgao or "")
    casadas = [op for op in opcoes if chave in {_chave_orgao(op[0]), _chave_orgao(op[1])}]
    if not casadas:
        logger.info(
            "TRF3 cjsg: o órgão %r não corresponde a nenhuma opção do formulário; "
            "o texto vai como está nos dois campos do órgão.",
            orgao,
        )
        return {}
    if len(casadas) > 1:
        nomes = ", ".join(repr(nome) for _, nome in casadas)
        raise ValueError(
            f"TRF3 cjsg: o órgão {orgao!r} é ambíguo no portal: corresponde a "
            f"{len(casadas)} opções do formulário. Passe o nome indexado da "
            f"opção desejada: {nomes}."
        )
    rotulo, nome = casadas[0]
    return {
        "hdnOrgao": _texto_campo(_orgao_indexado(rotulo), "({}).org."),
        "hdnOrgaoJef": _texto_campo(_orgao_indexado(nome), "({}).org."),
    }


def _opcoes_sistema_interamericano(html: str) -> list[tuple[str, str]]:
    """Lê as opções do dropdown ``select#tema`` da aba: (nome do caso, ID).

    A opção "Selecione:", de valor vazio, fica de fora. Só a aba de acórdãos
    tem esse dropdown.
    """
    soup = BeautifulSoup(html, "html.parser")
    opcoes: list[tuple[str, str]] = []
    for opcao in soup.select("select#tema option"):
        valor = str(opcao.get("value") or "").strip()
        if valor:
            opcoes.append((opcao.get_text(" ", strip=True), valor))
    return opcoes


def _id_sistema_interamericano(nome: str, opcoes: list[tuple[str, str]]) -> str:
    """ID da opção do dropdown "Sistema Interamericano" cujo nome contém ``nome``.

    O nome completo de uma opção vale mesmo quando ele é trecho de outra; fora
    disso, o trecho tem que aparecer em uma opção só. Os dois lados se
    comparam pela :func:`~juscraper.utils.texto.chave_de_comparacao`.

    Raises:
        RuntimeError: A aba não trouxe o dropdown (layout mudado); o ID
            numérico continua aceito.
        ValueError: O trecho não aparece em nenhuma opção ou aparece em mais
            de uma. A mensagem lista as opções candidatas com o ID. O trecho
            sem letra nem número o schema já recusou.
    """
    if not opcoes:
        raise RuntimeError(
            "TRF3 cjsg: o formulário da aba não trouxe o dropdown \"Sistema "
            f"Interamericano\"; não há como achar o ID de {nome!r}. Passe o ID "
            "numérico da opção."
        )
    chave = chave_de_comparacao(nome)
    exatas = [op for op in opcoes if chave_de_comparacao(op[0]) == chave]
    casadas = exatas or [op for op in opcoes if chave in chave_de_comparacao(op[0])]
    if len(casadas) == 1:
        return casadas[0][1]
    candidatas = casadas or opcoes
    lista = "; ".join(f"{valor}: {rotulo!r}" for rotulo, valor in candidatas)
    problema = "é ambíguo: aparece em" if casadas else "não aparece em nenhuma das"
    raise ValueError(
        f"TRF3 cjsg: o caso {nome!r} {problema} {len(candidatas)} opções do "
        f"dropdown \"Sistema Interamericano\". Passe o ID ou um trecho do nome "
        f"de uma só delas: {lista}."
    )


def build_cjsg_payload(inp: InputCJSGTRF3) -> dict[str, str]:
    """Monta o corpo form-urlencoded do ``POST Home/ResultadoTotais``.

    Usa os campos e os moldes do formulário de pesquisa avançada, mas não
    reproduz tudo o que o JavaScript dele faz. ``magistrado``, ``classe`` e
    ``orgao`` vão como ``"0"`` (sem seleção no dropdown); o filtro de verdade
    viaja nos campos ocultos ``hdnMagistrado``, ``hdnClasse``, ``hdnOrgao`` e
    ``hdnOrgaoJef``. ``numclasse``, ``tema`` e ``legislacao`` só entram no
    corpo quando informados. A legislação vai só em ``legislacao``: medido em
    15/11/2026, o servidor ignora ``hdnLegislacao``, e o molde
    ``(NORMA-NÚMERO ART-x).ref.`` que o JavaScript antigo do formulário
    acrescentava à pesquisa livre não encontra nada. ``chkMostrarLista=on``
    pede a lista resumida, que já traz ementa e inteiro teor de cada
    documento.

    No órgão julgador, esta função põe o texto de ``inp`` nos dois campos,
    ``hdnOrgao`` e ``hdnOrgaoJef``, depois da mesma troca de "1a. seção" por
    "1A" que o JavaScript faz. O navegador manda nesses campos o rótulo e o
    nome indexado da opção escolhida, e essa tabela é dado do portal, que
    só chega com o formulário da aba: :func:`cjsg_download_manager` lê o
    dropdown da aba e troca os dois campos pelos da opção que casa com o
    texto (:func:`_campos_orgao`). Esta função também não aplica as
    checagens do formulário (critério obrigatório, datas); as que importam
    ficam no schema (``InputCJSGTRF3``).

    O formulário tem um só par de datas (``data_inicial`` e ``data_final``) e
    o seletor ``data_tipo``. Com data de publicação em ``inp``, o par leva as
    datas de publicação e ``data_tipo`` vale ``"0"``; nos demais casos leva as
    de julgamento e vale ``"1"``, que na aba de monocráticas é a data da
    decisão. O schema recusa os dois tipos juntos antes de a busca chegar
    aqui.

    Args:
        inp: Filtros da busca, como saem de ``apply_input_pipeline_search``.
            As datas têm que estar em ``DD/MM/AAAA``
            (``InputCJSGTRF3.BACKEND_DATE_FORMAT``): o pipeline do client as
            converte, e um modelo montado à mão (script de captura, testes)
            precisa trazê-las já nesse formato, porque esta função as copia
            sem converter. ``relator``, ``classe`` e ``orgao_julgador`` são o
            texto que o portal indexa, e não o ID do dropdown. O nome do caso
            em ``sistema_interamericano`` fica fora do corpo: só o
            formulário da aba dá o ID, e :func:`cjsg_download_manager` o
            acrescenta. ``base`` só decide as caixas de origem das
            monocráticas, porque a aba é escolhida pelo ``GET`` anterior. ``paginas`` não entra no corpo.

    Returns:
        Dicionário pronto para ``data=`` do ``requests``.
    """
    por_publicacao = bool(inp.data_publicacao_inicio or inp.data_publicacao_fim)
    data_inicial = inp.data_publicacao_inicio if por_publicacao else inp.data_julgamento_inicio
    data_final = inp.data_publicacao_fim if por_publicacao else inp.data_julgamento_fim
    orgao = _texto_campo(_orgao_indexado(inp.orgao_julgador), "({}).org.")
    payload = {
        "txtPesquisaLivre": inp.pesquisa,
        "chkAcordaos": "on",
        "chkMostrarLista": "on",
        "opcaoQtdePagina": str(inp.tamanho_pagina),
        "numero": inp.numero_processo or "",
        "magistrado": "0",
        "data_inicial": data_inicial or "",
        "data_final": data_final or "",
        "data_tipo": DATA_TIPO["publicacao" if por_publicacao else "julgamento"],
        "classe": "0",
        "orgao": "0",
        "ementa": inp.ementa or "",
        "indexacao": inp.indexacao or "",
        "hdnMagistrado": _texto_campo(inp.relator, "(({})).rel."),
        "hdnClasse": _texto_campo(inp.classe, "({}).dclas."),
        "hdnOrgao": orgao,
        "hdnOrgaoJef": orgao,
    }
    # Só os acórdãos têm estes campos (``FILTROS_SO_ACORDAOS``).
    filtros_acordaos = {
        "numclasse": _texto_campo(inp.numero_classe, "{}"),
        # O nome do caso só vira ID com o formulário da aba, no manager.
        "tema": str(inp.sistema_interamericano) if isinstance(inp.sistema_interamericano, int) else "",
        "legislacao": _texto_campo(inp.legislacao, "{}"),
    }
    payload.update({campo: valor for campo, valor in filtros_acordaos.items() if valor})
    payload.update(BASES[inp.base][1])
    return payload


_PAGINA_DA_SESSAO = PaginaEsperada(
    "TRF3",
    "cjsg",
    lambda resp: SESSAO_EXPIRADA_PATH.lower() not in resp.url.lower(),
    "a página da busca",
    "o portal respondeu com sessão expirada. A busca precisa ser refeita do início",
)


def _check_sessao(resp: requests.Response) -> None:
    exigir_pagina(resp, _PAGINA_DA_SESSAO, url=resp.url)


_TOTAL_SELECTORS = ("section.secao-total .qtd-total",)
_TOTAL_PATTERNS = (re.compile(r"^\s*(\d[\d.]*)\s*$"),)
# Contador do primeiro item da lista, "1/591)": fallback se o resumo mudar.
_CONTAGEM_SELECTORS = (f"{SELETOR_DOCUMENTO} .contagem",)
_CONTAGEM_PATTERNS = (re.compile(r"^\s*\d+\s*/\s*(\d[\d.]*)\)\s*$"),)
# O aviso só vale no lugar dos links de página, onde o portal o põe, na
# contagem e na checagem da lista.
_AVISO_VAZIO = AvisoVazio(("section.secao-paginas",), ("Nenhum Resultado Encontrado",))


# Conferida só na página sem documentos: com documento, a página é a lista.
_LISTA_SEM_DOCUMENTOS = PaginaEsperada(
    "TRF3",
    "cjsg",
    _AVISO_VAZIO.presente,
    "a lista de resultados",
    "não traz documentos nem o aviso de nenhum resultado. O portal pode estar em manutenção ou ter mudado de layout",
)


def _check_lista(html: str | Tag, url: str, *, pagina: int = 1) -> list[Tag]:
    """Devolve os documentos da página; levanta se ela não for a lista de resultados.

    O portal responde 200 também quando devolve outra coisa no lugar da lista
    (o formulário de busca, uma página de manutenção). Sem esta checagem essa
    resposta chegaria ao parser, que não acha documento nenhum e devolve o
    mesmo DataFrame vazio de uma busca sem resultados. A lista é reconhecida
    por ter ao menos um documento ou o aviso de nenhum resultado no lugar dos
    links de página (``section.secao-paginas``); a frase em outro lugar da
    página não conta. Se o aviso combina com a busca (a página pedida dentro
    do total tem que trazer documento), quem confere é a
    :class:`~juscraper.utils.pagination.ConferenciaDePaginas`
    da busca, em :func:`cjsg_download_manager`.

    Args:
        html: Corpo da resposta, ou a página já lida (``Tag``).
        url: Endereço da resposta, citado na mensagem de erro.
        pagina: Número da página, para a mensagem.

    Returns:
        Os documentos (``li.acordao-retorno``); ``[]`` na página com o aviso.

    Raises:
        PaginaInesperadaError: A página não traz documentos nem o aviso de
            nenhum resultado. Herda de ``RuntimeError``.
    """
    soup = html if isinstance(html, Tag) else BeautifulSoup(html, "html.parser")
    documentos: list[Tag] = soup.select(SELETOR_DOCUMENTO)
    if not documentos:
        exigir_pagina(soup, _LISTA_SEM_DOCUMENTOS, pagina=pagina, url=url)
    return documentos


def _chaves(documentos: list[Tag]) -> list[tuple[str | None, str | None]]:
    """``(processo, contador "i/TOTAL)")`` de cada documento, para a conferência de repetição.

    O contador é a posição do documento na busca inteira, e o processo
    distingue os documentos da página que perdeu o contador. O documento sem
    os dois fica de fora, para que o markup novo não faça páginas diferentes
    passarem por repetidas.
    """
    chaves = [
        (_texto(documento.select_one("div.processo > span.info")), _texto(documento.select_one(".contagem")))
        for documento in documentos
    ]
    return [chave for chave in chaves if chave != (None, None)]


def cjsg_n_results(html: str | Tag) -> int | None:
    """Extrai o total de documentos da busca a partir de uma página da lista.

    Lê o resumo ``N ~ TOTAL`` (``section.secao-total``) e, se ele faltar, o
    contador ``i/TOTAL)`` do primeiro item. Página com "Nenhum Resultado
    Encontrado" vale 0. Devolve ``None`` quando nenhum formato casa. Aceita a
    página já lida (``Tag``), que não é alterada.
    """
    soup = html if isinstance(html, Tag) else BeautifulSoup(html, "html.parser")
    total = extract_count_with_cascade(
        soup,
        css_selectors=_TOTAL_SELECTORS,
        regex_patterns=_TOTAL_PATTERNS,
    )
    if total is not None:
        return total
    return extract_count_with_cascade(
        soup,
        css_selectors=_CONTAGEM_SELECTORS,
        regex_patterns=_CONTAGEM_PATTERNS,
        aviso_vazio=_AVISO_VAZIO,
    )


def _total_de_paginas(paginas: Paginas | None, n_paginas: int | None) -> int:
    """O total de páginas que corta a seleção, para :func:`baixar_paginas_pedidas`.

    Com o total lido, as páginas além dele vão para o log, sem requisição: o
    portal não tem o que devolver para elas. ``n_paginas=None`` só chega aqui
    para uma primeira página que já passou por :func:`_check_lista` e traz
    documentos, mas cujo resumo e contador não foram lidos: o pedido explícito
    é mantido sem corte (o total vale a maior página pedida), e cada página
    baixada passa pela mesma checagem.

    Raises:
        ValueError: ``paginas=None`` sem o total, que não diz até onde ir.
    """
    if n_paginas is not None:
        return max(n_paginas, 1)
    if paginas is None:
        raise ValueError(
            "TRF3 cjsg: a primeira página traz documentos, mas o total de "
            "resultados não pôde ser lido; passe 'paginas' explicitamente."
        )
    return maior_pagina(paginas)


def cjsg_download_manager(
    inp: InputCJSGTRF3,
    *,
    request_fn: RequestFn,
    session: requests.Session,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list[str]:
    """Executa uma busca e devolve o HTML das páginas pedidas da lista resumida.

    O modelo é a fonte única da busca: dele saem o corpo do POST
    (:func:`build_cjsg_payload`), a aba aberta no ``GET`` inicial, as páginas
    pedidas e o tamanho de página que converte o total de documentos em total
    de páginas. Assim o tamanho enviado ao portal e o usado na conta não têm
    como divergir. Com ``orgao_julgador``, o formulário devolvido pelo ``GET``
    da aba dá o par de rótulo e nome indexado que o navegador mandaria
    (:func:`_campos_orgao`), sem requisição a mais; com o nome do caso em
    ``sistema_interamericano``, o mesmo formulário dá o ID da opção
    (:func:`_id_sistema_interamericano`).

    Args:
        inp: Filtros da busca, como saem de ``apply_input_pipeline_search``.
            ``paginas`` é 1-based, e ``None`` baixa todas.
        request_fn: ``HTTPScraper._request_with_retry`` do client. Recebe
            ``perfil=PERFIL_CJSG`` em toda requisição.
        session: Sessão isolada da busca (:func:`build_cjsg_session`).
        sleep_time: Pausa, em segundos, entre páginas.
        retomada: Pasta da coleta retomável, aberta pelo client; com ela, cada
            página lida vai para a pasta e o retorno é vazio.

    Returns:
        Lista de HTML, uma entrada por página baixada, na ordem pedida. A
            página 1 vem da resposta do próprio POST; se ela não foi pedida, é
            descartada.

    Raises:
        BotChallengeBlockedError: 403 do Akamai (``Access Denied`` ou sensor
            de bot); sem retry, porque o bloqueio vale para o IP inteiro.
        requests.Timeout: O portal não respondeu depois das tentativas do
            perfil ``cjsg``. Na abertura da busca (``GET`` da aba ou
            ``POST``), numa sessão sem o TLS de navegador, o erro leva
            :data:`NOTA_SEM_TLS`, que manda instalar ``juscraper[tls]``.
        PaginaInesperadaError: O portal redirecionou para a página de sessão
            expirada, ou respondeu 200 com uma página que não é a lista de
            resultados (formulário de busca, manutenção); vale para a primeira
            página e para as seguintes. Da página 2 em diante, também quando a
            página traz o aviso de nenhum resultado e o total lido na primeira
            é maior que zero. Na página 1 de uma busca de várias páginas,
            também quando ela não traz ``tamanho_pagina`` documentos. Herda
            de ``RuntimeError``, o erro levantado antes dela.
        RuntimeError: ``sistema_interamericano`` traz o nome do caso e a aba
            não tem o dropdown.
        ValueError: ``orgao_julgador`` corresponde a mais de uma opção do
            dropdown da aba; o nome do caso em ``sistema_interamericano``
            não corresponde a uma opção só; ou ``paginas=None`` e a primeira página traz
            documentos, mas o total de resultados não pôde ser lido.
    """
    payload = build_cjsg_payload(inp)
    index_url = INDEX_URL.format(indice=BASES[inp.base][0])
    comum = {"session": session, "perfil": PERFIL_CJSG, "on_response": partial(guarda_anti_bot, tribunal=TRIBUNAL)}

    try:
        aba = request_fn("GET", index_url, **comum)
        aba.encoding = "utf-8"
        if inp.orgao_julgador:
            payload.update(_campos_orgao(inp.orgao_julgador, _opcoes_orgao(aba.text)))
        caso = inp.sistema_interamericano
        if isinstance(caso, str) and caso.strip():
            payload["tema"] = _id_sistema_interamericano(caso, _opcoes_sistema_interamericano(aba.text))
        resp = request_fn(
            "POST",
            SEARCH_URL,
            data=payload,
            headers={"Referer": index_url, "Origin": "https://web.trf3.jus.br"},
            **comum,
        )
    except requests.Timeout as exc:
        # Sem o TLS de navegador, o Akamai deixa o pedido sem resposta: o erro
        # diz como instalar o extra. Com o extra, o erro sobe como veio.
        if not isinstance(session.get_adapter(index_url), TLSNavegadorAdapter):
            exc.add_note(NOTA_SEM_TLS)
        raise
    resp.encoding = "utf-8"
    _check_sessao(resp)
    primeira = resp.text
    # Uma leitura só da página 1, para a checagem da lista e o total.
    sopa_1 = BeautifulSoup(primeira, "html.parser")
    # Antes de ler o total: uma página que não é a lista também não tem total,
    # e o erro dela é mais específico que o de total ilegível.
    documentos = _check_lista(sopa_1, resp.url)

    total = cjsg_n_results(sopa_1)
    n_paginas = _total_de_paginas(
        inp.paginas_normalizadas, None if total is None else math.ceil(total / inp.tamanho_pagina)
    )
    # Uma conferência para a busca inteira: guarda os documentos de cada página
    # e levanta na que repete outra. Com o total lido, toda página que chega a
    # ``buscar`` está dentro dele e tem que trazer documento. Com o total
    # ilegível, a página pode estar além do fim da busca, e o aviso de nenhum
    # resultado continua aceito. Com ele, a página 1 de uma busca de várias
    # páginas tem de trazer ``tamanho_pagina`` documentos.
    conferencia = ConferenciaDePaginas(
        "TRF3",
        n_pags=None if total is None else n_paginas,
        n_resultados=total,
        itens="documentos",
        resultados_por_pagina=inp.tamanho_pagina,
    )
    conferencia.conferir(1, len(documentos), chaves=_chaves(documentos), url=resp.url)

    def buscar(pagina: int) -> str:
        page = request_fn("GET", PAGE_URL, params={"np": pagina}, **comum)
        page.encoding = "utf-8"
        _check_sessao(page)
        documentos = _check_lista(page.text, page.url, pagina=pagina)
        conferencia.conferir(pagina, len(documentos), chaves=_chaves(documentos), url=page.url)
        return page.text

    # A página 1 é a resposta do POST, que abre a busca; ela vai ao laço comum
    # em ``pagina_1`` e só entra no retorno se foi pedida. Sem ``itens_da_pagina``,
    # o laço não confere: a conferência da busca é a de ``buscar``.
    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        buscar,
        Contagem(n_pags=n_paginas, n_resultados=total),
        tribunal="TRF3",
        ler_parcial=cjsg_parse_manager,
        sleep_time=sleep_time,
        pagina_1=primeira,
        retomada=retomada,
    )
