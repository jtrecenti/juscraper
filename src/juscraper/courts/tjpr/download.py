"""Baixa o HTML da pesquisa de jurisprudência do TJPR."""

from __future__ import annotations

import functools
import re
import unicodedata
from collections.abc import Callable
from urllib.parse import urlencode

from juscraper.common.avisos import avisar
from juscraper.common.contagem_previa import contando, ressalvar
from juscraper.common.sob_demanda import pd
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.html import (
    HtmlElement,
    anexar_json,
    css_first,
    css_select,
    element_text,
    fragmentos_html,
    parse_html,
)
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import (
    Contagem,
    Retomada,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    exigir_pagina,
    extract_count_with_cascade,
    menor_pagina,
    parse_page_number,
)

from ...utils.pagination.laco import OpcoesDoLaco
from .inteiro_teor import escapar_soltos, ler_textos, pedir_selecionadas
from .parse import ID_DAS_EMENTAS, ID_DOS_TEXTOS, PAGINA_DE_RESULTADOS, EmentaCortada, ementas_cortadas
from .schemas import InputCJSGTJPR

BASE_URL = "https://portal.tjpr.jus.br/jurisprudencia/"
SEARCH_URL = "https://portal.tjpr.jus.br/jurisprudencia/publico/pesquisa.do"
# O "Leia mais.." chama ``insereTextoCompleto`` (linhas do TJ) ou
# ``insereTextoCompletoCidh`` (linhas da Corte IDH) em ``js/jurisprudencia.js``,
# e os dois buscam o texto neste endpoint. O ``actionType=exibirTextoCompleto``
# em ``pesquisa.do`` devolve a página do portal com o menu da intranet.
VISUALIZAR_URL = "https://portal.tjpr.jus.br/jurisprudencia/publico/visualizarDecisao.do"
# O portal devolve 50 linhas por página qualquer que seja o ``pageSize``
# enviado, e usa o ``pageSize`` só para desenhar o rótulo "exibindo de X até
# Y" e o link "Última Página". Com 10, o link apontava 5 vezes mais páginas
# do que existem, e as excedentes voltavam vazias (sondagem ao vivo de
# 2026-10, "comodato": 4795 registros, link 480, página 97 vazia).
#
# As 50 linhas somam duas fontes, a jurisprudência do TJ e os registros da
# Corte IDH, e a contagem de ``.navLeft`` é a soma das duas (410507 + 107 =
# 410614 no sample de várias páginas). Nos samples, cada página traz até 10
# registros da Corte IDH e o TJ completa as 50: 40 + 10 nas páginas 1 e 2, e
# 43 + 7 num sample anterior, de busca com só 7 registros da Corte IDH.
# Depois que a Corte IDH acaba, o TJ continua do registro em que parou, e por
# isso ``ceil(N / 50)`` cobre a busca inteira. Sondagem ao vivo de 2026-10,
# "dano moral" (411844 do TJ + 107 da Corte IDH): página 11 com TJ 401 a 443
# e Corte IDH 101 a 107, página 12 com TJ 444 a 493, página 8240 com só o
# último registro e página 8241 vazia. Se o portal mudar essa divisão, o
# sintoma é a última página calculada vir cheia. Por padrão o parser descarta
# as linhas da Corte IDH (``parse._parse_row``), então a página rende menos de 50.
RESULTS_PER_PAGE = 50

_PAGE_NUMBER_RE = re.compile(r"\['pageNumber'\]\.value='([^']*)'")
# Cascata da contagem: o rótulo "394770 registro(s) encontrado(s)" fica em
# ``#navigator .navLeft``. O HTML da página só entra (``fallback_html``)
# quando o seletor não casa nenhum elemento com texto, e lá a expressão
# "registro(s) encontrado(s)" continua específica. Se o seletor casar um
# elemento cujo texto a regex não reconhece, a contagem vem ``None`` e
# ``resolve_total_pages`` levanta.
_COUNT_SELECTORS = ("#navigator .navLeft",)
_COUNT_PATTERNS = (re.compile(r"([\d.]+)\s*registro\(s\)\s*encontrado", re.IGNORECASE),)
# A caixa de seleção de cada linha: ``idsSelecionados`` nas do TJ e
# ``idsSelecionadosCidh`` nas da Corte IDH, com o id do registro no ``value``.
_LINHA_RE = re.compile(r'<input[^>]*name="(idsSelecionados(?:Cidh)?)"[^>]*value="([^"]*)"')


