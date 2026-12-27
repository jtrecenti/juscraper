"""Camada HTTP da consulta pública do PJe (TRF5, TJPE).

Um ``cpopg`` são três pedidos: ``GET`` do formulário (``listView.seam``), de
onde saem os ids JSF gerados (``j_idNNN``); ``POST`` da busca, que devolve o
token ``ca`` do processo; e ``GET`` do detalhe com esse token. O que muda entre
tribunais vem de :class:`TRFConsultaScraper`, nunca de ``if tribunal == ...``.

O PJe responde com HTTP 200 também o que não é a página pedida (o
redirecionamento Ajax ao ``login.seam`` com a sessão expirada, "Acesso negado!"
com o token ``ca`` vencido), então cada resposta é conferida antes de ser lida.
O redirecionamento ao login levanta
:class:`SessaoExpiradaError`, para o raspador renovar a sessão.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import NamedTuple, Protocol, TypeVar
from urllib.parse import urlparse

import requests

from juscraper.core.html import css_first, element_text, parse_html

from ...core.anti_bot import check_bot_challenge, conferir_desafio_f5, conferir_rejeicao_f5
from ...core.exceptions import PaginaInesperadaError
from ...core.failures import MOTIVO_RESPOSTA_INESPERADA
from ...core.http import RaspadorHTTP, requisitar_pelo_raspador
from ...core.intervalo import IntervaloEntrePedidos
from ...core.pecas import PecasEncerradasError
from ...utils.pagination import ConferenciaDePaginas, PaginaEsperada, exigir_pagina, resolve_total_pages


class _RaspadorTRF(RaspadorHTTP, Protocol):
    """Contrato estrutural do raspador PJe-TRF usado pela camada de download."""

    BASE_URL: str
    TRIBUNAL_NAME: str
    PARAMETRO_DO_DETALHE: str
    sleep_time: float

    @property
    def intervalo_entre_pedidos(self) -> IntervaloEntrePedidos:
        """Relógio que controla a pausa entre pedidos do raspador."""


_R = TypeVar("_R", str, requests.Response)

LISTVIEW_PATH = "ConsultaPublica/listView.seam"
DETAIL_PATH = "ConsultaPublica/DetalheProcessoConsultaPublica/listView.seam"
DOC_HTML_PATH = (
    "ConsultaPublica/DetalheProcessoConsultaPublica/documentoSemLoginHTML.seam"
)

_CA_TOKEN_RE = re.compile(r"ca=([0-9a-f]+)")

# O que o PJe devolve com HTTP 200 no lugar da página pedida (samples
# ``*_sessao_expirada.html`` e ``detail_acesso_negado.html``).
_MOTIVO_PAGINA_DE_ERRO = (
    'o PJe responde com HTTP 200 também a página "Acesso negado!" (token ca vencido) e a manutenção'
)

# O campo do número do processo, o único que a busca preenche.
_CAMPO_NUMERO = "fPP:numProcesso-inputNumeroProcessoDecoration:numProcesso-inputNumeroProcesso"
# A tabela de resultados da busca; vem também, sem linhas, quando nada é achado.
_TABELA_DA_BUSCA = 'id="fPP:processosTable"'
_TBODY_DA_BUSCA_RE = re.compile(r'<tbody[^>]*\bid="fPP:processosTable:tb"[^>]*>')
_TBODY_CLOSE = "</tbody>"
# O redirecionamento Ajax ao login que a busca e o paginador recebem com a
# sessão expirada: ``<meta name="Ajax-Response" content="redirect" />`` e
# ``<meta name="Location" content=".../login.seam;jsessionid=..." />``.
_REDIRECIONA_AO_LOGIN_RE = re.compile(
    r'<meta\s+name="Ajax-Response"\s+content="redirect"\s*/?>\s*'
    r'<meta\s+name="Location"\s+content="[^"]*/login\.seam[;?"]'
)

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
# O link "Gerar PDF" do visualizador (``idProcDocBin``): só vem com a peça
# carregada (sample ``peca.html``), e falta na página de erro do PJe
# (``peca_erro.html``), no formulário de busca e no login do SSO.
_MARCADOR_DA_PECA = b"idProcDocBin"
PECA = PaginaEsperada(
    "",
    "peça",
    # O endereço final pega o redirecionamento; o marcador, a página de erro
    # servida no endereço da peça, que, gravada, não seria pedida de novo.
    lambda resp: urlparse(resp.url).path.endswith(DOC_HTML_PATH) and _MARCADOR_DA_PECA in resp.content,
    "o visualizador da peça",
    "o PJe redirecionou a peça para outra página (token ca vencido ou de outra sessão) ou serviu outra página "
    "no endereço dela",
)
"""As páginas de cada etapa, com ``tribunal`` vazio: :func:`conferir` preenche a sigla."""


class SessaoExpiradaError(PaginaInesperadaError):
    """A resposta redireciona para o login: a sessão do PJe expirou (ou o token ``ca`` é de outra sessão).

    O raspador renova a sessão e tenta uma vez mais; se voltar, vale como
    qualquer :class:`~juscraper.core.exceptions.PaginaInesperadaError`.
    """


class SessaoRenovadaExpiradaError(PecasEncerradasError):
    """A sessão renovada nas peças de um processo expirou de novo: as peças restantes não são pedidas.

    Essa peça e as seguintes vão para ``pecas_falhas`` com ``resposta_inesperada``;
    a :class:`SessaoExpiradaError` da peça fica em ``__cause__``.
    """

    motivo = MOTIVO_RESPOSTA_INESPERADA


def conferir(
    resposta: _R, esperada: PaginaEsperada, tribunal: str, *, pagina: int | None = None, url: str | None = None
) -> _R:
    """:func:`exigir_pagina` com a sigla ``tribunal``, separando o redirecionamento ao login.

    Raises:
        SessaoExpiradaError: A resposta é o redirecionamento ao ``login.seam`` ou passou por ele.
        PaginaInesperadaError: A resposta não é ``esperada`` por outro motivo.
    """
    esperada = esperada._replace(tribunal=tribunal)
    try:
        return exigir_pagina(resposta, esperada, pagina=pagina, url=url)
    except PaginaInesperadaError:
        # Só a resposta reprovada é examinada.
        if not _redireciona_ao_login(resposta):
            raise
    raise SessaoExpiradaError(
        f"{tribunal} {esperada.etapa}: a resposta{f' de {url}' if url else ''} redireciona para o login "
        "(sessão do PJe expirada).",
        tribunal=tribunal,
        etapa=esperada.etapa,
        pagina=pagina,
        url=url,
    )


def _redireciona_ao_login(resposta: str | requests.Response) -> bool:
    """Se a resposta é o redirecionamento Ajax ao ``login.seam`` ou, ``Response`` já seguida, passou por ele."""
    if isinstance(resposta, str):
        return _REDIRECIONA_AO_LOGIN_RE.search(resposta) is not None
    # Cada salto é uma resposta com a URL já resolvida; ``urlparse`` separa o ``;jsessionid=``.
    return any(urlparse(r.url).path.endswith("/login.seam") for r in resposta.history)


def conferir_bloqueio(scraper: _RaspadorTRF) -> Callable[[requests.Response], None]:
    """O ``on_response`` que levanta sem retentar no 403 do Akamai e no bloqueio e no desafio do F5."""

    def conferir_resposta(resp: requests.Response) -> None:
        check_bot_challenge(resp, scraper.TRIBUNAL_NAME)
        conferir_rejeicao_f5(resp, scraper.TRIBUNAL_NAME)
        conferir_desafio_f5(resp, scraper.TRIBUNAL_NAME, "Aguarde alguns minutos antes de tentar de novo.")

    return conferir_resposta


@dataclass(frozen=True)
class FormFieldIds:
    """Ids JSF gerados (``j_idNNN``) do corpo da busca; extraídos a cada sessão, pois mudam com a implantação."""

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
    """Extrai os ids ``j_idNNN`` do HTML do formulário; ``tribunal`` prefixa as mensagens de erro.

    Raises:
        RuntimeError: Algum dos ids não está no HTML.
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

    # O backend espera como origem do evento o ``fPP:j_idNNN`` do ``<script>``
    # que define ``executarPesquisa()``; o nome do botão devolve um fragmento vazio.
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
    processo_referencia: str = "",
    autuacao: tuple[date | None, date | None] = (None, None),
) -> dict[str, str]:
    """Corpo do ``POST`` da busca por CNJ ou, com ``numero_processo`` vazio, por ``processo_referencia``.

    ``autuacao`` é o período da "Data de Autuação", com ``None`` no lado sem limite, e
    entra por cima das datas vazias de ``classe_fields``.
    Os outros filtros vão vazios, como o JS do PJe os envia: o backend só os
    aceita vazios com os campos de controle (rádio/seleção) presentes.
    ``classe_fields`` vem de :meth:`TRFConsultaScraper._classe_payload_fields`.
    """
    datas = {
        f"fPP:dataAutuacaoDecoration:dataAutuacao{lado}InputDate": f"{dia:%d/%m/%Y}"
        for lado, dia in zip(("Inicio", "Fim"), autuacao, strict=True)
        if dia is not None
    }
    return {
        "AJAXREQUEST": "_viewRoot",
        "fPP:numProcesso-inputNumeroProcessoDecoration:numProcesso-inputNumeroProcesso": (
            numero_processo
        ),
        "mascaraProcessoReferenciaRadio": "on",
        f"fPP:{field_ids.processo_referencia}:processoReferenciaInput": processo_referencia,
        "fPP:dnp:nomeParte": "",
        f"fPP:{field_ids.nome_advogado}:nomeAdv": "",
        **classe_fields,
        **datas,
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
        # O gatilho de ``executarPesquisa()`` (ver ``extract_form_field_ids``).
        field_ids.search_trigger: field_ids.search_trigger,
        "AJAX:EVENTS_COUNT": "1",
    }


