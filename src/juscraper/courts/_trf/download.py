"""Shared HTTP layer for the TRF PJe public-process consultation (TRF1/TRF5, TJPE).

A single ``cpopg`` lookup is three requests:

1. ``GET BASE_URL + ConsultaPublica/listView.seam`` — primes the session
   (Akamai bot-challenge cookies, when the deployment sits behind one) and
   returns the form HTML, from which the auto-generated JSF IDs (``j_idNNN``)
   are extracted at runtime.
2. ``POST <same URL>`` with the search payload — returns an Ajax fragment
   carrying a ``ca=<token>`` link when the process is found.
3. ``GET BASE_URL + ConsultaPublica/DetalheProcessoConsultaPublica/listView.seam?ca=<token>``
   — returns the full process detail page (latin-1 encoded).

The PJe ConsultaPública JSF deployments share this flow byte-for-byte
except for ``BASE_URL`` (per-tribunal) and the tribunal name; the classe form
field (the ``classeJudicial`` autocomplete + ``dataAutuacaoDecoration`` block)
is a hook in case a deployment diverges.
Those vary via parameters injected by :class:`TRFConsultaScraper`, never via
``if tribunal == ...`` here.

Todas as chamadas HTTP delegam ao retry centralizado
:meth:`juscraper.core.http.HTTPScraper._request_with_retry` (backoff
exponencial, ``Retry-After`` numérico, retry em 403/429/5xx). A detecção de
bot-challenge (Akamai 403) é passada via ``on_response`` para curto-circuitar
o retry — um bloqueio session-wide não se resolve retentando (refs #281).

Cada resposta é conferida como a página esperada antes de ser lida
(``CONTRIBUTING.md`` > **Conferência de cada resposta**). O PJe responde com
HTTP 200 também o que não é a página pedida: com a sessão expirada, a busca e
as páginas do paginador voltam como um redirecionamento Ajax para
``login.seam``; com o token ``ca`` vencido, o detalhe volta com "Acesso
negado!" e a peça é redirecionada ao formulário de busca. Sem a conferência,
a busca viraria processo ausente, o detalhe uma linha vazia e a peça um
arquivo com o formulário.
"""
# pylint: disable=protected-access
from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from ...core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from ...utils.pagination import ConferenciaDePaginas, PaginaEsperada, exigir_pagina, resolve_total_pages

if TYPE_CHECKING:
    from .base import TRFConsultaScraper

_AKAMAI_REF_RE = re.compile(
    rb"Reference(?:&#32;|\s)(?:&#35;|#)([0-9a-f]+(?:(?:&#46;|\.)[0-9a-f]+)*)"
)


def _check_bot_challenge(resp: requests.Response, tribunal: str = "TRF") -> None:
    """Raise :class:`BotChallengeBlockedError` when Akamai blocks the request.

    The Akamai bot manager returns HTTP 403 with a short ``Access Denied`` body
    and a ``Reference #...`` identifier; no challenge cookie is emitted. Detect
    that specific shape (not every 403) so legitimate authorization failures
    keep propagating as ``HTTPError`` via ``raise_for_status``.
    """
    if resp.status_code != 403:
        return
    head = resp.content[:600]
    if b"Access Denied" not in head:
        return
    m = _AKAMAI_REF_RE.search(head)
    ref = m.group(1).decode("ascii").replace("&#46;", ".") if m else None
    raise BotChallengeBlockedError(tribunal, resp.url, reference=ref)


# Browser-realistic header set. TRF3's former JSF portal sat behind an Akamai
# bot manager (``ak_bmsc`` cookie) that closed the connection on stripped
# requests; the Sec-Fetch-* headers and Accept-Encoding: br are what tripped
# the challenge into returning the page instead of stalling. TRF1/TRF5 are more
# lenient but sending the same headers keeps the session-priming predictable.
# The TRF3 JSON API client derives its XHR headers from this set.
BROWSER_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/147.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}

LISTVIEW_PATH = "ConsultaPublica/listView.seam"
DETAIL_PATH = "ConsultaPublica/DetalheProcessoConsultaPublica/listView.seam"
DOC_HTML_PATH = (
    "ConsultaPublica/DetalheProcessoConsultaPublica/documentoSemLoginHTML.seam"
)

_CA_TOKEN_RE = re.compile(r"ca=([0-9a-f]+)")

