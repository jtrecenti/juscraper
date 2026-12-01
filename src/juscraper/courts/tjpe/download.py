"""Downloads raw results from the TJPE jurisprudence search.

The TJPE website is a stateful JSF/RichFaces application.  The search flow is:

1. GET  consulta.xhtml          -> obtain JSESSIONID + ViewState
2. POST consulta.xhtml          -> results page (single type) or "escolha" page (multiple types)
3. (if escolha) POST escolhaResultado.xhtml -> results page 1
4. AJAX POST resultado.xhtml    -> paginate to page N
"""

import functools
import logging
import math
import re
import time
from collections.abc import Callable

import pandas as pd
from bs4 import BeautifulSoup, Tag

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import BuscaRecusadaError, ColetaParcialError
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import AvisoVazio, Contagem, Paginas, baixar_paginas_pedidas, extract_count_with_cascade

from .parse import cjsg_parse, mensagens_de_validacao
from .schemas import TipoDecisao

logger = logging.getLogger(__name__)

BASE_URL = "https://www.tjpe.jus.br/consultajurisprudenciaweb/xhtml/consulta"

CONSULTA_URL = f"{BASE_URL}/consulta.xhtml"
ESCOLHA_URL = f"{BASE_URL}/escolhaResultado.xhtml"
RESULTADO_URL = f"{BASE_URL}/resultado.xhtml"

RESULTS_PER_PAGE = 5

# Hint do calendario RichFaces (mes/ano corrente exibido pelo widget). O
# backend nao filtra por esses campos — sao echo do estado UI. Congelados
# para permitir matching byte-a-byte nos contratos offline. O navegador manda
# o mes da data escolhida; com "04/2026" no lugar, a busca com data traz os
# mesmos documentos (01/12/2026).
_CURRENT_DATE_HINT = "04/2026"

# Submit button ID padrao quando o regex de extracao nao casa em `search_html`.
# O ID real vem do JS `jsfcljs(...)` na pagina de consulta.
DEFAULT_SUBMIT_ID = "formPesquisaJurisprudencia:j_id101"

# Cascata da contagem: o cabeçalho "Documentos encontrados: N" da página de
# resultados e as células "N documentos encontrados" da página de escolha.
_PAGINATION_CSS_SELECTORS: tuple[str, ...] = (
    "div.resultado-header table.table-header-resultado",
    "div.escolha-resultado-table td.text-right",
)
_ROTULO_RE = re.compile(r"Documentos\s+encontrados:\s*(\d+)", re.IGNORECASE)
_PAGINATION_REGEXES: tuple[re.Pattern[str], ...] = (
    _ROTULO_RE,
    re.compile(r"(\d+)\s+documentos\s+encontrados", re.IGNORECASE),
)
_ZERO_MARKERS: tuple[str, ...] = ("nenhum documento encontrado",)
# Na contagem, o aviso só vale nas células da tabela de escolha do tipo, onde
# o portal o põe no lugar de "N documentos encontrados".
_AVISO_VAZIO = AvisoVazio(("div.escolha-resultado-table td",), _ZERO_MARKERS)


def extract_viewstate(html: str) -> str:
    """Extract javax.faces.ViewState from the HTML."""
    match = re.search(
        r'name="javax\.faces\.ViewState"[^>]*value="([^"]*)"', html
    )
    if not match:
        raise ValueError("Could not find javax.faces.ViewState in response")
    return match.group(1)


def extract_total_docs(html: str) -> int:
    """Lê o total de documentos do cabeçalho ou da página de escolha (refs #87).

    Sem os seletores, o HTML da página (``fallback_html``) só é lido com o
    rótulo "Documentos encontrados: N", que exige os dois-pontos: "3 documentos
    encontrados" numa ementa não vira total. O aviso de busca vazia só vale
    quando nenhuma contagem aparece, e só nas células da tabela de escolha.
    """
    soup = BeautifulSoup(html, "html.parser")
    n = extract_count_with_cascade(soup, css_selectors=_PAGINATION_CSS_SELECTORS, regex_patterns=_PAGINATION_REGEXES)
    if n is None:
        n = extract_count_with_cascade(
            soup, regex_patterns=(_ROTULO_RE,), aviso_vazio=_AVISO_VAZIO, fallback_html=True
        )
    return n if n is not None else 0