def _linhas(html: str) -> tuple[int, list[tuple[str, str]]]:
    """As linhas de uma página de resultados, do TJ e da Corte IDH, e o ``(fonte, id)`` de cada uma."""
    linhas = _LINHA_RE.findall(html)
    return len(linhas), linhas


def populate_session(request_fn: RequestFn, home_url: str) -> None:
    """Abre a home do TJPR para o ``JSESSIONID`` ficar nos cookies da sessão.

    O token ``tjpr.url.crypto`` que a home traz não é usado. A falha do ``GET``
    sobe de ``request_fn``, que já chama ``raise_for_status``.
    """
    request_fn("GET", home_url, perfil="cjsg")


# Cabeçalhos do XHR do portal (``x-prototype-version``, ``x-requested-with``).
# ``JSESSIONID`` vai no cookie jar preenchido por :func:`populate_session`.
_XHR_HEADERS = {
    'accept': 'text/javascript, text/html, application/xml, text/xml, */*',
    'accept-language': 'pt-BR,pt;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6',
    'cache-control': 'no-cache',
    'pragma': 'no-cache',
    'referer': f"{SEARCH_URL}?actionType=pesquisar",
    'x-prototype-version': '1.5.1.1',
    'x-requested-with': 'XMLHttpRequest',
}


# Marcação de página, que o texto da ementa não traz: só o ``<span>`` do destaque.
_TAGS_DE_PAGINA = frozenset({"html", "head", "body", "title", "script", "form", "table", "div"})


def _e_pagina(bruto: str) -> bool:
    return any(
        isinstance(f, HtmlElement) and any(el.tag in _TAGS_DE_PAGINA for el in f.iter()) for f in fragmentos_html(bruto)
    )


def _texto_da_ementa(bruto: str) -> str:
    """O texto da ementa, sem o destaque.

    O termo buscado vem em ``<span class='high'>``, às vezes no meio da palavra
    ("<span>DANO</span>S MORAIS"); por isso não há separador entre os nós.
    """
    fragmentos = fragmentos_html(escapar_soltos(bruto))
    return "".join(f if isinstance(f, str) else f"{element_text(f)}{f.tail or ''}" for f in fragmentos).strip()


def get_ementa_completa(request_fn: RequestFn, action_type: str, id_registro: str, criterio: str) -> str | None:
    """Busca o texto completo de uma ementa cortada em "Leia mais..", num pedido só dela.

    ``action_type`` é ``"exibirTextoCompleto"`` nas linhas do TJ e
    ``"exibirTextoCompletoCidh"`` nas da Corte IDH. A resposta é texto puro,
    com quebras de linha próprias. O ``criterio`` só muda o destaque, que sai.
    ``None`` é a resposta vazia, do id que o portal não conhece: o parser avisa,
    e a ementa fica como a lista a traz.

    Raises:
        PaginaInesperadaError: O portal respondeu com uma página, como a da
            intranet ou a de erro, no lugar do texto.
    """
    # ``params`` codifica o termo: "&" ou "#" num f-string cortariam o ``criterio``.
    params = {"actionType": action_type, "idProcesso": id_registro, "criterio": criterio}
    resp = request_fn("GET", VISUALIZAR_URL, params=params, headers=_XHR_HEADERS, perfil="ementa")
    if _e_pagina(resp.text):
        raise PaginaInesperadaError(
            f"TJPR: {action_type} de {id_registro!r} trouxe uma página do portal, e não o texto da ementa.",
            tribunal="TJPR",
            etapa="ementa completa",
            url=VISUALIZAR_URL,
        )
    return _texto_da_ementa(resp.text) or None


