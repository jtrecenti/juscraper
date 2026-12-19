"""Functions for downloading specific to TJPR."""
import functools
import re
import unicodedata
from collections.abc import Callable
from urllib.parse import urlencode

import pandas as pd

from juscraper.core.exceptions import HTTPSemanticError
from juscraper.core.html import HtmlElement, css_first, css_select, element_text, fragmentos_html, parse_html
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    Retomada,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    exigir_pagina,
    extract_count_with_cascade,
    menor_pagina,
    mensagem_de_coleta_parcial,
    parse_page_number,
)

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

_RESULTADOS = PaginaEsperada(
    "TJPR",
    "cjsg",
    lambda html: 'id="navigator"' in html,
    "a página de resultados (#navigator)",
    "o portal devolveu outra página no lugar da busca, como a da intranet ou uma página de erro",
)


def _linhas(html: str) -> tuple[int, list[tuple[str, str]]]:
    """As linhas de uma página de resultados, do TJ e da Corte IDH, e o ``(fonte, id)`` de cada uma."""
    linhas = _LINHA_RE.findall(html)
    return len(linhas), linhas


def populate_session(request_fn: RequestFn, home_url: str) -> None:
    """Hit the TJPR home so ``JSESSIONID`` lands in the session cookie jar.

    Side-effect only — the cookie is read implicitly by subsequent requests
    that share the same ``requests.Session`` (via ``request_fn`` bound to
    :class:`HTTPScraper.session`). The portal also embeds a
    ``tjpr.url.crypto`` token in the home HTML, but it is not consumed by
    any current code path; keeping it would be dead state.

    ``request_fn`` (em uso normal ``HTTPScraper._request_with_retry``) ja
    chama ``raise_for_status()`` para 4xx nao-retryable e levanta
    ``RetryExhaustedError`` em 5xx esgotado, entao a falha do GET inicial
    se propaga sem precisar de checagem extra.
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


class TJPREmentaIndisponivelError(HTTPSemanticError):
    """``visualizarDecisao.do`` respondeu 200 sem o texto da ementa completa."""


# Marcação de página, que o texto da ementa não traz: só o ``<span>`` do destaque.
_TAGS_DE_PAGINA = frozenset({"html", "head", "body", "title", "script", "form", "table", "div"})


def get_ementa_completa(request_fn: RequestFn, action_type: str, id_registro: str, criterio: str) -> str:
    """Busca o texto completo de uma ementa truncada em "Leia mais..".

    ``action_type`` é ``"exibirTextoCompleto"`` nas linhas do TJ e
    ``"exibirTextoCompletoCidh"`` nas da Corte IDH. A resposta é texto puro,
    com quebras de linha próprias e o termo buscado em ``<span class='high'>``,
    às vezes no meio da palavra ("<span>DANO</span>S MORAIS"); por isso o texto
    sai sem separador entre os nós. O ``criterio`` só muda esse destaque.

    Raises:
        TJPREmentaIndisponivelError: Quando a resposta vem vazia (id que o
            portal não conhece) ou traz marcação de página, como a do portal.
    """
    # ``params`` codifica o termo: "&" ou "#" num f-string cortariam o ``criterio``.
    params = {"actionType": action_type, "idProcesso": id_registro, "criterio": criterio}
    resp = request_fn("GET", VISUALIZAR_URL, params=params, headers=_XHR_HEADERS, perfil="ementa")
    fragmentos = fragmentos_html(resp.text)
    tem_tag_pagina = any(
        isinstance(frag, HtmlElement) and any(el.tag in _TAGS_DE_PAGINA for el in frag.iter())
        for frag in fragmentos
    )
    texto = "".join(
        frag if isinstance(frag, str) else f"{element_text(frag)}{frag.tail or ''}" for frag in fragmentos
    ).strip()
    if not texto or tem_tag_pagina:
        raise TJPREmentaIndisponivelError(f"TJPR: {action_type} de {id_registro!r} não trouxe o texto da ementa.")
    return texto


def corpo_latin1(data: dict[str, str]) -> bytes:
    """Codifica o formulário em ISO-8859-1, que é o que o portal lê.

    O portal decodifica o corpo do POST como ISO-8859-1 e não declara charset
    no ``content-type``. Com o ``requests`` (UTF-8), "homicídio" chega como
    "homicÃ­dio" e a busca volta vazia, sem erro. Os valores vão em NFC, para
    que o acento decomposto (NFD) saia como o "í" composto; em NFD, a busca
    achava quase nada. Caractere fora do latin-1 vira ``?``.
    """
    normalizado = {chave: unicodedata.normalize("NFC", valor) for chave, valor in data.items()}
    return urlencode(normalizado, encoding="latin-1", errors="replace").encode("ascii")


def build_cjsg_form_body(inp: InputCJSGTJPR, page: int = 1) -> dict[str, str]:
    """Build the form-encoded body for the TJPR CJSG search endpoint.

    All values are returned as strings so that
    :func:`responses.matchers.urlencoded_params_matcher` can be used with
    ``allow_blank=True`` to assert the full payload in contract tests.

    Args:
        inp: Busca validada: o termo vai em ``criterioPesquisa`` e as datas,
            já em ``DD/MM/AAAA``, nos campos de data; data ausente vai vazia.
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
        'processo': '',
        'acordao': '',
        'idComarca': '',
        'idRelator': '',
        'idOrgaoJulgador': '',
        'idClasseProcessual': '',
        'idAssunto': '',
        'pageVoltar': str(page - 1),
        'idLocalPesquisa': '1',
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
    de links (3 na página 1), não o total. :func:`cjsg_download` lê a menor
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