def is_results_page(html: str) -> bool:
    """Check if the HTML is a results page (not the escolha page).

    Case-insensitive: a results page traz o rotulo ``Documentos encontrados:``
    (com dois pontos — distingue da escolha) e o cabecalho ``Documento 1``.
    """
    html_lower = html.lower()
    return "documentos encontrados:" in html_lower and "documento 1" in html_lower


def is_escolha_page(html: str) -> bool:
    """Check if we got the 'escolha' page (choose result type).

    Case-insensitive: a pagina de escolha traz ``N documentos encontrados``
    (sem dois pontos) e nao tem o cabecalho ``Documento 1`` da pagina de
    resultados.
    """
    html_lower = html.lower()
    return "documentos encontrados" in html_lower and "documento 1" not in html_lower


def is_sem_resultados_page(html: str) -> bool:
    """Diz se o portal respondeu que nenhum tipo de decisão tem documento.

    É a página de escolha em que cada tipo pedido traz ``Nenhum documento
    encontrado`` no lugar de ``N documentos encontrados``.
    """
    html_lower = html.lower()
    sem_documento = any(marcador in html_lower for marcador in _ZERO_MARKERS)
    return sem_documento and "documentos encontrados" not in html_lower


def _link_corresponde_tipo(link: Tag, tipo: str) -> bool:
    """Diz se o link é o de resultados e se a primeira célula da sua linha rotula o tipo pedido."""
    if "documentos encontrados" not in link.get_text():
        return False
    celula = link.find_parent("td")
    if not celula:
        return False
    linha = celula.find_parent("tr")
    return linha is not None and _rotulo_da_linha(linha) == tipo


def _rotulo_da_linha(linha: Tag) -> str:
    """Texto do ``<label>`` da primeira célula da linha da escolha; vazio sem ele."""
    celula_rotulo = linha.find("td")
    rotulo = celula_rotulo.find("label") if celula_rotulo else None
    texto: str = rotulo.get_text(strip=True) if rotulo else ""
    return texto


def extract_escolha_button_id(html: str, tipo: str = "Acórdãos") -> str:
    """Extract the form submit ID for the result type link on the escolha page."""
    soup = BeautifulSoup(html, "html.parser")
    for link in soup.find_all("a", onclick=True):
        if not _link_corresponde_tipo(link, tipo):
            continue
        onclick = str(link["onclick"])
        match = re.search(r"'([^']+)':'[^']+'", onclick)
        if match:
            return match.group(1)
    raise ValueError(f"Could not find escolha button for '{tipo}'")


def tipo_zerado_na_escolha(html: str, tipo: str) -> bool:
    """Diz se a linha do ``tipo`` na escolha traz ``Nenhum documento encontrado`` no lugar do link.

    A linha fora do formato conhecido não conta como zerada.
    """
    soup = BeautifulSoup(html, "html.parser")
    for texto in soup.find_all(string=lambda t: any(m in t.lower() for m in _ZERO_MARKERS)):
        linha = texto.find_parent("tr")
        if linha is not None and _rotulo_da_linha(linha) == tipo:
            return True
    return False


def extract_pagination_ids(html: str) -> tuple[str, str]:
    """Extract the form ID and datascroller ID for AJAX pagination."""
    # The datascroller ID reveals the form ID (e.g. "j_id81:j_id87")
    scroller_match = re.search(
        r'class="rich-datascr[^"]*"\s+id="([^"]+)"', html
    )
    if scroller_match:
        scroller_id = scroller_match.group(1)
        form_id = scroller_id.split(":")[0]
    else:
        # Fallback: find the form with class form-consulta
        form_match = re.search(
            r'<form id="([^"]+)"[^>]*class="form-consulta"', html
        )
        form_id = form_match.group(1) if form_match else "j_id81"
        scroller_id = f"{form_id}:j_id87"

    return form_id, scroller_id


def extract_submit_id(search_html: str | None) -> str:
    """Extract the form submit button ID from the consulta.xhtml HTML.

    The ID comes from a ``jsfcljs(..., {'<form>:<id>':'...'}...)>Pesquisar``
    JavaScript call. Falls back to :data:`DEFAULT_SUBMIT_ID` quando o regex
    nao casa (defensivo — historicamente estavel).
    """
    if not search_html:
        return DEFAULT_SUBMIT_ID
    match = re.search(
        r"jsfcljs\([^)]+\{'(formPesquisaJurisprudencia:[^']+)'"
        r"[^)]*\)[^>]*>Pesquisar",
        search_html,
    )
    return match.group(1) if match else DEFAULT_SUBMIT_ID


