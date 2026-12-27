"""Download da busca de jurisprudência do TRF3 (``web.trf3.jus.br/jurisprudencia``).

O portal guarda a busca na sessão do servidor: ``GET home/index/{n}`` abre a
sessão e escolhe a aba (base), ``POST Home/ResultadoTotais`` busca e redireciona
para a página 1, e ``GET Home/ListaResumida/2?np=N`` traz a página N. Por isso
cada busca usa uma ``requests.Session`` própria. A lista resumida já traz a
ementa e o inteiro teor de cada documento.
"""
from __future__ import annotations

import logging
import math
import re
from collections.abc import Hashable, Iterator
from contextlib import contextmanager
from functools import partial

from juscraper.common.sob_demanda import requests

from ...common.opcoes import Opcao, Opcoes
from ...common.texto import chave_de_comparacao
from ...core.anti_bot import BROWSER_HEADERS
from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ...core.http import RequestFn
from ...core.sessao import nova_sessao
from ...core.tls import TLSNavegadorAdapter, montar_tls_navegador, tls_navegador_disponivel
from ...utils.pagination import (
    AvisoVazio,
    ConferenciaDePaginas,
    Contagem,
    PaginaEsperada,
    Paginas,
    Retomada,
    baixar_paginas_pedidas,
    coleta_completa,
    exigir_pagina,
    extract_count_with_cascade,
    maior_pagina,
)
from ...utils.pagination.chaves import chave_canonica
from ...utils.pagination.conferencia import ItensDaPagina
from ...utils.pagination.laco import OpcoesDoLaco
from .._pje_api.download import guarda_anti_bot
from .cjsg_parse import SELETOR_DOCUMENTO, _texto, cjsg_parse_manager
from .cjsg_schemas import InputCJSGTRF3

logger = logging.getLogger("juscraper.trf3.cjsg")

PORTAL_URL = "https://web.trf3.jus.br/"
BASE_URL = PORTAL_URL + "jurisprudencia/"
INDEX_URL = BASE_URL + "home/index/{indice}"
SEARCH_URL = BASE_URL + "Home/ResultadoTotais"
PAGE_URL = BASE_URL + "Home/ListaResumida/2"
SESSAO_EXPIRADA_PATH = "Home/SessaoExpirada"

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

# Sem User-Agent e Accept de navegador, o Akamai do portal deixa a conexão sem resposta.
CJSG_HEADERS: dict[str, str] = {**BROWSER_HEADERS, "Sec-Fetch-Site": "same-origin"}

#: Nota do timeout na abertura da busca (``GET`` da aba ou ``POST``) ou no download do acórdão, sem o TLS de navegador.
NOTA_SEM_TLS = (
    "TRF3: o portal de jurisprudência não respondeu ao pedido, feito com o requests, "
    "sem o TLS de navegador. Em 09/12/2026, de IP residencial, o Akamai do portal deixou sem "
    "resposta até o timeout os pedidos do requests e atendeu os do curl_cffi. Instale o extra "
    "com pip install 'juscraper[tls]'."
)


@contextmanager
def nota_sem_tls(session: requests.Session, url: str) -> Iterator[None]:
    """Põe :data:`NOTA_SEM_TLS` no timeout do bloco, se ``session`` pede ``url`` sem o TLS de navegador.

    Sem ele, o Akamai deixa o pedido sem resposta: o erro diz como instalar o
    extra. Com o extra, o erro sobe como veio.
    """
    try:
        yield
    except requests.Timeout as exc:
        if not isinstance(session.get_adapter(url), TLSNavegadorAdapter):
            exc.add_note(NOTA_SEM_TLS)
        raise


def build_cjsg_session() -> requests.Session:
    """Cria a sessão isolada de uma busca, com cabeçalhos de navegador.

    Com o extra ``juscraper[tls]``, usa o TLS do Chrome, sem o qual o Akamai do
    portal deixa os pedidos sem resposta.
    """
    session = nova_sessao()
    session.headers.update(CJSG_HEADERS)
    if tls_navegador_disponivel():
        montar_tls_navegador(session, [PORTAL_URL])
    return session


def _texto_campo(valor: str | None, molde: str) -> str:
    """Aplica o molde de campo indexado (como ``(ORGAO).org.``); vazio sem valor.

    O servidor ignora o ID do dropdown e pesquisa só o texto nesse molde.
    """
    valor = (valor or "").strip()
    return molde.format(valor) if valor else ""


# Como o JS do formulário, troca "1a. seção" por "1A" no órgão: o portal acha
# "QUINTA TURMA - 1A" e não "QUINTA TURMA - 1A. SEÇÃO" (forma da coluna nos acórdãos antigos).
_PRIMEIRA_SECAO_RE = re.compile(r"1a\.\s+se[cç][aã]o", re.IGNORECASE)