# O que o PJe devolve com HTTP 200 no lugar da página pedida, observado no
# TRF5 em 28/11/2026 (samples ``*_sessao_expirada.html`` e
# ``detail_acesso_negado.html``).
_MOTIVO_PAGINA_DE_ERRO = (
    "o PJe responde com HTTP 200 também o redirecionamento para o login (sessão expirada), "
    'a página "Acesso negado!" (token ca vencido) e a manutenção'
)

# O campo do número do processo, o único que a busca preenche.
_CAMPO_NUMERO = "fPP:numProcesso-inputNumeroProcessoDecoration:numProcesso-inputNumeroProcesso"
# A tabela de resultados da busca; vem também, sem linhas, quando nada é achado.
_TABELA_DA_BUSCA = 'id="fPP:processosTable"'
_TBODY_DA_BUSCA_RE = re.compile(r'<tbody[^>]*\bid="fPP:processosTable:tb"[^>]*>(.*?)</tbody>', re.DOTALL)

FORMULARIO = PaginaEsperada(
    "", "formulário de busca", lambda html: _CAMPO_NUMERO in html, "o formulário da consulta pública",
    _MOTIVO_PAGINA_DE_ERRO,
)
BUSCA = PaginaEsperada(
    "", "busca", lambda html: _TABELA_DA_BUSCA in html, "a tabela de processos da busca", _MOTIVO_PAGINA_DE_ERRO
)
DETALHE = PaginaEsperada(
    "", "detalhe", lambda html: _MOVS_PANEL_MARKER in html, "o detalhe do processo", _MOTIVO_PAGINA_DE_ERRO
)
PECA = PaginaEsperada(
    "",
    "peça",
    # Com o token ``ca`` vencido, o PJe redireciona a peça para o formulário de busca.
    lambda resp: urlparse(resp.url).path.endswith(DOC_HTML_PATH),
    "o visualizador da peça",
    "o PJe redirecionou a peça para outra página (token ca vencido ou de outra sessão)",
)
"""As páginas de cada etapa, com ``tribunal`` vazio: quem confere preenche com :func:`do_tribunal`."""


def do_tribunal(esperada: PaginaEsperada, tribunal: str) -> PaginaEsperada:
    """``esperada`` com a sigla do tribunal que abre a mensagem do erro."""
    return esperada._replace(tribunal=tribunal)


def _bot_challenge_guard(scraper: "TRFConsultaScraper") -> Callable[[requests.Response], None]:
    """Build the ``on_response`` callback that raises on the tribunal's Akamai 403."""
    return lambda resp: _check_bot_challenge(resp, scraper.TRIBUNAL_NAME)


@dataclass(frozen=True)
class FormFieldIds:
    """JSF auto-generated IDs needed to build a valid TRF search payload.

    The ``j_idNNN`` numbers vary per deployment but are stable across
    requests within a deployment; we re-extract them on every fresh session
    to absorb any redeploy without code changes.
    """

    processo_referencia: str  # ``fPP:j_idNNN:processoReferenciaInput``
    nome_advogado: str  # ``fPP:j_idNNN:nomeAdv``
    classe: str  # ``fPP:j_idNNN:<CLASSE_FIELD_NAME>`` (the classe autocomplete)
    oab_decoration: str  # ``fPP:Decoration:j_idNNN`` (second OAB digit field)
    search_trigger: str  # ``fPP:j_idNNN`` — JSF Ajax behaviour bound to ``executarPesquisa()``