def build_cjsg_form_body(
    viewstate: str,
    submit_id: str,
    pesquisa: str | None,
    *,
    data_julgamento_inicio: str | None = None,
    data_julgamento_fim: str | None = None,
    relator: str | None = None,
    classe: str | None = None,
    assunto: str | None = None,
    meio_tramitacao: str | None = None,
    tipo_decisao: str = "acordaos",
    current_date_hint: str = _CURRENT_DATE_HINT,
) -> dict[str, str]:
    """Build the form-encoded body for the TJPE CJSG search ``POST consulta.xhtml``.

    Inclui apenas os campos que o JSF/RichFaces aceita; os tres checkboxes
    de tipo (``tipoAcordao`` / ``tipoDecisaoMonocratica`` / ``tipoTodos``)
    so aparecem quando ativos (ausencia difere de string vazia para o
    backend). Todos os valores sao retornados como strings para que
    :func:`responses.matchers.urlencoded_params_matcher` possa ser usado
    com ``allow_blank=True`` nos contratos. ``None`` em qualquer filtro
    opcional e tratado como string vazia (sem filtro).
    """
    body: dict[str, str] = {
        "formPesquisaJurisprudencia": "formPesquisaJurisprudencia",
        "formPesquisaJurisprudencia:inputBuscaSimples": pesquisa or "",
        "tipo_processo": "NPU",
        "formPesquisaJurisprudencia:j_id46": "",
        "formPesquisaJurisprudencia:j_id48": "",
        "formPesquisaJurisprudencia:numeroAntigoDigito": "",
        "formPesquisaJurisprudencia:numeroAntigoBarramento": "",
        "formPesquisaJurisprudencia:j_id59InputDate": data_julgamento_inicio or "",
        "formPesquisaJurisprudencia:j_id59InputCurrentDate": current_date_hint,
        "formPesquisaJurisprudencia:periodoFimInputDate": data_julgamento_fim or "",
        "formPesquisaJurisprudencia:periodoFimInputCurrentDate": current_date_hint,
        "formPesquisaJurisprudencia:selectRelator": relator or "",
        "formPesquisaJurisprudencia:selectClasseCNJ": classe or "",
        "formPesquisaJurisprudencia:selectAssuntoCNJ": assunto or "",
        "formPesquisaJurisprudencia:selectMeioTramitacao": meio_tramitacao or "",
        "javax.faces.ViewState": viewstate,
        submit_id: submit_id,
    }
    if tipo_decisao in ("acordaos", "todos"):
        body["formPesquisaJurisprudencia:tipoAcordao"] = "on"
    if tipo_decisao in ("monocraticas", "todos"):
        body["formPesquisaJurisprudencia:tipoDecisaoMonocratica"] = "on"
    if tipo_decisao == "todos":
        body["formPesquisaJurisprudencia:tipoTodos"] = "on"
    return body


def step1_get_session(request_fn: RequestFn) -> tuple[str, str]:
    """GET the search page; return (HTML, ViewState)."""
    resp = request_fn("GET", CONSULTA_URL, perfil="cjsg")
    resp.encoding = resp.apparent_encoding
    return resp.text, extract_viewstate(resp.text)


def step2_post_search(
    request_fn: RequestFn,
    viewstate: str,
    pesquisa: str,
    data_julgamento_inicio: str | None = None,
    data_julgamento_fim: str | None = None,
    relator: str | None = None,
    classe: str | None = None,
    assunto: str | None = None,
    meio_tramitacao: str | None = None,
    tipo_decisao: str = "acordaos",
    search_html: str | None = None,
) -> tuple[str, str]:
    """POST the search form; return (response HTML, ViewState).

    The response is either the results page directly (single type)
    or the escolha page (multiple types).
    """
    submit_id = extract_submit_id(search_html)
    data = build_cjsg_form_body(
        viewstate=viewstate,
        submit_id=submit_id,
        pesquisa=pesquisa,
        data_julgamento_inicio=data_julgamento_inicio,
        data_julgamento_fim=data_julgamento_fim,
        relator=relator,
        classe=classe,
        assunto=assunto,
        meio_tramitacao=meio_tramitacao,
        tipo_decisao=tipo_decisao,
    )
    resp = request_fn("POST", CONSULTA_URL, data=data, perfil="cjsg")
    resp.encoding = resp.apparent_encoding
    return resp.text, extract_viewstate(resp.text)


