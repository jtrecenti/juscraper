"""Downloads raw results from the TJPE jurisprudence search.

The TJPE website is a stateful JSF/RichFaces application.  The search flow is:

1. GET  consulta.xhtml          -> obtain JSESSIONID + ViewState
2. POST consulta.xhtml          -> results page (single type) or "escolha" page (multiple types)
3. (if escolha) POST escolhaResultado.xhtml -> results page 1
4. AJAX POST resultado.xhtml    -> paginate to page N
"""

import functools
import logging
import re
import time
from collections.abc import Callable

import pandas as pd
from bs4 import BeautifulSoup, Tag

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import BuscaRecusadaError, ColetaParcialError, PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import (
    AvisoVazio,
    PaginaEsperada,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    exigir_pagina,
    extract_count_with_cascade,
)

from .parse import cjsg_parse, is_results_page, recusa_da_busca
from .schemas import InputCJSGTJPE, TipoDecisao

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
# O cabeçalho fica no plural mesmo com 1 documento; a célula da escolha, não:
# "1 documento encontrado" (01/12/2026, sample ``um_documento_escolha.html``).
_CLASSE_DA_ESCOLHA = "escolha-resultado-table"
_TABELA_DA_ESCOLHA = f"div.{_CLASSE_DA_ESCOLHA}"
_PAGINATION_CSS_SELECTORS: tuple[str, ...] = (
    "div.resultado-header table.table-header-resultado",
    f"{_TABELA_DA_ESCOLHA} td.text-right",
)
_ROTULO_RE = re.compile(r"Documentos\s+encontrados:\s*(\d+)", re.IGNORECASE)
# O texto do link de cada tipo na escolha. Sem o número, casaria com o aviso
# "Nenhum documento encontrado".
_LINK_DE_DOCUMENTOS_RE = re.compile(r"(\d+)\s+documentos?\s+encontrados?", re.IGNORECASE)
_PAGINATION_REGEXES: tuple[re.Pattern[str], ...] = (_ROTULO_RE, _LINK_DE_DOCUMENTOS_RE)
# O portal põe o aviso numa célula da tabela de escolha do tipo, no lugar do
# link "N documentos encontrados" (samples ``no_results*.html``). A outra
# célula da linha só traz o rótulo do tipo.
_AVISO_VAZIO = AvisoVazio((f"{_TABELA_DA_ESCOLHA} td",), ("nenhum documento encontrado",))

# Cada documento da lista (:func:`~.parse.is_results_page`) traz o seu índice
# na busca inteira num ``input.resultadoIndexHid`` (1 a 5 na página 1, 6 a 10
# na página 2).
_INDICE_DO_DOCUMENTO = re.compile(r'<input(?=[^>]*\bclass="resultadoIndexHid")[^>]*\bvalue="(\d+)"')


def extract_viewstate(html: str) -> str:
    """Extract javax.faces.ViewState from the HTML."""
    match = re.search(
        r'name="javax\.faces\.ViewState"[^>]*value="([^"]*)"', html
    )
    if not match:
        raise ValueError("Could not find javax.faces.ViewState in response")
    return match.group(1)


def extract_total_docs(html: str) -> int | None:
    """Lê o total de documentos do cabeçalho ou da página de escolha (refs #87).

    Sem os seletores, o HTML da página (``fallback_html``) só é lido com o
    rótulo "Documentos encontrados: N", que exige os dois-pontos: "3 documentos
    encontrados" numa ementa não vira total. O aviso de busca vazia só vale
    quando nenhuma contagem aparece, e só nas células da tabela de escolha.

    Returns:
        O total; ``None`` quando a página não traz a contagem nem o aviso de
            busca vazia (markup novo, resposta parcial). O download levanta
            nesse caso, por :func:`contagem_pelos_resultados`.
    """
    soup = BeautifulSoup(html, "html.parser")
    n = extract_count_with_cascade(soup, css_selectors=_PAGINATION_CSS_SELECTORS, regex_patterns=_PAGINATION_REGEXES)
    if n is None:
        n = extract_count_with_cascade(
            soup, regex_patterns=(_ROTULO_RE,), aviso_vazio=_AVISO_VAZIO, fallback_html=True
        )
    return n