def extract_ca_token(search_html: str) -> str | None:
    """O token ``ca=`` da resposta da busca, ou ``None`` sem resultado."""
    m = _CA_TOKEN_RE.search(search_html)
    return m.group(1) if m else None


def ca_da_busca(search_html: str, tribunal: str) -> str | None:
    """O token ``ca`` da busca já conferida, ou ``None`` quando a tabela de processos vem sem linhas.

    Raises:
        PaginaInesperadaError: A tabela não tem o corpo esperado, ou tem linha sem o link
            ``ca=`` (o processo achado sairia como ausente).
    """
    linhas = corpo_da_tabela(search_html, _TBODY_DA_BUSCA_RE)
    ca = extract_ca_token(linhas) if linhas else None
    if linhas is None or ("<tr" in linhas and ca is None):
        raise PaginaInesperadaError(
            f"{tribunal} busca: a tabela de processos não traz o corpo esperado ou tem linha sem o link do detalhe.",
            tribunal=tribunal,
            etapa="busca",
        )
    return ca


def fetch_form(
    scraper: _RaspadorTRF,
    base_url: str,
) -> str:
    """``GET`` do formulário; devolve o texto UTF-8, conferido como :data:`FORMULARIO`."""
    url = base_url + LISTVIEW_PATH
    resp = requisitar_pelo_raspador(scraper)(
        "GET", url, perfil="cpopg", on_response=conferir_bloqueio(scraper)
    )
    return conferir(resp.text, FORMULARIO, scraper.TRIBUNAL_NAME, url=resp.url)