def extract_form_field_ids(
    form_html: str,
    classe_field_name: str = "classeJudicial",
    tribunal: str = "TRF",
) -> FormFieldIds:
    """Pull the dynamic ``j_idNNN`` IDs out of the form HTML.

    ``classe_field_name`` selects the classe component; every current
    deployment ships the ``classeJudicial`` autocomplete.
    ``tribunal`` prefixes the error messages, since the family also serves TJPE.
    """
    def _find(pattern: str, label: str) -> str:
        m = re.search(pattern, form_html)
        if not m:
            raise RuntimeError(f"{tribunal}: could not locate {label} field in form HTML")
        return m.group(1)

    processo_ref_id = _find(
        r'name="fPP:(j_id\d+):processoReferenciaInput"', "processoReferenciaInput"
    )
    nome_adv_id = _find(r'name="fPP:(j_id\d+):nomeAdv"', "nomeAdv")
    classe_id = _find(
        rf'name="fPP:(j_id\d+):{re.escape(classe_field_name)}"', classe_field_name
    )
    oab_deco_id = _find(r'name="fPP:Decoration:(j_id\d+)"', "Decoration:j_idNNN")

    # The search button's JSF Ajax behaviour is bound to a generated
    # ``<script id="fPP:j_idNNN">`` that defines ``executarPesquisa()``. The
    # backend expects ``fPP:j_idNNN=fPP:j_idNNN`` in the POST payload as the
    # event source — submitting the button name verbatim returns an empty
    # Ajax fragment.
    m = re.search(
        r"'parameters':\s*\{\s*'(fPP:j_id\d+)'\s*:\s*'fPP:j_id\d+'\s*\}",
        form_html,
    )
    if not m:
        raise RuntimeError(
            f"{tribunal}: could not locate executarPesquisa search trigger in form HTML"
        )
    return FormFieldIds(
        processo_referencia=processo_ref_id,
        nome_advogado=nome_adv_id,
        classe=classe_id,
        oab_decoration=oab_deco_id,
        search_trigger=m.group(1),
    )


def build_search_payload(
    numero_processo: str,
    field_ids: FormFieldIds,
    classe_fields: dict[str, str],
) -> dict[str, str]:
    """Build the ``application/x-www-form-urlencoded`` body for a CNJ lookup.

    All filter fields except the process number are submitted empty — that is
    how PJe's own JS submits when only the process number is filled, and the
    backend tolerates omitted optional fields only when the radio/select
    "control" fields are present alongside.

    ``classe_fields`` carries the classe component and the
    ``dataAutuacaoDecoration`` date block — it is supplied by
    :meth:`TRFConsultaScraper._classe_payload_fields`, the hook for a
    deployment whose classe component differs.
    """
    return {
        "AJAXREQUEST": "_viewRoot",
        "fPP:numProcesso-inputNumeroProcessoDecoration:numProcesso-inputNumeroProcesso": (
            numero_processo
        ),
        "mascaraProcessoReferenciaRadio": "on",
        f"fPP:{field_ids.processo_referencia}:processoReferenciaInput": "",
        "fPP:dnp:nomeParte": "",
        f"fPP:{field_ids.nome_advogado}:nomeAdv": "",
        **classe_fields,
        "tipoMascaraDocumento": "on",
        "fPP:dpDec:documentoParte": "",
        "fPP:Decoration:numeroOAB": "",
        f"fPP:Decoration:{field_ids.oab_decoration}": "",
        "fPP:Decoration:estadoComboOAB": (
            "org.jboss.seam.ui.NoSelectionConverter.noSelectionValue"
        ),
        "fPP": "fPP",
        "autoScroll": "",
        "javax.faces.ViewState": "j_id1",
        # Trigger the Ajax behaviour bound to ``executarPesquisa()`` — the
        # generated ``j_idNNN`` is what the backend matches against the
        # form's UIComponent registry. The button id ``fPP:searchProcessos``
        # is decorative; submitting it instead returns an empty fragment.
        field_ids.search_trigger: field_ids.search_trigger,
        "AJAX:EVENTS_COUNT": "1",
    }


def extract_ca_token(search_html: str) -> str | None:
    """Return the ``ca=<token>`` from a search response, or ``None`` if no result."""
    m = _CA_TOKEN_RE.search(search_html)
    return m.group(1) if m else None


def ca_da_busca(search_html: str, tribunal: str) -> str | None:
    """O token ``ca`` da busca já conferida, ou ``None`` quando a tabela de processos vem sem linhas.

    A linha de processo sem o token levanta: sem ela, o processo achado
    sairia como ausente da consulta pública.

    Raises:
        PaginaInesperadaError: A tabela não tem o corpo esperado, ou tem
            linhas sem o link ``ca=`` do detalhe.
    """
    corpo = _TBODY_DA_BUSCA_RE.search(search_html)
    linhas = corpo.group(1) if corpo else None
    ca = extract_ca_token(linhas) if linhas else None
    if linhas is None or ("<tr" in linhas and ca is None):
        raise PaginaInesperadaError(
            f"{tribunal} busca: a tabela de processos não traz o corpo esperado ou tem linha sem o link do detalhe.",
            tribunal=tribunal,
            etapa="busca",
        )
    return ca