def _tem_link_de_documentos(soup: Tag) -> bool:
    """Diz se a tabela da escolha traz algum link ``N documentos encontrados`` (ou ``1 documento encontrado``)."""
    links = soup.select(f"{_TABELA_DA_ESCOLHA} a")
    return any(_LINK_DE_DOCUMENTOS_RE.search(link.get_text()) for link in links)


def is_escolha_page(html: str) -> bool:
    """Diz se a resposta é a escolha do tipo com algum tipo com documentos.

    É a tabela ``div.escolha-resultado-table`` com ao menos um link ``N
    documentos encontrados``. A página sem a classe da tabela não é parseada.
    """
    return _CLASSE_DA_ESCOLHA in html and _tem_link_de_documentos(BeautifulSoup(html, "html.parser"))


def is_sem_resultados_page(html: str) -> bool:
    """Diz se o portal respondeu que nenhum tipo de decisão tem documento.

    É a página de escolha em que algum tipo pedido traz ``Nenhum documento
    encontrado`` e nenhum traz o link ``N documentos encontrados``. O aviso
    só conta na tabela de escolha: na página de resultados, uma ementa pode
    citar a frase. A página sem a classe da tabela não é parseada.
    """
    if _CLASSE_DA_ESCOLHA not in html:
        return False
    soup = BeautifulSoup(html, "html.parser")
    return _AVISO_VAZIO.presente(soup) and not _tem_link_de_documentos(soup)


# Cada etapa do fluxo JSF confere a resposta antes de ler o ViewState ou a
# contagem: com a sessão expirada, o portal responde 200 com o formulário ou
# com outra etapa, e a lista lida dela sairia vazia sem erro.
_SESSAO_EXPIRADA = "a sessão JSF pode ter expirado, ou o portal devolveu outra etapa do fluxo ou uma página de erro"
_FORMULARIO = PaginaEsperada(
    "TJPE",
    "passo 1: formulário de busca",
    lambda html: 'id="formPesquisaJurisprudencia"' in html,
    "o formulário de busca (formPesquisaJurisprudencia)",
    "o portal devolveu outra página, como uma de erro ou de manutenção",
)
_BUSCA = PaginaEsperada(
    "TJPE",
    "passo 2: busca",
    lambda html: is_results_page(html) or is_escolha_page(html) or is_sem_resultados_page(html),
    "a lista de resultados, a escolha do tipo ou o aviso de busca vazia",
    _SESSAO_EXPIRADA,
)
_ESCOLHA = PaginaEsperada(
    "TJPE", "passo 3: escolha do tipo", is_results_page, "a lista de resultados (resultadoDataTable)", _SESSAO_EXPIRADA
)
_PAGINA = _ESCOLHA._replace(etapa="paginação")


def _documentos(html: str) -> tuple[int, list[str]]:
    """Documentos da lista e o índice de cada um na busca, a chave contra a página repetida.

    Um ``input.resultadoIndexHid`` por documento.
    Toda página que chega ao laço já passou por :func:`exigir_pagina` (a 1 no
    passo 2 ou 3, as demais em :func:`step4_paginate`): é sempre a lista.
    """
    indices = _INDICE_DO_DOCUMENTO.findall(html)
    return len(indices), indices


def _link_corresponde_tipo(link: Tag, tipo: str) -> bool:
    """Diz se o link é o de resultados e se a primeira célula da sua linha rotula o tipo pedido."""
    if not _LINK_DE_DOCUMENTOS_RE.search(link.get_text()):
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
    raise PaginaInesperadaError(
        f"{_ESCOLHA.tribunal} {_ESCOLHA.etapa}: a escolha não traz o link de documentos de {tipo!r}.",
        tribunal=_ESCOLHA.tribunal,
        etapa=_ESCOLHA.etapa,
    )


def tipo_zerado_na_escolha(html: str, tipo: str) -> bool:
    """Diz se a linha do ``tipo`` na escolha traz ``Nenhum documento encontrado`` no lugar do link.

    A linha fora do formato conhecido não conta como zerada.
    """
    soup = BeautifulSoup(html, "html.parser")
    # Com a linha, o seletor do aviso casa as células dela (o ``div`` é ancestral).
    return any(
        _rotulo_da_linha(linha) == tipo and _AVISO_VAZIO.presente(linha)
        for linha in soup.select(f"{_TABELA_DA_ESCOLHA} tr")
    )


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