# A ementa na página das selecionadas; o ``div`` seguinte, com a referência, marca o fim dela.
_EMENTA_RE = re.compile(r'<div id="ementa(\d+)">(.*?)</div>\s*<div[^>]*id="ementaRef', re.DOTALL)
# Só os brancos ASCII, como o portal: o espaço estreito (U+202F), comum nas ementas, ele deixa como está.
_BRANCOS_RE = re.compile(r"\s{2,}", re.ASCII)


def _a_partir_do_trecho(bruta: str, trecho: str) -> str | None:
    """A ementa da página das selecionadas como o portal a dá sozinha; ``None`` se não traz o ``trecho`` da lista.

    A página das selecionadas mostra a ementa como foi gravada: às vezes com a
    "DECISÃO: ACORDAM ... EMENTA:" antes, e com os espaços repetidos, que a
    lista e o pedido individual trocam por um. Desfeitas as duas diferenças, o
    texto é o mesmo, caractere por caractere: em 24/12/2026, nas 49 ementas
    cortadas comparadas com o pedido individual e nas 219 que a lista traz
    inteiras, de 9 anos entre 1998 e 2026.
    """
    # Antes de ler o HTML, que juntaria o ``\r\n`` numa quebra só.
    texto = _texto_da_ementa(_BRANCOS_RE.sub(" ", bruta.replace("\xa0", " ")))
    inicio = texto.find(trecho) if trecho else -1
    return None if inicio < 0 else texto[inicio:]


def _sem_ementa(cortadas: list[EmentaCortada], selecionadas: str) -> set[str]:
    """As decisões em que o trecho da lista é do texto, porque o portal não tem a ementa delas.

    É o que a busca no inteiro teor mostra nas monocráticas sem ementa. A
    página das ``selecionadas`` traz o texto delas e nem cita a ementa, que nas
    outras tem também um botão: assim, o ``div`` da ementa que mudar de nome
    não passa por decisão sem ementa. Foi assim nas 18 vistas em 26/12/2026.
    """
    textos = ler_textos(selecionadas)
    return {
        c.chave
        for c in cortadas
        if f"ementa{c.chave}" not in selecionadas
        # A lista e o texto quebram a linha em lugares diferentes.
        and " ".join(c.trecho.split()) in " ".join((textos.get(c.chave) or "").split())
    }


def _ementa_individual(request_fn: RequestFn, cortada: EmentaCortada, criterio: str) -> str | None:
    acao = "exibirTextoCompletoCidh" if cortada.corte_idh else "exibirTextoCompleto"
    return get_ementa_completa(request_fn, acao, cortada.id_registro, criterio)


def _ementas_completas(
    cortadas: list[EmentaCortada], selecionadas: str, request_fn: RequestFn, criterio: str
) -> dict[str, str | None]:
    """A ementa completa de cada linha, da página das ``selecionadas`` ou, se não casa com a lista, pedida sozinha.

    ``""`` é a decisão sem ementa (:func:`_sem_ementa`), que o pedido individual
    traria com o texto inteiro no lugar dela: um por monocrática, dezenas por
    página na busca no inteiro teor, levaria ao bloqueio.
    """
    brutas = dict(_EMENTA_RE.findall(selecionadas))
    # A chave da Corte IDH nunca é a de uma ementa das selecionadas, que só trazem as do TJ.
    completas = {c.chave: _a_partir_do_trecho(brutas.get(c.chave, ""), c.trecho) for c in cortadas}
    if None in completas.values():
        completas.update(dict.fromkeys(_sem_ementa(cortadas, selecionadas), ""))
    do_tj = [c.chave for c in cortadas if not c.corte_idh]
    faltam = sum(completas[chave] is None for chave in do_tj)
    if faltam > 1 and faltam > len(do_tj) / 2:
        avisar(
            f"TJPR: {faltam} das {len(do_tj)} ementas da página das decisões selecionadas não casaram com a lista; o "
            "portal pode ter mudado. Elas vão ser pedidas uma a uma, o que pode levar ao bloqueio."
        )
    for cortada in cortadas:
        if completas[cortada.chave] is None:
            completas[cortada.chave] = _ementa_individual(request_fn, cortada, criterio)
    return completas