def fetch_form(
    scraper: "TRFConsultaScraper",
    base_url: str,
) -> str:
    """``GET`` the form page and return its UTF-8 text, conferida como :data:`FORMULARIO`."""
    url = base_url + LISTVIEW_PATH
    resp = scraper._request_with_retry(
        "GET", url, perfil="cpopg", on_response=_bot_challenge_guard(scraper)
    )
    return exigir_pagina(resp.text, do_tribunal(FORMULARIO, scraper.TRIBUNAL_NAME), url=resp.url)


def submit_search(
    scraper: "TRFConsultaScraper",
    base_url: str,
    payload: dict[str, str],
) -> str:
    """``POST`` the search payload and return the Ajax fragment text (UTF-8), conferido como :data:`BUSCA`."""
    url = base_url + LISTVIEW_PATH
    resp = scraper._request_with_retry(
        "POST",
        url,
        data=payload,
        perfil="cpopg",
        headers={
            "Referer": url,
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
        },
        on_response=_bot_challenge_guard(scraper),
    )
    return exigir_pagina(resp.text, do_tribunal(BUSCA, scraper.TRIBUNAL_NAME), url=resp.url)


def fetch_detail(
    scraper: "TRFConsultaScraper",
    base_url: str,
    ca_token: str,
) -> str:
    """``GET`` the detail page and return its **latin-1** decoded text.

    The detail page is served without a charset declaration but contains
    bytes that are invalid UTF-8 (e.g. ``0xe7``); decoding as latin-1 is
    lossless for ISO-8859-1 / Windows-1252 content. Conferido como :data:`DETALHE`.
    """
    url = base_url + DETAIL_PATH
    resp = scraper._request_with_retry(
        "GET",
        url,
        params={"ca": ca_token},
        perfil="cpopg",
        headers={"Referer": base_url + LISTVIEW_PATH},
        on_response=_bot_challenge_guard(scraper),
    )
    return exigir_pagina(resp.content.decode("latin-1"), do_tribunal(DETALHE, scraper.TRIBUNAL_NAME), url=resp.url)


# ---------------------------------------------------------------------------
# Movimentações pagination
# ---------------------------------------------------------------------------
#
# PJe renders the movimentações table as a 15-row dataTable paged by a
# Richfaces 3 inslider widget. The first page comes embedded in the detail
# HTML; pages 2..N are fetched by POSTing the slider form back to
# ``listView.seam`` with ``AJAXREQUEST=<containerId>``. The auto-generated
# ``j_idNNN`` IDs needed for the POST are extracted from the slider's
# ``onchange`` script in the detail HTML.

# Stable landmark IDs that bracket the movs panel in the detail HTML —
# we search for the slider script *between* these to avoid picking up the
# documentos table's slider, which has the same component class.
_MOVS_PANEL_MARKER = "processoEventoPanel"
_DOCS_PANEL_MARKER = "processoDocumentoGridTabPanel"

_VIEW_STATE_RE = re.compile(
    r'name="javax\.faces\.ViewState"\s+id="javax\.faces\.ViewState"\s+value="([^"]+)"'
)


@dataclass(frozen=True)
class MovsPagination:
    """Coordinates needed to POST the movimentações paginator back to PJe."""

    form_id: str  # e.g. ``j_id149:j_id560``
    slider_input_name: str  # e.g. ``j_id149:j_id560:j_id561`` (carries page value)
    ajax_source_name: str  # e.g. ``j_id149:j_id560:j_id562`` (slider listener)
    container_id: str  # e.g. ``j_id149:j_id477`` (panel updated on AJAX)
    max_pages: int
    view_state: str  # e.g. ``j_id2``


def _regiao(detail_html: str, painel: str, fim: str | None) -> str | None:
    """O trecho do detalhe do marcador ``painel`` até ``fim`` (ou o fim do HTML); ``None`` sem o painel."""
    inicio = detail_html.find(painel)
    if inicio == -1:
        return None
    final = detail_html.find(fim, inicio) if fim else -1
    return detail_html[inicio : final if final != -1 else len(detail_html)]