def extract_submit_id(search_html: str) -> str:
    """Extract the form submit button ID from the consulta.xhtml HTML.

    The ID comes from a ``jsfcljs(..., {'<form>:<id>':'...'}...)>Pesquisar``
    JavaScript call. Falls back to :data:`DEFAULT_SUBMIT_ID` quando o regex
    nao casa (defensivo — historicamente estavel).
    """
    match = re.search(
        r"jsfcljs\([^)]+\{'(formPesquisaJurisprudencia:[^']+)'"
        r"[^)]*\)[^>]*>Pesquisar",
        search_html,
    )
    return match.group(1) if match else DEFAULT_SUBMIT_ID


def build_cjsg_form_body(inp: InputCJSGTJPE, viewstate: str, submit_id: str) -> dict[str, str]:
    """Build the form-encoded body for the TJPE CJSG search ``POST consulta.xhtml``.

    Inclui apenas os campos que o JSF/RichFaces aceita; os tres checkboxes
    de tipo (``tipoAcordao`` / ``tipoDecisaoMonocratica`` / ``tipoTodos``)
    so aparecem quando ativos (ausencia difere de string vazia para o
    backend). Todos os valores sao retornados como strings para que
    :func:`responses.matchers.urlencoded_params_matcher` possa ser usado
    com ``allow_blank=True`` nos contratos. ``None`` em qualquer filtro
    opcional e tratado como string vazia (sem filtro).

    Args:
        inp: Filtros validados da busca.
        viewstate: ``javax.faces.ViewState`` da página de consulta.
        submit_id: ID do botão "Pesquisar" (:func:`extract_submit_id`).

    Returns:
        O corpo form-urlencoded do ``POST`` de :data:`CONSULTA_URL`.
    """
    body: dict[str, str] = {
        "formPesquisaJurisprudencia": "formPesquisaJurisprudencia",
        "formPesquisaJurisprudencia:inputBuscaSimples": inp.pesquisa or "",
        "tipo_processo": "NPU",
        "formPesquisaJurisprudencia:j_id46": "",
        "formPesquisaJurisprudencia:j_id48": "",
        "formPesquisaJurisprudencia:numeroAntigoDigito": "",
        "formPesquisaJurisprudencia:numeroAntigoBarramento": "",
        "formPesquisaJurisprudencia:j_id59InputDate": inp.data_julgamento_inicio or "",
        "formPesquisaJurisprudencia:j_id59InputCurrentDate": _CURRENT_DATE_HINT,
        "formPesquisaJurisprudencia:periodoFimInputDate": inp.data_julgamento_fim or "",
        "formPesquisaJurisprudencia:periodoFimInputCurrentDate": _CURRENT_DATE_HINT,
        "formPesquisaJurisprudencia:selectRelator": inp.relator or "",
        "formPesquisaJurisprudencia:selectClasseCNJ": inp.classe or "",
        "formPesquisaJurisprudencia:selectAssuntoCNJ": inp.assunto or "",
        "formPesquisaJurisprudencia:selectMeioTramitacao": inp.meio_tramitacao or "",
        "javax.faces.ViewState": viewstate,
        submit_id: submit_id,
    }
    if inp.tipo_decisao in ("acordaos", "todos"):
        body["formPesquisaJurisprudencia:tipoAcordao"] = "on"
    if inp.tipo_decisao in ("monocraticas", "todos"):
        body["formPesquisaJurisprudencia:tipoDecisaoMonocratica"] = "on"
    if inp.tipo_decisao == "todos":
        body["formPesquisaJurisprudencia:tipoTodos"] = "on"
    return body


def step1_get_session(request_fn: RequestFn) -> tuple[str, str]:
    """GET the search page; return (HTML, ViewState)."""
    resp = request_fn("GET", CONSULTA_URL, perfil="cjsg")
    resp.encoding = resp.apparent_encoding
    html = exigir_pagina(resp.text, _FORMULARIO, url=CONSULTA_URL)
    return html, extract_viewstate(html)