def step3_choose_tipo(
    request_fn: RequestFn,
    viewstate: str,
    escolha_html: str,
    tipo: str = "Acórdãos",
) -> tuple[str, str]:
    """POST to choose Acordaos or Decisoes Monocraticas; return (results HTML, ViewState)."""
    button_id = extract_escolha_button_id(escolha_html, tipo)

    data = {
        "resultadoForm": "resultadoForm",
        "javax.faces.ViewState": viewstate,
        button_id: button_id,
    }
    resp = request_fn("POST", ESCOLHA_URL, data=data, perfil="cjsg")
    resp.encoding = resp.apparent_encoding
    return resp.text, extract_viewstate(resp.text)


def step4_paginate(
    request_fn: RequestFn,
    viewstate: str,
    form_id: str,
    scroller_id: str,
    pesquisa: str,
    page_number: int,
) -> str:
    """AJAX POST to fetch a specific page; return HTML."""
    data = {
        "AJAXREQUEST": "_viewRoot",
        form_id: form_id,
        "hiddenPesquisaLivre": pesquisa or "",
        "javax.faces.ViewState": viewstate,
        scroller_id: str(page_number),
        "AJAX:EVENTS_COUNT": "1",
    }
    headers = {
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    }
    resp = request_fn("POST", RESULTADO_URL, data=data, headers=headers, perfil="cjsg")
    resp.encoding = resp.apparent_encoding
    return resp.text


#: Os meios de tramitação que a busca sem ``meio_tramitacao`` pede, nesta ordem.
MEIOS_DE_TRAMITACAO: tuple[str, ...] = ("FISICO", "ELETRONICO")


def _avisar_busca_vazia(pesquisa: str, onde: str = "") -> None:
    """Avisa que o portal respondeu "Nenhum documento encontrado" e que o resultado sai vazio."""
    avisar(
        f"TJPE cjsg: o portal respondeu 'Nenhum documento encontrado' para a busca {pesquisa!r}{onde}, "
        "e o resultado sai vazio. Se a busca deveria trazer resultados, confira no portal "
        f"({CONSULTA_URL}): com a pesquisa fora do ar, ele responde assim mesmo a buscas com documentos, "
        "às vezes só às que têm data de julgamento ou só às monocráticas."
    )