def completar_pagina(
    html: str,
    request_fn: RequestFn,
    criterio: str,
    *,
    incluir_corte_idh: bool = False,
    incluir_inteiro_teor: bool = False,
) -> str:
    """A página de resultados com o que a lista não traz: as ementas completas e, se pedido, o texto das decisões.

    Tudo o que é do TJ vem de um pedido (:func:`~.inteiro_teor.pedir_selecionadas`).
    O pedido por linha (:func:`get_ementa_completa`) fica para as ementas da
    Corte IDH, que aquele não aceita, e para a que não casa com o trecho da
    lista. A falha de um pedido sobe: a página com a ementa cortada não passa
    por completa.

    Raises:
        PaginaInesperadaError: O portal devolveu outras decisões (ver
            :func:`~.inteiro_teor.pedir_selecionadas`) ou uma página no lugar
            de uma ementa.
    """
    cortadas = ementas_cortadas(html, incluir_corte_idh=incluir_corte_idh)
    if incluir_inteiro_teor:
        ids = [id_registro for fonte, id_registro in _linhas(html)[1] if fonte == "idsSelecionados"]
    else:
        ids = [cortada.id_registro for cortada in cortadas if not cortada.corte_idh]
    selecionadas = pedir_selecionadas(request_fn, ids, exigir_todas=incluir_inteiro_teor) if ids else ""
    if incluir_inteiro_teor:
        html = anexar_json(html, ID_DOS_TEXTOS, ler_textos(selecionadas))
    if not cortadas:
        return html
    return anexar_json(html, ID_DAS_EMENTAS, _ementas_completas(cortadas, selecionadas, request_fn, criterio))


#: Valor de ``idLocalPesquisa`` (as opções do formulário) para cada ``buscar_em``. O inteiro teor é o "AMBAS", e não o
#: "INTEIRO TEOR" (2), que deixa de fora a decisão com o termo só na ementa: "dano moral" julgado em março de 2025 deu
#: 4.013 registros em 1, 8.732 em 2 e 8.792 em 99 (26/12/2026).
_LOCAL_PESQUISA = {"ementa": "1", "inteiro_teor": "99"}

# Aspas curvas e travessão estão fora do ISO-8859-1: iriam como "?", que o portal ignora, e a busca entre
# aspas curvas virava a das palavras soltas (#1153). Retos, buscam a expressão; o hífen solto não muda a busca.
_TIPOGRAFICOS = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-"})


def corpo_latin1(data: dict[str, str]) -> bytes:
    """Codifica o formulário em ISO-8859-1, que é o que o portal lê.

    O portal decodifica o corpo do POST como ISO-8859-1 e não declara charset
    no ``content-type``. Com o ``requests`` (UTF-8), "homicídio" chega como
    "homicÃ­dio" e a busca volta vazia, sem erro. Os valores vão em NFC, para
    que o acento decomposto (NFD) saia como o "í" composto; aspas curvas e
    travessão vão como aspas retas e hífen; outro caractere fora do latin-1
    vira ``?``.
    """
    normalizado = {chave: unicodedata.normalize("NFC", valor).translate(_TIPOGRAFICOS) for chave, valor in data.items()}
    return urlencode(normalizado, encoding="latin-1", errors="replace").encode("ascii")