def _paginador(regiao: str, detail_html: str, tribunal: str) -> MovsPagination | None:
    """O slider do Richfaces da ``regiao``; ``None`` só quando ela não tem slider.

    Raises:
        PaginaInesperadaError: O slider está lá, mas sem alguma das
            coordenadas do POST (markup novo); sem elas, as páginas 2..N se
            perderiam sem erro.
    """
    # The slider call has nested parens (the embedded ``A4J.AJAX.Submit(...)``
    # JS string), so we anchor on a wide trailing window instead of trying to
    # balance brackets.
    sl_start = regiao.find("new Richfaces.Slider")
    if sl_start == -1:
        return None
    block = regiao[sl_start : sl_start + 2500]
    sl = re.match(r'new Richfaces\.Slider\("([^"]+)"', block)
    max_match = re.search(r"'maxValue':'(\d+)'", block)
    # Inside the ``onchange`` JS string every quote is escaped as ``\'``,
    # so the keys read ``\'similarityGroupingId\'`` etc. We anchor on the key
    # name and let the surrounding ``\'`` floats absorb the escapes.
    sim_match = re.search(r"similarityGroupingId\\':\\'([^']+)\\'", block)
    cont_match = re.search(r"containerId\\':\\'([^']+)\\'", block)
    vs_match = _VIEW_STATE_RE.search(detail_html)
    if not (sl and max_match and sim_match and cont_match and vs_match):
        raise PaginaInesperadaError(
            f"{tribunal}: o paginador do detalhe não traz as coordenadas do POST das páginas seguintes.",
            tribunal=tribunal,
            etapa="paginação",
        )
    slider_id = sl.group(1)  # ``<form_id>:<slider_id>``
    return MovsPagination(
        form_id=":".join(slider_id.split(":")[:-1]),
        slider_input_name=slider_id,
        ajax_source_name=sim_match.group(1),
        container_id=cont_match.group(1),
        max_pages=int(max_match.group(1)),
        view_state=vs_match.group(1),
    )


def _paginador_da_tabela(detail_html: str, tabela: TabelaPaginada, tribunal: str) -> MovsPagination | None:
    regiao = _regiao(detail_html, tabela.painel, tabela.fim)
    return None if regiao is None else _paginador(regiao, detail_html, tribunal)


def extract_movs_pagination(detail_html: str, tribunal: str = "TRF") -> MovsPagination | None:
    """Locate the Richfaces slider that paginates the movs table.

    Returns ``None`` when the movs panel has no slider: PJe omits it when the
    table fits in one page. Whether it really fits is checked by
    :func:`paginacao_da_tabela`, against the count of the panel.

    Raises:
        PaginaInesperadaError: Slider sem as coordenadas do POST.
    """
    return _paginador_da_tabela(detail_html, MOVIMENTACOES, tribunal)


def fetch_movs_page(
    scraper: "TRFConsultaScraper",
    base_url: str,
    info: MovsPagination,
    page: int,
    ca_token: str,
) -> str:
    """Fetch a single movs page (>=2) as the UTF-8 AJAX fragment.

    Page 1 already comes in the detail HTML; pages 2..``info.max_pages`` are
    fetched by reproducing the Richfaces inslider POST. The trick is that
    ``AJAXREQUEST`` carries the *container id* (the panel to refresh), not the
    usual ``_viewRoot`` value used by initial form submits.

    Unlike the initial detail page (latin-1, see :func:`fetch_detail`), the
    Richfaces partial-response declares and uses UTF-8 (``Content-Type:
    text/xml;charset=UTF-8``). Decoding it as latin-1 double-encodes the
    accented bytes (``petição`` -> ``petiÃ§Ã£o``), so we decode as UTF-8.

    Reused verbatim for the documentos juntados paginator — the POST shape is
    identical; only the IDs in ``info`` (container/source/slider) differ.
    """
    url = base_url + DETAIL_PATH
    data = {
        "AJAXREQUEST": info.container_id,
        info.slider_input_name: str(page),
        info.form_id: info.form_id,
        "autoScroll": "",
        "javax.faces.ViewState": info.view_state,
        info.ajax_source_name: info.ajax_source_name,
        "AJAX:EVENTS_COUNT": "1",
    }
    resp = scraper._request_with_retry(
        "POST",
        url,
        data=data,
        perfil="cpopg",
        headers={
            "Referer": f"{url}?ca={ca_token}",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        },
        on_response=_bot_challenge_guard(scraper),
    )
    return resp.content.decode("utf-8")