def submit_search(
    scraper: _RaspadorTRF,
    base_url: str,
    payload: dict[str, str],
) -> str:
    """``POST`` da busca; devolve o fragmento Ajax (UTF-8), conferido como :data:`BUSCA`."""
    url = base_url + LISTVIEW_PATH
    resp = requisitar_pelo_raspador(scraper)(
        "POST",
        url,
        data=payload,
        perfil="cpopg",
        headers={
            "Referer": url,
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
        },
        on_response=conferir_bloqueio(scraper),
    )
    return conferir(resp.text, BUSCA, scraper.TRIBUNAL_NAME, url=resp.url)


def fetch_detail(
    scraper: _RaspadorTRF,
    base_url: str,
    ca_token: str,
) -> str:
    """``GET`` do detalhe; devolve o texto, conferido como :data:`DETALHE`.

    Decodifica como latin-1: a página não declara o charset e traz bytes inválidos em UTF-8 (``0xe7``).
    """
    url = base_url + DETAIL_PATH
    resp = requisitar_pelo_raspador(scraper)(
        "GET",
        url,
        params={scraper.PARAMETRO_DO_DETALHE: ca_token},
        perfil="cpopg",
        headers={"Referer": base_url + LISTVIEW_PATH},
        on_response=conferir_bloqueio(scraper),
    )
    return conferir(resp.content.decode("latin-1"), DETALHE, scraper.TRIBUNAL_NAME, url=resp.url)