def cjsg_download(
    inp: InputCJSGTJPR,
    *,
    request_fn: RequestFn,
    ler_parcial: Callable[[list[str]], pd.DataFrame],
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Downloads raw results from the TJPR 'jurisprudence search' (multiple pages).

    Returns a list of HTMLs (one per page). A sessão abre com o GET de
    :data:`BASE_URL` (:func:`populate_session`).

    Args:
        inp: Busca validada, com o termo, as datas
            (ver :func:`build_cjsg_form_body`) e as páginas pedidas
            (``None`` busca todas).
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        ler_parcial: Lê as páginas já baixadas quando uma falha depois delas.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: Pasta da coleta retomável, aberta pelo client; com ela, cada
            página vai para a pasta como ``ler_parcial`` a lê, e o retorno é vazio.

    Raises:
        ColetaParcialError: Uma página falhou depois de outras baixadas;
            ``resultado`` é ``ler_parcial`` das baixadas
            (:func:`juscraper.utils.pagination.baixar_paginas_pedidas`).
    """
    populate_session(request_fn, BASE_URL)
    url = f"{SEARCH_URL}?actionType=pesquisar"
    headers = {
        'accept-language': 'pt-BR,pt;q=0.9,en;q=0.8,en-GB;q=0.7,en-US;q=0.6',
        'cache-control': 'no-cache',
        'content-type': 'application/x-www-form-urlencoded',
        'origin': 'https://portal.tjpr.jus.br',
        'pragma': 'no-cache',
        'referer': url,
    }

    def _fetch_page(pagina_atual: int) -> str:
        data = build_cjsg_form_body(inp, page=pagina_atual)
        resp = request_fn("POST", url, data=corpo_latin1(data), headers=headers, perfil="cjsg")
        return exigir_pagina(resp.text, _RESULTADOS, pagina=pagina_atual, url=url)

    # O total vem da menor página pedida, também com ``paginas`` explícito: a
    # pedida além do total vai para o log, sem requisição.
    paginas = inp.paginas_normalizadas
    return baixar_paginas_pedidas(
        paginas,
        _fetch_page,
        functools.partial(_contagem, pagina=menor_pagina(paginas)),
        tribunal="TJPR",
        sleep_time=sleep_time,
        ler_parcial=ler_parcial,
        mensagem_parcial=_mensagem_parcial,
        itens_da_pagina=_linhas,
        itens="linhas",
        retomada=retomada,
    )


def _mensagem_parcial(faltando: list[int], n_baixadas: int, exc: Exception) -> str:
    """Texto do ``ColetaParcialError``: o padrão, com o aviso das ementas truncadas no parcial."""
    return mensagem_de_coleta_parcial("TJPR cjsg", faltando, n_baixadas, exc) + (
        " No parcial, as ementas longas vêm truncadas em \"Leia mais..\": o portal acabou de falhar, "
        "e a ementa completa custaria uma requisição por linha."
    )