_TBODY_OPEN_RE = re.compile(
    r'(<tbody[^>]*\bid="[^"]*:processoEvento:tb"[^>]*>)', re.IGNORECASE
)
_TBODY_CLOSE = "</tbody>"


def _extract_movs_rows(fragment_html: str) -> str:
    """Return the inner HTML of the ``processoEvento:tb`` tbody (rows only)."""
    m = _TBODY_OPEN_RE.search(fragment_html)
    if not m:
        return ""
    start = m.end()
    end = fragment_html.find(_TBODY_CLOSE, start)
    if end == -1:
        return ""
    return fragment_html[start:end]


_DOC_URL_RE = re.compile(
    r"documentoSemLoginHTML\.seam\?ca=([0-9a-f]+)(?:&amp;|&)idProcessoDoc=(\d+)"
)


def extract_documento_urls(detail_html: str) -> list[tuple[str, str]]:
    """Extract peça download coordinates from the detail HTML.

    Returns ``[(ca_token, id_processo_doc), ...]`` in the order they appear in
    the ``processoDocumentoGridTab`` (documentos juntados ao processo) table.
    De-duplicates by ``id_processo_doc`` — the same document may appear linked
    from both the movs table and the documentos table, but we only want one
    download per peça.

    Each peça carries its own ``ca`` token; the token is bound to the Seam
    conversation that produced the detail HTML, so the caller MUST issue the
    download requests from the same ``requests.Session`` that fetched the
    detail (otherwise PJe redirects to ``/login.seam``).
    """
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for m in _DOC_URL_RE.finditer(detail_html):
        ca, doc_id = m.group(1), m.group(2)
        if doc_id in seen:
            continue
        seen.add(doc_id)
        out.append((ca, doc_id))
    return out


def fetch_documento(
    scraper: "TRFConsultaScraper",
    base_url: str,
    ca_token: str,
    id_processo_doc: str,
) -> bytes:
    """``GET`` a peça's HTML viewer and return the raw bytes.

    The endpoint serves XHTML (ISO-8859-1) with the document content rendered
    inline via the PJe ProseMirror viewer — images are inline as ``data:`` URLs,
    so the returned payload is self-contained and can be persisted as a single
    ``.html`` file. Conferida como :data:`PECA`: a resposta redirecionada para
    outra página levanta :class:`PaginaInesperadaError`.
    """
    url = base_url + DOC_HTML_PATH
    resp = scraper._request_with_retry(
        "GET",
        url,
        params={"ca": ca_token, "idProcessoDoc": id_processo_doc, "codigo": ""},
        perfil="cpopg",
        headers={"Referer": base_url + DETAIL_PATH},
        on_response=_bot_challenge_guard(scraper),
    )
    return exigir_pagina(resp, do_tribunal(PECA, scraper.TRIBUNAL_NAME), url=resp.url).content


def merge_movs_pages(detail_html: str, extra_pages: list[str]) -> str:
    """Splice rows from pages 2..N into page 1's ``processoEvento`` tbody.

    Returns ``detail_html`` unchanged when there is nothing to merge or the
    tbody marker can't be located. Duplicate row IDs across pages are
    intentional — the parser keys off cell content, not row IDs.
    """
    if not extra_pages:
        return detail_html
    m = _TBODY_OPEN_RE.search(detail_html)
    if not m:
        return detail_html
    end = detail_html.find(_TBODY_CLOSE, m.end())
    if end == -1:
        return detail_html
    appended = "".join(_extract_movs_rows(p) for p in extra_pages)
    return detail_html[:end] + appended + detail_html[end:]

# ---------------------------------------------------------------------------
# Documentos juntados pagination
# ---------------------------------------------------------------------------
#
# A tabela ``processoDocumentoGridTab`` ("Documentos juntados ao processo")
# também é paginada (15 linhas por página, mesmo widget Richfaces dos movs).
# A diferença é só de marcador: o slider dos docs aparece APÓS o panel
# ``processoDocumentoGridTabPanel`` e é o último grid paginado da página,
# então o ``region`` vai do panel até o fim do HTML. ``MovsPagination`` é
# reutilizado porque o shape do POST é idêntico.