# ---------------------------------------------------------------------------
# Paginação das movimentações, dos documentos e dos polos
# ---------------------------------------------------------------------------
#
# Movimentações e documentos vêm em páginas de 15 linhas num slider do Richfaces
# 3: a página 1 vem no detalhe, e as páginas 2..N saem de um ``POST`` do slider,
# com os ids tirados do ``onchange`` dele. O ``POST`` é o mesmo nas duas; o slider
# dos documentos é o último do HTML (``DOCUMENTOS.fim`` é ``None``).
# Cada polo vem em páginas de 10 linhas, com os números de página
# (``Datascroller``) no ``<tfoot>`` da tabela e outro ``POST``.

# Marcadores que delimitam o painel de cada tabela: o slider é procurado entre
# eles, porque o das duas tabelas tem a mesma classe.
_MOVS_PANEL_MARKER = "processoEventoPanel"
_DOCS_PANEL_MARKER = "processoDocumentoGridTabPanel"

_VIEW_STATE_RE = re.compile(
    r'name="javax\.faces\.ViewState"\s+id="javax\.faces\.ViewState"\s+value="([^"]+)"'
)


@dataclass(frozen=True)
class MovsPagination:
    """Coordenadas do ``POST`` do slider de uma tabela paginada (movimentações ou documentos)."""

    form_id: str  # e.g. ``j_id149:j_id560``
    slider_input_name: str  # e.g. ``j_id149:j_id560:j_id561`` (carries page value)
    ajax_source_name: str  # e.g. ``j_id149:j_id560:j_id562`` (slider listener)
    container_id: str  # e.g. ``j_id149:j_id477`` (panel updated on AJAX)
    max_pages: int
    view_state: str  # e.g. ``j_id2``

    def campos(self, page: int) -> dict[str, str]:
        """O corpo do ``POST`` da página ``page``: ``AJAXREQUEST`` leva o id do painel, não ``_viewRoot``."""
        return {
            "AJAXREQUEST": self.container_id,
            self.slider_input_name: str(page),
            self.form_id: self.form_id,
            "autoScroll": "",
            "javax.faces.ViewState": self.view_state,
            self.ajax_source_name: self.ajax_source_name,
            "AJAX:EVENTS_COUNT": "1",
        }


@dataclass(frozen=True)
class PaginadorDoPolo:
    """Coordenadas do ``POST`` dos números de página (``Datascroller``) da tabela de um polo."""

    form_id: str  # e.g. ``j_id146:processoPartesPoloAtivoResumidoList:j_id337``
    scroller_id: str  # e.g. ``<form_id>:j_id338``
    view_state: str
    #: Os números mostrados podem não ir até o fim, então o total sai só da contagem.
    max_pages: None = None

    def campos(self, page: int) -> dict[str, str]:
        """O corpo do ``POST`` da página ``page``."""
        return {
            "AJAXREQUEST": "_viewRoot",
            self.form_id: self.form_id,
            "javax.faces.ViewState": self.view_state,
            self.scroller_id: str(page),
            "ajaxSingle": self.scroller_id,
            "AJAX:EVENTS_COUNT": "1",
        }