def build_cjsg_form_body(inp: InputCJSGTJPR, page: int = 1) -> dict[str, str]:
    """Monta o corpo do formulário da busca do TJPR, só com strings.

    Strings, para que os testes de contrato confiram o corpo inteiro; o
    envio passa por :func:`corpo_latin1`.

    Args:
        inp: Busca validada: o termo vai em ``criterioPesquisa``, onde o
            procurar, em ``idLocalPesquisa``, e as datas, já em
            ``DD/MM/AAAA``, nos campos de data; data ausente vai vazia.
        page: Página pedida (1-based).
    """
    return {
        'usuarioCienteSegredoJustica': 'false',
        'segredoJustica': 'pesquisar com',
        'id': '',
        'chave': '',
        'dataJulgamentoInicio': inp.data_julgamento_inicio or '',
        'dataJulgamentoFim': inp.data_julgamento_fim or '',
        'dataPublicacaoInicio': inp.data_publicacao_inicio or '',
        'dataPublicacaoFim': inp.data_publicacao_fim or '',
        'processo': inp.numero_processo or '',
        'acordao': '',
        'idComarca': '',
        'idRelator': '',
        'idOrgaoJulgador': '',
        'idClasseProcessual': '',
        'idAssunto': '',
        'pageVoltar': str(page - 1),
        'idLocalPesquisa': _LOCAL_PESQUISA[inp.buscar_em],
        'ambito': '-1',
        'descricaoAssunto': '',
        'descricaoClasseProcessual': '',
        'nomeComarca': '',
        'nomeOrgaoJulgador': '',
        'nomeRelator': '',
        'idTipoDecisaoAcordao': '',
        'idTipoDecisaoMonocratica': '',
        'idTipoDecisaoDuvidaCompetencia': '',
        'criterioPesquisa': inp.pesquisa,
        'pesquisaLivre': '',
        'pageSize': str(RESULTS_PER_PAGE),
        'pageNumber': str(page),
        'sortColumn': 'processo_sDataJulgamento',
        'sortOrder': 'DESC',
        'page': str(page - 1),
        'iniciar': 'Pesquisar',
    }


def _last_page_links(doc: HtmlElement, pagina: int) -> set[int]:
    """Lê os totais dos links "Última Página" da ``pagina`` inteira.

    Ativo, o link é ``a.arrowLastOn`` e o href em JavaScript carrega
    ``['pageNumber'].value='<total>'``. Desativado, o portal desenha a mesma
    âncora com classe ``arrowLastOff`` e sem href, o que na primeira página
    quer dizer total 1; nas demais, quer dizer que a ``pagina`` é a última, e
    o link desativado não entra na conferência. A busca cobre a página
    inteira, e não só o ``#navigator .navRight``, para que um contêiner
    renomeado não esconda o link da conferência.
    """
    totais = set()
    for link in css_select(doc, "a.arrowLastOn"):
        href = link.get("href") or ""
        encontrado = _PAGE_NUMBER_RE.search(href)
        totais.add(parse_page_number(
            encontrado.group(1) if encontrado else "",
            tribunal="TJPR",
            origem=f"link de última página {href!r}",
        ))
    if pagina == 1 and css_first(doc, "a.arrowLastOff") is not None:
        totais.add(1)
    return totais


def _contagem(html: str, pagina: int = 1) -> Contagem:
    """Extrai os totais de registros e de páginas de uma página de resultados do TJPR, a ``pagina``.

    O total sai da contagem "N registro(s) encontrado(s)" dividida por
    ``RESULTS_PER_PAGE``, e os links "Última Página" (ativos e desativados)
    são conferidos contra ele por
    :func:`~juscraper.utils.pagination.resolve_total_pages`. O paginador não
    exibe "Página X de Y", e o maior ``pageNumber`` visível é o fim da janela
    de links (3 na página 1), não o total. :func:`baixar_paginas` lê a menor
    página pedida, que pode ser a última, onde "Última" vem desativada.

    Raises:
        ValueError: Nos casos de :func:`~juscraper.utils.pagination.resolve_total_pages`
            e de :func:`~juscraper.utils.pagination.parse_page_number`.
    """
    doc = parse_html(html)
    n_registros = extract_count_with_cascade(
        doc, css_selectors=_COUNT_SELECTORS, regex_patterns=_COUNT_PATTERNS, fallback_html=True
    )
    return contagem_pelos_resultados(
        n_registros,
        resultados_por_pagina=RESULTS_PER_PAGE,
        totais_links=_last_page_links(doc, pagina),
        tribunal="TJPR",
        n_linhas=_linhas(html)[0],
    )