def extract_docs_pagination(detail_html: str, tribunal: str = "TRF") -> MovsPagination | None:
    """Detect Richfaces slider on the documentos juntados table.

    Devolve ``None`` quando o painel dos documentos não tem slider (o PJe o
    omite quando a tabela cabe numa página; quem confere é
    :func:`paginacao_da_tabela`). O shape devolvido é o mesmo de
    :func:`extract_movs_pagination` — :func:`fetch_movs_page` aceita qualquer
    um dos dois.

    Raises:
        PaginaInesperadaError: Slider sem as coordenadas do POST.
    """
    return _paginador_da_tabela(detail_html, DOCUMENTOS, tribunal)


_DOCS_TBODY_OPEN_RE = re.compile(
    r'(<tbody[^>]*\bid="[^"]*:processoDocumentoGridTab:tb"[^>]*>)', re.IGNORECASE
)


def _extract_docs_rows(fragment_html: str) -> str:
    """Return the inner HTML of the ``processoDocumentoGridTab:tb`` tbody."""
    m = _DOCS_TBODY_OPEN_RE.search(fragment_html)
    if not m:
        return ""
    start = m.end()
    end = fragment_html.find(_TBODY_CLOSE, start)
    if end == -1:
        return ""
    return fragment_html[start:end]


def merge_docs_pages(detail_html: str, extra_pages: list[str]) -> str:
    """Splice rows from docs pages 2..N into page 1's tbody."""
    if not extra_pages:
        return detail_html
    m = _DOCS_TBODY_OPEN_RE.search(detail_html)
    if not m:
        return detail_html
    end = detail_html.find(_TBODY_CLOSE, m.end())
    if end == -1:
        return detail_html
    appended = "".join(_extract_docs_rows(p) for p in extra_pages)
    return detail_html[:end] + appended + detail_html[end:]


# ---------------------------------------------------------------------------
# Conferência das tabelas paginadas
# ---------------------------------------------------------------------------


class TabelaPaginada(NamedTuple):
    """Uma tabela do detalhe paginada pelo slider do Richfaces.

    Attributes:
        itens: O que a tabela lista, para as mensagens (``"movimentações"``).
        painel: Marcador do painel da tabela no detalhe.
        fim: Marcador que encerra o painel, ou ``None`` quando ele vai até o
            fim do HTML.
        tbody: O ``<tbody>`` das linhas, no detalhe e nas páginas 2..N.
        mesclar: Junta as linhas das páginas 2..N às do detalhe.
    """

    itens: str
    painel: str
    fim: str | None
    tbody: re.Pattern[str]
    mesclar: Callable[[str, list[str]], str]


MOVIMENTACOES = TabelaPaginada(
    "movimentações", _MOVS_PANEL_MARKER, _DOCS_PANEL_MARKER, _TBODY_OPEN_RE, merge_movs_pages
)
DOCUMENTOS = TabelaPaginada("documentos", _DOCS_PANEL_MARKER, None, _DOCS_TBODY_OPEN_RE, merge_docs_pages)

#: Linhas por página das tabelas do detalhe (movimentações e documentos).
LINHAS_POR_PAGINA = 15

# O resumo sob cada tabela do detalhe: ``<span ...>106 resultados encontrados</span>``.
_CONTAGEM_RE = re.compile(r">\s*(\d+) resultados encontrados\s*<")


def linhas_da_tabela(html: str, tabela: TabelaPaginada) -> list[str] | None:
    """O texto de cada linha do ``<tbody>`` da tabela, ou ``None`` quando ``html`` não o tem.

    Serve ao detalhe e às páginas 2..N. O texto, e não o HTML, identifica a
    linha: os ids das linhas recomeçam a cada página.
    """
    m = tabela.tbody.search(html)
    fim = html.find(_TBODY_CLOSE, m.end()) if m else -1
    if m is None or fim == -1:
        return None
    corpo = BeautifulSoup(html[m.end() : fim], "html.parser")
    return [" ".join(tr.get_text(" ").split()) for tr in corpo.find_all("tr", recursive=False)]


def _contagem_do_painel(regiao: str | None) -> int | None:
    """O ``N resultados encontrados`` do painel, ou ``None`` quando ele falta ou aparece mais de uma vez."""
    contagens = _CONTAGEM_RE.findall(regiao) if regiao else []
    return int(contagens[0]) if len(contagens) == 1 else None


class Paginacao(NamedTuple):
    """Total de páginas de uma tabela, o slider que as pede e a conferência delas."""

    n_pags: int
    paginador: MovsPagination | None
    conferencia: ConferenciaDePaginas