def cjsg_download(
    pesquisa: str,
    paginas: Paginas | None = None,
    *,
    request_fn: RequestFn,
    data_julgamento_inicio: str | None = None,
    data_julgamento_fim: str | None = None,
    relator: str | None = None,
    classe: str | None = None,
    assunto: str | None = None,
    meio_tramitacao: str | None = None,
    tipo_decisao: str = "acordaos",
    sleep_time: float = 1.0,
    ao_vazio: Callable[[str], None] = _avisar_busca_vazia,
) -> list[str]:
    """Download raw HTML pages from the TJPE jurisprudence search.

    Faz uma busca só, com o ``meio_tramitacao`` dado; a busca sem meio, que
    pede os dois, é :func:`cjsg_download_dos_meios`.

    Args:
        pesquisa: Termo de busca livre.
        paginas: Paginas 1-based; ``None`` busca todas.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
            Em uso normal e ``TJPEScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``).
        data_julgamento_inicio: Data inicial de julgamento, ja no formato
            do formulario.
        data_julgamento_fim: Data final de julgamento, ja no formato do
            formulario.
        relator: Nome do relator, igual ao valor do dropdown do formulario.
        classe: Codigo CNJ da classe.
        assunto: Codigo CNJ do assunto.
        meio_tramitacao: ``"FISICO"`` ou ``"ELETRONICO"``; ver
            :meth:`~juscraper.courts.tjpe.client.TJPEScraper.cjsg`.
        tipo_decisao: ``"acordaos"``, ``"monocraticas"`` ou ``"todos"``; ver
            :meth:`~juscraper.courts.tjpe.client.TJPEScraper.cjsg`.
        sleep_time: Pausa, em segundos, antes de cada requisição depois da
            primeira; o client passa ``self.sleep_time``.
        ao_vazio: Chamada com ``pesquisa`` quando o portal responde "Nenhum
            documento encontrado"; o padrão avisa.
            :func:`cjsg_download_dos_meios` anota o meio vazio e avisa só
            quando os dois voltam assim.

    Returns a list of HTML strings, one per page.
    """
    tipo_label = {
        "acordaos": "Acórdãos",
        "monocraticas": "Decisões Monocráticas",
    }.get(tipo_decisao, "Acórdãos")

    # Step 1 - GET search page
    search_html, vs = step1_get_session(request_fn)
    time.sleep(sleep_time)

    # Step 2 - POST search form
    response_html, vs = step2_post_search(
        request_fn, vs, pesquisa,
        data_julgamento_inicio=data_julgamento_inicio,
        data_julgamento_fim=data_julgamento_fim,
        relator=relator,
        classe=classe,
        assunto=assunto,
        meio_tramitacao=meio_tramitacao,
        tipo_decisao=tipo_decisao,
        search_html=search_html,
    )
    time.sleep(sleep_time)

    if is_sem_resultados_page(response_html):
        ao_vazio(pesquisa)
        return []

    # Step 2 may return results directly (single type) or escolha page (multiple types)
    if is_escolha_page(response_html):
        # Step 3 - choose result type. Em "todos", vale a monocrática quando
        # a escolha dá os acórdãos como zerados.
        if tipo_decisao == "todos" and tipo_zerado_na_escolha(response_html, tipo_label):
            tipo_label = "Decisões Monocráticas"
        results_html, vs = step3_choose_tipo(request_fn, vs, response_html, tipo_label)
    elif is_results_page(response_html):
        results_html = response_html
    elif mensagem := mensagens_de_validacao(response_html):
        raise BuscaRecusadaError(mensagem, tribunal="TJPE", etapa="cjsg", url=CONSULTA_URL)
    else:
        raise ValueError(
            "TJPE cjsg: a busca devolveu uma página fora dos formatos conhecidos "
            "(nem resultados, nem escolha do tipo, nem 'Nenhum documento encontrado')."
        )

    total_docs = extract_total_docs(results_html)
    if total_docs == 0:
        logger.info("TJPE: no documents found for '%s'", pesquisa)
        return []

    total_pages = math.ceil(total_docs / RESULTS_PER_PAGE)
    logger.info("TJPE: %d documents found (%d pages)", total_docs, total_pages)

    form_id, scroller_id = extract_pagination_ids(results_html)

    # A busca abre na página 1, que traz o total; ela vai ao laço comum em
    # ``pagina_1``, e as demais saem de ``buscar``.
    return baixar_paginas_pedidas(
        paginas,
        functools.partial(step4_paginate, request_fn, vs, form_id, scroller_id, pesquisa),
        Contagem(n_pags=total_pages, n_resultados=total_docs),
        tribunal="TJPE",
        ler_parcial=cjsg_parse,
        sleep_time=sleep_time,
        pagina_1=results_html,
    )