def baixar_paginas(
    inp: InputCJSGTJPR,
    *,
    request_fn: RequestFn,
    ler_parcial: Callable[[list[str]], pd.DataFrame],
    retomada: Retomada | None = None,
) -> list:
    """Baixa o HTML da busca, um por página, depois de abrir a sessão (:func:`populate_session`).

    Cada página sai completa (:func:`completar_pagina`), com um pedido a mais:
    são 2 por página.

    Args:
        inp: Busca validada, repassada a :func:`build_cjsg_form_body`.
        request_fn: Função HTTP com retry e ``raise_for_status``, que já
            faz a pausa entre um pedido e outro.
        ler_parcial: Lê as páginas já baixadas quando uma falha depois delas.
        retomada: Pasta da coleta retomável, aberta pelo client; com ela, cada
            página vai para a pasta como ``ler_parcial`` a lê, e o retorno é vazio.

    Raises:
        ColetaParcialError: Uma página falhou depois de outras baixadas;
            ``resultado`` é ``ler_parcial`` das baixadas
            (:func:`juscraper.utils.pagination.baixar_paginas_pedidas`).
    """
    url = f"{SEARCH_URL}?actionType=pesquisar"
    headers = {
        'accept-language': 'pt-BR,pt;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6',
        'cache-control': 'no-cache',
        'content-type': 'application/x-www-form-urlencoded',
        'origin': 'https://portal.tjpr.jus.br',
        'pragma': 'no-cache',
        'referer': url,
    }

    # A sessão abre antes do primeiro pedido de página, e não no começo do download: a pasta completa não pede nada.
    @functools.cache
    def abrir_a_sessao() -> None:
        populate_session(request_fn, BASE_URL)

    def _completar(html: str) -> str:
        return completar_pagina(
            html,
            request_fn,
            inp.pesquisa,
            incluir_corte_idh=inp.incluir_corte_idh,
            incluir_inteiro_teor=inp.incluir_inteiro_teor,
        )

    def _pagina_de_resultados(pagina_atual: int) -> str:
        abrir_a_sessao()
        data = build_cjsg_form_body(inp, page=pagina_atual)
        resp = request_fn("POST", url, data=corpo_latin1(data), headers=headers, perfil="cjsg")
        return exigir_pagina(resp.text, PAGINA_DE_RESULTADOS, pagina=pagina_atual, url=url)

    def _pagina_completa(pagina_atual: int) -> str:
        return _completar(_pagina_de_resultados(pagina_atual))

    def _completar_e_ler(htmls: list[str]) -> pd.DataFrame:
        return ler_parcial([_completar(html) for html in htmls])

    # Com ``retomada``, a página só é completada ao ser gravada, quando o laço a lê, uma vez: a pedida para o total
    # pode já estar na pasta. Com ``count_only``, ela só dá o total e não é completada. As duas funções trocam juntas.
    buscar, ler = (
        (_pagina_completa, ler_parcial)
        if retomada is None and not contando()
        else (_pagina_de_resultados, _completar_e_ler)
    )

    if not inp.incluir_corte_idh:
        ressalvar("maximo", "O TJPR conta também os precedentes da Corte IDH, que incluir_corte_idh=False tira.")

    # O total vem da menor página pedida, também com ``paginas`` explícito: a
    # pedida além do total vai para o log, sem requisição.
    paginas = inp.paginas_normalizadas
    return baixar_paginas_pedidas(
        paginas,
        buscar,
        functools.partial(_contagem, pagina=menor_pagina(paginas)),
        OpcoesDoLaco(
            tribunal="TJPR",
            sleep_time=0,  # a pausa é a de ``request_fn``, que vale também para os pedidos dentro da página
            ler_parcial=ler,
            itens_da_pagina=_linhas,
            itens="linhas",
            retomada=retomada,
        ),
    )