def step2_post_search(
    request_fn: RequestFn, viewstate: str, inp: InputCJSGTJPE, search_html: str
) -> tuple[str, str]:
    """POST the search form; return (response HTML, ViewState).

    The response is either the results page directly (single type)
    or the escolha page (multiple types).

    Args:
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        viewstate: ``javax.faces.ViewState`` da página de consulta.
        inp: Filtros validados da busca (:func:`build_cjsg_form_body`).
        search_html: HTML da página de consulta, de onde sai o ID do botão
            "Pesquisar" (:func:`extract_submit_id`).
    """
    data = build_cjsg_form_body(inp, viewstate, extract_submit_id(search_html))
    resp = request_fn("POST", CONSULTA_URL, data=data, perfil="cjsg")
    resp.encoding = resp.apparent_encoding
    # A recusa vem antes da conferência genérica, que diria só "página inesperada".
    if mensagem := recusa_da_busca(resp.text):
        raise BuscaRecusadaError(mensagem, tribunal="TJPE", etapa="cjsg", url=CONSULTA_URL)
    html = exigir_pagina(resp.text, _BUSCA, url=CONSULTA_URL)
    return html, extract_viewstate(html)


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
    html = exigir_pagina(resp.text, _ESCOLHA, pagina=1, url=ESCOLHA_URL)
    return html, extract_viewstate(html)


def step4_paginate(
    request_fn: RequestFn,
    viewstate: str,
    ids_paginacao: tuple[str, str],
    pesquisa: str,
    page_number: int,
) -> str:
    """AJAX POST to fetch a specific page; return HTML.

    ``ids_paginacao`` é o ``(form_id, scroller_id)`` de :func:`extract_pagination_ids`.
    """
    form_id, scroller_id = ids_paginacao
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
    return exigir_pagina(resp.text, _PAGINA, pagina=page_number, url=RESULTADO_URL)


#: Os meios de tramitação que a busca sem ``meio_tramitacao`` pede, nesta ordem.
MEIOS_DE_TRAMITACAO: tuple[str, ...] = ("FISICO", "ELETRONICO")


def _avisar_busca_vazia(pesquisa: str | None, onde: str = "") -> None:
    """Avisa que o portal respondeu "Nenhum documento encontrado" e que o resultado sai vazio."""
    avisar(
        f"TJPE cjsg: o portal respondeu 'Nenhum documento encontrado' para a busca {pesquisa!r}{onde}, "
        "e o resultado sai vazio. Se a busca deveria trazer resultados, confira no portal "
        f"({CONSULTA_URL}): com a pesquisa fora do ar, ele responde assim mesmo a buscas com documentos, "
        "às vezes só às que têm data de julgamento ou só às monocráticas."
    )