Paginador = MovsPagination | PaginadorDoPolo
"""O controle que pede as páginas 2..N de uma tabela do detalhe."""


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
        PaginaInesperadaError: O slider não traz alguma das coordenadas do ``POST``.
    """
    # A chamada tem parênteses aninhados (o ``A4J.AJAX.Submit(...)``): uma janela
    # larga depois do início evita balanceá-los.
    sl_start = regiao.find("new Richfaces.Slider")
    if sl_start == -1:
        return None
    block = regiao[sl_start : sl_start + 2500]
    sl = re.match(r'new Richfaces\.Slider\("([^"]+)"', block)
    max_match = re.search(r"'maxValue':'(\d+)'", block)
    # No ``onchange``, as aspas vêm escapadas (``\'similarityGroupingId\'``).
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


_DATASCROLLER_RE = re.compile(r"new Richfaces\.Datascroller\('([^']+)'.{0,80}?A4J\.AJAX\.Submit\('([^']+)'", re.DOTALL)


def _paginador_do_polo(regiao: str, detail_html: str, _tribunal: str) -> PaginadorDoPolo | None:
    """O ``Datascroller`` da ``regiao``, que vem também com uma página só; ``None`` sem as coordenadas do ``POST``."""
    scroller = _DATASCROLLER_RE.search(regiao)
    view_state = _VIEW_STATE_RE.search(detail_html)
    if scroller is None or view_state is None:
        return None
    return PaginadorDoPolo(form_id=scroller.group(2), scroller_id=scroller.group(1), view_state=view_state.group(1))


def fetch_movs_page(
    scraper: _RaspadorTRF,
    base_url: str,
    info: Paginador,
    page: int,
    ca_token: str,
) -> str:
    """A página ``page`` (2..N) de uma tabela paginada, como fragmento Ajax.

    Ao contrário do detalhe (latin-1), a resposta declara e usa UTF-8.
    """
    url = base_url + DETAIL_PATH
    resp = requisitar_pelo_raspador(scraper)(
        "POST",
        url,
        data=info.campos(page),
        perfil="cpopg",
        headers={
            "Referer": f"{url}?{scraper.PARAMETRO_DO_DETALHE}={ca_token}",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        },
        on_response=conferir_bloqueio(scraper),
    )
    return resp.content.decode("utf-8")


_TBODY_OPEN_RE = re.compile(r'<tbody[^>]*\bid="(?:[^"]*:)?processoEvento:tb"[^>]*>', re.IGNORECASE)
_DOCS_TBODY_OPEN_RE = re.compile(r'<tbody[^>]*\bid="[^"]*:processoDocumentoGridTab:tb"[^>]*>', re.IGNORECASE)


def _limites_do_corpo(html: str, tbody: re.Pattern[str]) -> tuple[int, int] | None:
    """Início e fim do conteúdo do ``<tbody>`` aberto por ``tbody``, ou ``None`` quando ele falta ou não fecha."""
    m = tbody.search(html)
    fim = html.find(_TBODY_CLOSE, m.end()) if m else -1
    return None if m is None or fim == -1 else (m.end(), fim)


def corpo_da_tabela(html: str, tbody: re.Pattern[str]) -> str | None:
    """O conteúdo (as linhas) do ``<tbody>`` aberto por ``tbody``, ou ``None`` quando ele falta ou não fecha."""
    limites = _limites_do_corpo(html, tbody)
    return None if limites is None else html[limites[0] : limites[1]]


_DOC_URL_RE = re.compile(
    r"documentoSemLoginHTML\.seam\?ca=([0-9a-f]+)(?:&amp;|&)idProcessoDoc=(\d+)"
)


def extract_documento_urls(detail_html: str) -> list[tuple[str, str]]:
    """Os pares ``(ca, id_processo_doc)`` das peças do detalhe, na ordem do HTML e sem repetir peça.

    O token ``ca`` é da conversa Seam do detalhe: a peça tem de ser pedida na
    mesma sessão, ou o PJe redireciona ao login.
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
    scraper: _RaspadorTRF,
    base_url: str,
    ca_token: str,
    id_processo_doc: str,
) -> bytes:
    """``GET`` do visualizador da peça; devolve os bytes, conferidos como :data:`PECA`.

    O XHTML (ISO-8859-1) traz as imagens como ``data:``, então se grava como um ``.html`` só.

    Raises:
        SessaoExpiradaError: A peça foi redirecionada pelo login.
        PaginaInesperadaError: A resposta não é o visualizador da peça.
    """
    url = base_url + DOC_HTML_PATH
    resp = requisitar_pelo_raspador(scraper)(
        "GET",
        url,
        params={"ca": ca_token, "idProcessoDoc": id_processo_doc, "codigo": ""},
        perfil="cpopg",
        headers={"Referer": base_url + DETAIL_PATH},
        on_response=conferir_bloqueio(scraper),
    )
    return conferir(resp, PECA, scraper.TRIBUNAL_NAME, url=resp.url).content