def cjsg_download_dos_meios(
    pesquisa: str,
    paginas: Paginas | None = None,
    *,
    request_fn: RequestFn,
    meio_tramitacao: str | None = None,
    tipo_decisao: TipoDecisao = "acordaos",
    sleep_time: float = 1.0,
    **filtros: str | None,
) -> list[str]:
    """Baixa a busca do meio de tramitação pedido ou, sem ele, a dos dois meios, uma depois da outra.

    Sem ``meio_tramitacao``, a opção "Ambos" do formulário nem sempre junta
    os processos físicos e os eletrônicos (ver
    :meth:`~juscraper.courts.tjpe.client.TJPEScraper.cjsg`). Por isso a busca
    sem meio faz a de ``"FISICO"`` e depois a de ``"ELETRONICO"``, cada uma
    com o fluxo inteiro de :func:`cjsg_download` (o backend JSF guarda na
    sessão uma busca de cada vez), e junta as páginas. ``paginas`` vale para
    cada meio. O aviso de "Nenhum documento encontrado" sai só quando os dois
    respondem assim: um meio vazio é comum.

    Args:
        pesquisa: Termo de busca livre.
        paginas: Páginas 1-based de cada meio; ``None`` busca todas.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        meio_tramitacao: ``"FISICO"`` ou ``"ELETRONICO"`` faz uma busca só;
            ``None`` ou ``""`` faz as duas.
        tipo_decisao: ``"acordaos"``, ``"monocraticas"`` ou ``"todos"``.
        sleep_time: Pausa, em segundos, antes de cada requisição depois da
            primeira, inclusive entre as duas buscas.
        **filtros: Os demais filtros de :func:`cjsg_download` (datas,
            ``relator``, ``classe``, ``assunto``).

    Returns:
        As páginas HTML do primeiro meio e depois as do segundo.

    Raises:
        ColetaParcialError: Quando a busca de um meio falha com páginas já
            baixadas, deste ou do meio anterior: ``resultado`` traz as páginas
            lidas dos dois, e a mensagem diz o meio a refazer com
            ``meio_tramitacao=``.
        Exception: A falha da primeira busca, sem página a guardar, sobe
            como veio (``BuscaRecusadaError``, ``requests.HTTPError``,
            ``ValueError`` etc.), como em :func:`cjsg_download`.
    """

    def baixar(meio: str, ao_vazio: Callable[[str], None] = _avisar_busca_vazia) -> list[str]:
        return cjsg_download(
            pesquisa,
            paginas,
            request_fn=request_fn,
            meio_tramitacao=meio,
            tipo_decisao=tipo_decisao,
            sleep_time=sleep_time,
            ao_vazio=ao_vazio,
            **filtros,
        )

    if meio_tramitacao:  # "" seria a opção "Ambos", a que perde processos
        return baixar(meio_tramitacao)
    baixadas: list[str] = []
    vazios: list[str] = []
    for posicao, meio in enumerate(MEIOS_DE_TRAMITACAO):
        if posicao:
            time.sleep(sleep_time)
        try:
            baixadas += baixar(meio, vazios.append)
        except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
            seguinte = MEIOS_DE_TRAMITACAO[posicao + 1] if posicao + 1 < len(MEIOS_DE_TRAMITACAO) else None
            _levantar_parcial_dos_meios(exc, baixadas, meio, seguinte, tipo_decisao)
            raise
    if len(vazios) == len(MEIOS_DE_TRAMITACAO):
        _avisar_busca_vazia(pesquisa, " nos dois meios de tramitação")
    return baixadas


def _levantar_parcial_dos_meios(
    exc: Exception, baixadas: list[str], meio: str, nao_buscado: str | None, tipo_decisao: TipoDecisao
) -> None:
    """Levanta o ``ColetaParcialError`` da busca do ``meio``, se há páginas a guardar.

    ``baixadas`` são as páginas do meio anterior. Quando ``exc`` já é um
    ``ColetaParcialError`` (falha no meio da paginação do ``meio``), o
    ``resultado`` dele entra depois delas. Sem nada a guardar, ou quando
    ``baixadas`` não pode ser lida, volta sem levantar, e quem chamou relança
    ``exc``, como no laço comum.

    Raises:
        ColetaParcialError: Com as páginas lidas dos meios já buscados.
    """
    parcial = exc if isinstance(exc, ColetaParcialError) else None
    if not baixadas and parcial is None:
        return
    partes: list[pd.DataFrame] = []
    if baixadas:
        try:
            partes.append(cjsg_parse(baixadas, tipo_decisao=tipo_decisao))
        except Exception as erro_de_leitura:  # noqa: BLE001 - qualquer falha do parse; quem chamou relança exc
            exc.add_note(
                f"Essa é a busca com meio_tramitacao={meio!r}. As {len(baixadas)} página(s) do meio "
                f"anterior não puderam ser lidas ({erro_de_leitura!r}); o resultado parcial delas se perdeu."
            )
            return
    if parcial is not None:
        partes.append(parcial.resultado)
        mensagem = f"{parcial} Essa é a busca com meio_tramitacao={meio!r}, que vale nas páginas a pedir de novo."
        falhas, causa = parcial.falhas, parcial.__cause__
    else:
        mensagem = (
            f"TJPE cjsg: a busca com meio_tramitacao={meio!r} falhou ({exc!r}), e a coleta parou; "
            f"pode ser refeita com meio_tramitacao={meio!r}."
        )
        falhas, causa = [(None, None, exc)], exc
    if baixadas:
        mensagem += f" As {len(baixadas)} página(s) do meio anterior estão, já lidas, no atributo .resultado do erro."
    if nao_buscado:
        mensagem += f" A busca com meio_tramitacao={nao_buscado!r} não foi feita."
    raise ColetaParcialError(mensagem, resultado=pd.concat(partes, ignore_index=True), falhas=falhas) from causa