def cjsg_download(
    inp: InputCJSGTJPE,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    ao_vazio: Callable[[str | None], None] = _avisar_busca_vazia,
) -> list[str]:
    """Download raw HTML pages from the TJPE jurisprudence search.

    Faz uma busca só, com ``inp.meio_tramitacao`` como veio; a busca sem
    meio, que pede os dois, é :func:`cjsg_download_dos_meios`.

    Args:
        inp: Filtros validados da busca (datas já no formato do formulário;
            ``relator`` igual ao valor do dropdown; ``classe`` e ``assunto``
            em código CNJ; ``tipo_decisao`` como em
            :meth:`~juscraper.courts.tjpe.client.TJPEScraper.cjsg`).
            ``inp.paginas_normalizadas`` diz as páginas 1-based; ``None``
            busca todas.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
            Em uso normal e ``TJPEScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``).
        sleep_time: Pausa, em segundos, antes de cada requisição depois da
            primeira; o client passa ``self.sleep_time``.
        ao_vazio: Chamada com ``inp.pesquisa`` quando o portal responde
            "Nenhum documento encontrado"; o padrão avisa.
            :func:`cjsg_download_dos_meios` anota o meio vazio e avisa só
            quando os dois voltam assim.

    Returns a list of HTML strings, one per page.

    Raises:
        BuscaRecusadaError: A busca devolve o formulário com a mensagem de
            validação do portal (:func:`~.parse.mensagens_de_validacao`).
        PaginaInesperadaError: Uma etapa do fluxo devolve outra página (o
            formulário, a resposta da busca, a escolha do tipo ou uma página
            da paginação); a página de resultados vem sem a contagem
            "Documentos encontrados: N" ou com mais documentos que ela; a
            página 1 de uma busca de várias não traz ``RESULTS_PER_PAGE``
            documentos; ou uma página dentro do total vem sem documentos ou
            repete outra. Herda de ``ValueError``, o erro levantado antes dela.
        ColetaParcialError: Uma página falha depois de outra pedida já baixada.
    """
    tipo_label = {
        "acordaos": "Acórdãos",
        "monocraticas": "Decisões Monocráticas",
    }.get(inp.tipo_decisao, "Acórdãos")

    # Step 1 - GET search page
    search_html, vs = step1_get_session(request_fn)
    time.sleep(sleep_time)

    # Step 2 - POST search form
    response_html, vs = step2_post_search(request_fn, vs, inp, search_html)
    time.sleep(sleep_time)

    if is_sem_resultados_page(response_html):
        ao_vazio(inp.pesquisa)
        return []

    # Step 2 may return results directly (single type) or escolha page (multiple types)
    if is_results_page(response_html):
        results_html = response_html
    else:
        # Step 3 - choose result type. Em "todos", vale a monocrática quando
        # a escolha dá os acórdãos como zerados.
        if inp.tipo_decisao == "todos" and tipo_zerado_na_escolha(response_html, tipo_label):
            tipo_label = "Decisões Monocráticas"
        results_html, vs = step3_choose_tipo(request_fn, vs, response_html, tipo_label)

    contagem = contagem_pelos_resultados(
        extract_total_docs(results_html),
        resultados_por_pagina=RESULTS_PER_PAGE,
        tribunal="TJPE cjsg",
        n_linhas=_documentos(results_html)[0],
    )
    if contagem.n_resultados == 0:
        logger.info("TJPE: no documents found for '%s'", inp.pesquisa)
        return []
    logger.info("TJPE: %d documents found (%d pages)", contagem.n_resultados, contagem.n_pags)

    # A busca abre na página 1, que traz o total; ela vai ao laço comum em
    # ``pagina_1``, e as demais saem de ``buscar``.
    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        functools.partial(step4_paginate, request_fn, vs, extract_pagination_ids(results_html), inp.pesquisa),
        contagem,
        tribunal="TJPE",
        ler_parcial=cjsg_parse,
        sleep_time=sleep_time,
        pagina_1=results_html,
        itens_da_pagina=_documentos,
        itens="documentos",
    )


def cjsg_download_dos_meios(inp: InputCJSGTJPE, *, request_fn: RequestFn, sleep_time: float = 1.0) -> list[str]:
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
        inp: Filtros validados da busca, como em :func:`cjsg_download`.
            ``inp.meio_tramitacao`` ``"FISICO"`` ou ``"ELETRONICO"`` faz uma
            busca só; ``None`` ou ``""`` faz as duas.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada requisição depois da
            primeira, inclusive entre as duas buscas.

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
    if inp.meio_tramitacao:  # "" seria a opção "Ambos", a que perde processos
        return cjsg_download(inp, request_fn=request_fn, sleep_time=sleep_time)
    baixadas: list[str] = []
    vazios: list[str | None] = []
    for posicao, meio in enumerate(MEIOS_DE_TRAMITACAO):
        if posicao:
            time.sleep(sleep_time)
        try:
            baixadas += cjsg_download(
                inp.model_copy(update={"meio_tramitacao": meio}),
                request_fn=request_fn,
                sleep_time=sleep_time,
                ao_vazio=vazios.append,
            )
        except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
            seguinte = MEIOS_DE_TRAMITACAO[posicao + 1] if posicao + 1 < len(MEIOS_DE_TRAMITACAO) else None
            _levantar_parcial_dos_meios(exc, baixadas, meio, seguinte, inp.tipo_decisao)
            raise
    if len(vazios) == len(MEIOS_DE_TRAMITACAO):
        _avisar_busca_vazia(inp.pesquisa, " nos dois meios de tramitação")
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