# ---------------------------------------------------------------------------
# Conferência das tabelas paginadas
# ---------------------------------------------------------------------------


#: Linhas por página das movimentações e dos documentos.
LINHAS_POR_PAGINA = 15


class TabelaPaginada(NamedTuple):
    """Uma tabela do detalhe paginada pelo Richfaces.

    Attributes:
        itens: O que a tabela lista, para as mensagens (``"movimentações"``).
        painel: Marcador do painel da tabela no detalhe.
        fim: Marcador que encerra o painel, ou ``None`` até o fim do HTML.
        tbody: O ``<tbody>`` das linhas, no detalhe e nas páginas 2..N.
        linhas_por_pagina: Quantas linhas a página cheia traz.
        paginador: Acha no painel o controle que pede as páginas 2..N.
        pagina_ativa: O número da página na resposta. Com ele, a página repetida se reconhece por ele e não pelas
            linhas, que num polo se repetem (o mesmo advogado sob cada parte).
        pode_faltar: O painel sem linhas, sem contagem e sem paginador é uma tabela vazia, e não uma página errada.
    """

    itens: str
    painel: str
    fim: str | None
    tbody: re.Pattern[str]
    linhas_por_pagina: int = LINHAS_POR_PAGINA
    paginador: Callable[[str, str, str], Paginador | None] = _paginador
    pagina_ativa: re.Pattern[str] | None = None
    pode_faltar: bool = False

    @property
    def pagina(self) -> PaginaEsperada:
        """A página 2..N da tabela, reconhecida pelo ``<tbody>`` dela (``tribunal`` vazio)."""
        return PaginaEsperada(
            "",
            f"página de {self.itens}",
            self.tbody.search,
            f"uma página da tabela de {self.itens}",
            _MOTIVO_PAGINA_DE_ERRO,
        )

    def mesclar(self, detail_html: str, extras: list[str]) -> str:
        """O detalhe com as linhas das páginas 2..N no fim do ``<tbody>`` da tabela.

        Sem páginas extras ou sem o ``<tbody>``, volta ``detail_html`` como está. Os ids
        repetidos das linhas não importam: o parser lê as células.
        """
        limites = _limites_do_corpo(detail_html, self.tbody) if extras else None
        if limites is None:
            return detail_html
        fim = limites[1]
        return detail_html[:fim] + "".join(corpo_da_tabela(p, self.tbody) or "" for p in extras) + detail_html[fim:]


MOVIMENTACOES = TabelaPaginada("movimentações", _MOVS_PANEL_MARKER, _DOCS_PANEL_MARKER, _TBODY_OPEN_RE)
DOCUMENTOS = TabelaPaginada("documentos", _DOCS_PANEL_MARKER, None, _DOCS_TBODY_OPEN_RE)