#: A mesma troca sobre a chave de comparação (:func:`_chave_orgao`).
_PRIMEIRA_SECAO_NA_CHAVE_RE = re.compile(r"1a\. secao")


def _orgao_indexado(orgao: str | None) -> str:
    return _PRIMEIRA_SECAO_RE.sub("1A", orgao or "")


def _opcoes_orgao(html: str) -> list[tuple[str, str]]:
    """Lê as opções do ``select#orgao`` da aba: (rótulo, nome indexado em ``data-val-jef``)."""
    doc = parse_html(html)
    opcoes: list[tuple[str, str]] = []
    for opcao in css_select(doc, "select#orgao option"):
        if (opcao.get("value") or "").strip() in {"", "0"}:
            continue
        rotulo = element_text(opcao, " ", strip=True)
        # Sem ``data-val-jef``, o rótulo vai nos dois campos.
        opcoes.append((rotulo, (opcao.get("data-val-jef") or rotulo).strip()))
    return opcoes


def _chave_orgao(texto: str) -> str:
    """Chave de comparação do órgão, com "1a. seção" trocada por "1a" depois da chave.

    Assim ``"QUINTA TURMA - 1A. SEÇÃO"`` e ``"QUINTA TURMA - 1ª. SEÇÃO"`` chegam a ``"quinta turma - 1a"``.
    """
    return _PRIMEIRA_SECAO_NA_CHAVE_RE.sub("1a", chave_de_comparacao(texto))


def _campos_orgao(orgao: str | None, opcoes: list[tuple[str, str]]) -> dict[str, str]:
    """Monta ``hdnOrgao`` (rótulo) e ``hdnOrgaoJef`` (nome indexado) da opção que casa com ``orgao``.

    O servidor junta os dois campos com OU: com "medicamento", o par
    ``5ª Turma``/``QUINTA TURMA`` traz 576 acórdãos, e o rótulo ou o nome
    indexado sozinho, 443 e 133. O campo aceita um nome indexado só, então o
    texto escolhe uma opção, pela regra de :class:`~juscraper.common.opcoes.Opcoes`,
    sem diferença de acento, caixa e espaços.

    Args:
        orgao: ``orgao_julgador`` do modelo.
        opcoes: Opções do dropdown da aba (:func:`_opcoes_orgao`).

    Returns:
        Os dois campos; vazio sem órgão, sem opções ou sem correspondência,
            casos em que fica o texto montado por :func:`build_cjsg_payload`.

    Raises:
        ValueError: O texto casa com mais de uma opção.
    """
    if not (orgao or "").strip():
        return {}
    if not opcoes:
        # Layout mudado: o filtro ainda funciona em parte, com menos documentos. WARNING, e não erro.
        logger.warning(
            "TRF3 cjsg: o formulário da aba não trouxe o dropdown de órgão; "
            "o filtro %r vai sem a tradução do formulário e pode trazer menos "
            "resultados que o site.",
            orgao,
        )
        return {}
    do_formulario = Opcoes(
        [Opcao(nome, (rotulo, nome), apelidos=(rotulo,)) for rotulo, nome in opcoes],
        rotulo="TRF3 cjsg",
        filtro="orgao_julgador",
        onde="no formulário da aba",
        chave=_chave_orgao,
    )
    casada = do_formulario.procurar(orgao or "")
    if casada is None:
        logger.info(
            "TRF3 cjsg: o órgão %r não corresponde a nenhuma opção do formulário; "
            "o texto vai como está nos dois campos do órgão.",
            orgao,
        )
        return {}
    rotulo, nome = casada
    return {
        "hdnOrgao": _texto_campo(_orgao_indexado(rotulo), "({}).org."),
        "hdnOrgaoJef": _texto_campo(_orgao_indexado(nome), "({}).org."),
    }


def _opcoes_sistema_interamericano(html: str) -> list[tuple[str, str]]:
    """Lê as opções do ``select#tema`` (só na aba de acórdãos): (nome do caso, ID)."""
    doc = parse_html(html)
    opcoes: list[tuple[str, str]] = []
    for opcao in css_select(doc, "select#tema option"):
        valor = (opcao.get("value") or "").strip()
        if valor:
            opcoes.append((element_text(opcao, " ", strip=True), valor))
    return opcoes