def paginacao_da_tabela(detail_html: str, tabela: TabelaPaginada, tribunal: str) -> Paginacao | None:
    """As páginas da tabela pela contagem do painel, conferida com o slider e com a página 1.

    ``None`` quando o detalhe não traz o painel da tabela: não há o que
    paginar, e o tipo da página já foi conferido (``DETALHE``).

    A contagem (``N resultados encontrados``) é a fonte do total, e não o
    slider: o PJe omite o slider quando a tabela cabe numa página, e o
    detalhe do TRF1 do sample ``detail_normal.html`` veio com 106
    movimentações e sem ele. Sem conferir, a tabela sairia só com as 15
    linhas da página 1, sem erro. A página 1, a do detalhe, já sai conferida.

    Raises:
        PaginaInesperadaError: O painel não traz a contagem; a página 1 tem
            mais linhas que ela, ou nenhuma linha com contagem positiva; ou o
            slider falta, ou aponta outro total, quando a contagem dá mais
            de uma página.
    """
    regiao = _regiao(detail_html, tabela.painel, tabela.fim)
    if regiao is None:
        return None
    linhas = linhas_da_tabela(detail_html, tabela)
    n_resultados = _contagem_do_painel(regiao)
    n_pags = resolve_total_pages(
        n_resultados,
        resultados_por_pagina=LINHAS_POR_PAGINA,
        tribunal=tribunal,
        n_linhas=None if linhas is None else len(linhas),
    )
    paginador = _paginador(regiao, detail_html, tribunal)
    if (paginador.max_pages if paginador else 1) != n_pags:
        slider = f"aponta {paginador.max_pages}" if paginador else "não aparece"
        raise PaginaInesperadaError(
            f"{tribunal}: a tabela de {tabela.itens} tem {n_resultados} linhas, {n_pags} páginas de "
            f"{LINHAS_POR_PAGINA}, mas o paginador do detalhe {slider}.",
            tribunal=tribunal,
            etapa="contagem",
        )
    conferencia = ConferenciaDePaginas(tribunal, n_pags=n_pags, n_resultados=n_resultados, itens=tabela.itens)
    conferencia.conferir(1, None if linhas is None else len(linhas), chaves=linhas or ())
    return Paginacao(n_pags, paginador, conferencia)


def pagina_da_tabela(tabela: TabelaPaginada, tribunal: str) -> PaginaEsperada:
    """A página 2..N da tabela, reconhecida pelo ``<tbody>`` dela."""
    return PaginaEsperada(
        tribunal,
        f"página de {tabela.itens}",
        tabela.tbody.search,
        f"uma página da tabela de {tabela.itens}",
        _MOTIVO_PAGINA_DE_ERRO,
    )


def com_paginas_extras(
    scraper: "TRFConsultaScraper", detail_html: str, tabela: TabelaPaginada, ca_token: str
) -> str:
    """O detalhe com as linhas das páginas 2..N da tabela, cada página conferida antes de entrar.

    Cada página precisa ser a página da tabela (não o redirecionamento para
    o login), trazer ao menos uma linha e não repetir outra
    (:class:`~juscraper.utils.pagination.ConferenciaDePaginas`). A falha
    derruba o processo, como a falha HTTP dessas páginas: o detalhe sem
    parte das linhas não sai como se estivesse completo.

    Raises:
        PaginaInesperadaError: Contagem ausente ou que não bate com o slider
            (:func:`paginacao_da_tabela`), ou página reprovada na conferência.
    """
    tribunal = scraper.TRIBUNAL_NAME
    paginacao = paginacao_da_tabela(detail_html, tabela, tribunal)
    if paginacao is None or paginacao.paginador is None:
        return detail_html
    esperada = pagina_da_tabela(tabela, tribunal)
    extras: list[str] = []
    for pagina in range(2, paginacao.n_pags + 1):
        html = fetch_movs_page(scraper, scraper.BASE_URL, paginacao.paginador, pagina, ca_token)
        linhas = linhas_da_tabela(exigir_pagina(html, esperada, pagina=pagina), tabela)
        paginacao.conferencia.conferir(pagina, None if linhas is None else len(linhas), chaves=linhas or ())
        extras.append(html)
        if scraper.sleep_time:
            time.sleep(scraper.sleep_time)
    return tabela.mesclar(detail_html, extras)