def tabela_do_polo(itens: str, painel: str, fim: str, lista: str) -> TabelaPaginada:
    """A tabela das partes de um polo; ``lista`` é a expressão do id dela, sem o prefixo ``j_idNNN:``."""
    return TabelaPaginada(
        itens,
        painel,
        fim,
        re.compile(rf'<tbody[^>]*\bid="(?:[^"]*:)?{lista}:tb"[^>]*>', re.IGNORECASE),
        linhas_por_pagina=10,
        paginador=_paginador_do_polo,
        pagina_ativa=re.compile(r'class="rich-datascr-act[^"]*"[^>]*>\s*(\d+)\s*<'),
        pode_faltar=True,
    )


def _polo(itens: str, tabela: str, fim: str) -> TabelaPaginada:
    return tabela_do_polo(itens, f"{tabela}ResumidoDiv", fim, rf"{tabela}Resumido\w+")


POLO_ATIVO = _polo("partes do polo ativo", "processoPartesPoloAtivo", "processoPartesPoloPassivoResumidoDiv")
POLO_PASSIVO = _polo(
    "partes do polo passivo", "processoPartesPoloPassivo", "processoParteOutrosInteressadosResumidoDiv"
)
OUTROS_INTERESSADOS = _polo("outros interessados", "processoParteOutrosInteressados", _MOVS_PANEL_MARKER)

# O resumo sob cada tabela do detalhe: ``<span ...>106 resultados encontrados</span>`` ou, no PJe 1.x do TRF5,
# ``Foram encontrados:  109 resultados``.
_CONTAGEM_RE = re.compile(r">\s*(?:Foram encontrados:\s*)?(\d+) resultados(?: encontrados)?\s*<")


def linhas_da_tabela(html: str, tabela: TabelaPaginada) -> list[str] | None:
    """O texto de cada linha do ``<tbody>`` da tabela, ou ``None`` quando ``html`` não o tem.

    O texto, e não o HTML, identifica a linha: os ids recomeçam a cada página.
    """
    linhas = corpo_da_tabela(html, tabela.tbody)
    if linhas is None:
        return None
    corpo = parse_html(f'<table><tbody id="__juscraper_tb">{linhas}</tbody></table>')
    tbody = css_first(corpo, "tbody#__juscraper_tb")
    if tbody is None:
        return []
    return [" ".join(element_text(tr, " ").split()) for tr in tbody if tr.tag == "tr"]


def _contagem_do_painel(regiao: str | None) -> int | None:
    """O ``N resultados encontrados`` do painel, ou ``None`` quando ele falta ou aparece mais de uma vez."""
    contagens = _CONTAGEM_RE.findall(regiao) if regiao else []
    return int(contagens[0]) if len(contagens) == 1 else None


class Paginacao(NamedTuple):
    """Total de páginas de uma tabela, o controle que as pede e a conferência delas."""

    n_pags: int
    paginador: Paginador | None
    conferencia: ConferenciaDePaginas