def _id_sistema_interamericano(nome: str, opcoes: list[tuple[str, str]]) -> str:
    """ID da opção do dropdown "Sistema Interamericano" cujo nome contém ``nome``.

    O nome completo de uma opção prevalece mesmo sendo trecho de outra; fora
    disso, o trecho tem que aparecer em uma opção só
    (:class:`~juscraper.common.opcoes.Opcoes` com ``por_trecho``).

    Raises:
        RuntimeError: A aba não trouxe o dropdown.
        ValueError: O trecho não aparece em nenhuma opção ou aparece em mais
            de uma; a mensagem lista as opções.
    """
    if not opcoes:
        raise RuntimeError(
            "TRF3 cjsg: o formulário da aba não trouxe o dropdown \"Sistema "
            f"Interamericano\"; não há como achar o ID de {nome!r}. Passe o ID "
            "numérico da opção."
        )
    return Opcoes(
        [Opcao(rotulo, valor) for rotulo, valor in opcoes],
        rotulo="TRF3 cjsg",
        filtro="sistema_interamericano",
        onde='no dropdown "Sistema Interamericano"',
        por_trecho=True,
        dica="Passe o ID ou um trecho do nome de uma só delas: "
        + "; ".join(f"{valor}: {rotulo!r}" for rotulo, valor in opcoes)
        + ".",
        com_valor=True,
    ).valor(nome)


def build_cjsg_payload(inp: InputCJSGTRF3) -> dict[str, str]:
    """Monta o corpo form-urlencoded do ``POST Home/ResultadoTotais``.

    Os dropdowns vão como ``"0"`` e o filtro viaja nos campos ocultos
    (``hdnMagistrado``, ``hdnClasse``, ``hdnOrgao``, ``hdnOrgaoJef``), nos
    moldes do formulário. A legislação vai só em ``legislacao``, porque o
    servidor ignora ``hdnLegislacao``. O único par de datas leva as de
    publicação (``data_tipo`` ``"0"``), se houver, ou as de julgamento
    (``"1"``). O par de órgão da opção e o ID do caso em
    ``sistema_interamericano`` dependem do formulário da aba e ficam com
    :func:`cjsg_download_manager`.

    Args:
        inp: Filtros da busca, com as datas já em ``DD/MM/AAAA``.

    Returns:
        Dicionário pronto para ``data=`` do ``requests``.
    """
    por_publicacao = inp.por_publicacao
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
    payload.update(BASES[inp.base_do_portal][1])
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


def _check_lista(html: str | HtmlElement, url: str, *, pagina: int = 1) -> list[HtmlElement]:
    """Devolve os documentos da página; levanta se ela não for a lista de resultados.

    O portal responde 200 também com o formulário ou uma página de manutenção,
    que o parser leria como busca vazia. É lista a página com documentos ou com
    o aviso de nenhum resultado em ``section.secao-paginas``.

    Raises:
        PaginaInesperadaError: A página não traz documentos nem o aviso.
    """
    doc = parse_html(html)
    documentos = css_select(doc, SELETOR_DOCUMENTO)
    if not documentos:
        exigir_pagina(doc, _LISTA_SEM_DOCUMENTOS, pagina=pagina, url=url)
    return documentos


def _chaves(documentos: list[HtmlElement]) -> list[tuple[str | None, str | None]]:
    """``(processo, contador "i/TOTAL)")`` de cada documento que tem algum dos dois, para achar página repetida."""
    chaves = [
        (_texto(css_first(documento, "div.processo > span.info")), _texto(css_first(documento, ".contagem")))
        for documento in documentos
    ]
    return [chave for chave in chaves if chave != (None, None)]


def _itens(documentos: list[HtmlElement]) -> ItensDaPagina:
    """Quantos são os documentos da página e a chave de cada um, para o aviso do que veio em duas páginas.

    O portal não dá código à decisão, e um processo tem várias: a chave é o texto dela sem o contador "i/TOTAL)",
    que é a posição na busca e muda quando a mesma decisão volta noutra página. Sem o processo, o markup é outro,
    e a chave sai ``None``.
    """
    return len(documentos), [_chave_sem_a_posicao(documento) for documento in documentos]


def _chave_sem_a_posicao(documento: HtmlElement) -> Hashable:
    if css_first(documento, "div.processo > span.info") is None:
        return None
    texto = _texto(documento) or ""
    contador = _texto(css_first(documento, ".contagem"))
    if contador:
        texto = texto.replace(contador, "", 1)
    return chave_canonica(" ".join(texto.split()))