def paginacao_da_tabela(detail_html: str, tabela: TabelaPaginada, tribunal: str) -> Paginacao | None:
    """As páginas da tabela pela contagem do painel, conferida com o slider e com a página 1.

    ``None`` quando o detalhe não traz o painel da tabela, ou quando o traz vazio e ela
    ``pode_faltar`` (o processo sem polo passivo). O total sai da
    contagem (``N resultados encontrados``), não do slider: o sample
    ``detail_normal.html`` (TRF1) veio sem slider com 106 movimentações, que
    sairiam só com as 15 da página 1. Com mais de uma página, a página 1 tem de
    vir cheia, porque outro tamanho de página pode dar o mesmo total de páginas
    (41 a 45 linhas dão 3 páginas de 15 ou de 20).

    Raises:
        PaginaInesperadaError: Contagem ausente, página 1 incoerente com ela, ou slider
            ausente ou com outro total quando há mais de uma página.
    """
    regiao = _regiao(detail_html, tabela.painel, tabela.fim)
    if regiao is None:
        return None
    linhas = linhas_da_tabela(detail_html, tabela)
    n_linhas = None if linhas is None else len(linhas)
    n_resultados = _contagem_do_painel(regiao)
    if tabela.pode_faltar and not linhas and n_resultados is None and "Richfaces.Datascroller" not in regiao:
        return None
    n_pags = resolve_total_pages(
        n_resultados,
        resultados_por_pagina=tabela.linhas_por_pagina,
        tribunal=tribunal,
        n_linhas=n_linhas,
    )
    paginador = tabela.paginador(regiao, detail_html, tribunal)
    total_do_paginador = paginador.max_pages if paginador else 1
    if total_do_paginador is not None and total_do_paginador != n_pags:
        slider = f"aponta {paginador.max_pages}" if paginador else "não aparece"
        raise PaginaInesperadaError(
            f"{tribunal}: a tabela de {tabela.itens} tem {n_resultados} linhas, {n_pags} páginas de "
            f"{tabela.linhas_por_pagina}, mas o paginador do detalhe {slider}.",
            tribunal=tribunal,
            etapa="contagem",
        )
    conferencia = ConferenciaDePaginas(
        tribunal,
        n_pags=n_pags,
        n_resultados=n_resultados,
        itens=tabela.itens,
        resultados_por_pagina=tabela.linhas_por_pagina,
    )
    conferencia.conferir(1, n_linhas, chaves=_chaves(tabela, linhas))
    return Paginacao(n_pags, paginador, conferencia)


def _chaves(tabela: TabelaPaginada, linhas: list[str] | None) -> list[str]:
    """O que identifica a página na conferência de repetidas; nada quando ela se reconhece por ``pagina_ativa``."""
    return [] if linhas is None or tabela.pagina_ativa else linhas


def _exigir_a_pagina_pedida(html: str, tabela: TabelaPaginada, pagina: int, tribunal: str) -> None:
    """Levanta se ``pagina_ativa`` diz que a resposta é outra página, ou não diz qual é."""
    if tabela.pagina_ativa is None:
        return
    ativa = tabela.pagina_ativa.search(html)
    if ativa is None or int(ativa.group(1)) != pagina:
        veio = f"veio a página {ativa.group(1)}" if ativa else "a resposta não diz qual página é"
        raise PaginaInesperadaError(
            f"{tribunal}: pedida a página {pagina} das {tabela.itens}, {veio}.",
            tribunal=tribunal,
            etapa="paginação",
            pagina=pagina,
        )


def com_paginas_extras(
    scraper: _RaspadorTRF, detail_html: str, tabela: TabelaPaginada, ca_token: str
) -> str:
    """O detalhe com as linhas das páginas 2..N da tabela, cada página conferida antes de entrar.

    A falha derruba o processo: o detalhe sem parte das linhas não sai como completo.

    Raises:
        SessaoExpiradaError: A página voltou como o redirecionamento ao login.
        PaginaInesperadaError: Contagem ausente ou divergente do slider, ou página vazia,
            repetida ou diferente da pedida.
    """
    tribunal = scraper.TRIBUNAL_NAME
    paginacao = paginacao_da_tabela(detail_html, tabela, tribunal)
    if paginacao is None or paginacao.paginador is None:
        return detail_html
    esperada = tabela.pagina
    extras: list[str] = []
    for pagina in range(2, paginacao.n_pags + 1):
        with scraper.intervalo_entre_pedidos.pedido(scraper.sleep_time):
            html = fetch_movs_page(scraper, scraper.BASE_URL, paginacao.paginador, pagina, ca_token)
        linhas = linhas_da_tabela(conferir(html, esperada, tribunal, pagina=pagina), tabela)
        _exigir_a_pagina_pedida(html, tabela, pagina, tribunal)
        paginacao.conferencia.conferir(
            pagina, None if linhas is None else len(linhas), chaves=_chaves(tabela, linhas)
        )
        extras.append(html)
    return tabela.mesclar(detail_html, extras)