def cjsg_n_results(html: str | HtmlElement) -> int | None:
    """Total de documentos da busca, pelo resumo ``section.secao-total`` ou pelo contador do primeiro item.

    O aviso de nenhum resultado vale 0; ``None`` quando nenhum formato casa.
    """
    doc = parse_html(html)
    total = extract_count_with_cascade(
        doc,
        css_selectors=_TOTAL_SELECTORS,
        regex_patterns=_TOTAL_PATTERNS,
    )
    if total is not None:
        return total
    return extract_count_with_cascade(
        doc,
        css_selectors=_CONTAGEM_SELECTORS,
        regex_patterns=_CONTAGEM_PATTERNS,
        aviso_vazio=_AVISO_VAZIO,
    )


def _total_de_paginas(paginas: Paginas | None, n_paginas: int | None) -> int:
    """Total de páginas que corta a seleção; sem o total lido, a maior página pedida.

    Raises:
        ValueError: ``paginas=None`` sem o total lido.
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

    O formulário do ``GET`` da aba dá, sem requisição a mais, o par do órgão
    julgador (:func:`_campos_orgao`) e o ID do caso em ``sistema_interamericano``.

    Args:
        inp: Filtros da busca numa instância só (``InputCJSGTRF3.por_instancia``); ``paginas`` é 1-based, e ``None``
            baixa todas.
        request_fn: ``HTTPScraper._request_with_retry`` do client.
        session: Sessão isolada da busca (:func:`build_cjsg_session`).
        sleep_time: Pausa, em segundos, entre páginas.
        retomada: Pasta da coleta retomável; com ela, as páginas vão para a
            pasta e o retorno é vazio.

    Returns:
        HTML de cada página baixada, na ordem pedida.

    Raises:
        BotChallengeBlockedError: 403 do Akamai.
        requests.Timeout: O portal não respondeu; sem o TLS de navegador, o erro
            leva :data:`NOTA_SEM_TLS`.
        PaginaInesperadaError: Sessão expirada, página que não é a lista ou
            página que não combina com o total da busca.
        RuntimeError: Nome do caso em ``sistema_interamericano`` e aba sem o dropdown.
        ValueError: Órgão ou caso ambíguo, ou ``paginas=None`` sem o total lido.
    """
    if coleta_completa(retomada, inp.paginas_normalizadas, None):
        return []
    payload = build_cjsg_payload(inp)
    index_url = INDEX_URL.format(indice=BASES[inp.base_do_portal][0])
    comum = {"session": session, "perfil": PERFIL_CJSG, "on_response": partial(guarda_anti_bot, tribunal="TRF3")}

    with nota_sem_tls(session, index_url):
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
    resp.encoding = "utf-8"
    _check_sessao(resp)
    primeira = resp.text
    # Uma leitura só da página 1, para a checagem da lista e o total.
    sopa_1 = parse_html(primeira)
    # Antes de ler o total: uma página que não é a lista também não tem total,
    # e o erro dela é mais específico que o de total ilegível.
    documentos = _check_lista(sopa_1, resp.url)

    total = cjsg_n_results(sopa_1)
    n_paginas = _total_de_paginas(
        inp.paginas_normalizadas, None if total is None else math.ceil(total / inp.tamanho_pagina)
    )
    # Uma conferência para a busca inteira: levanta na página repetida e, com o
    # total lido, na página vazia dentro dele.
    conferencia = ConferenciaDePaginas(
        "TRF3",
        n_pags=None if total is None else n_paginas,
        n_resultados=total,
        itens="documentos",
        resultados_por_pagina=inp.tamanho_pagina,
    )
    conferencia.conferir(1, len(documentos), chaves=_chaves(documentos), url=resp.url)
    # Lidos com a página, para o laço não abrir o HTML outra vez; saem daqui quando ele os confere.
    itens = {primeira: _itens(documentos)}

    def buscar(pagina: int) -> str:
        page = request_fn("GET", PAGE_URL, params={"np": pagina}, **comum)
        page.encoding = "utf-8"
        _check_sessao(page)
        documentos = _check_lista(page.text, page.url, pagina=pagina)
        conferencia.conferir(pagina, len(documentos), chaves=_chaves(documentos), url=page.url)
        html = page.text
        itens[html] = _itens(documentos)
        return html

    # A página 1 é a resposta do POST e só entra no retorno se foi pedida.
    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        buscar,
        Contagem(n_pags=n_paginas, n_resultados=total),
        OpcoesDoLaco(
            tribunal="TRF3",
            ler_parcial=cjsg_parse_manager,
            sleep_time=sleep_time,
            pagina_1=primeira,
            itens_da_pagina=itens.pop,
            # Sem o total lido, o de páginas é o que se pediu, e a página vazia pode ser o fim da busca.
            aceita_vazia=lambda _pagina, _html: total is None,
            itens="decisões",
            retomada=retomada,
        ),
    )
