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
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from datetime import date

import pandas as pd
from bs4 import BeautifulSoup, Tag

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import BuscaRecusadaError, ColetaParcialError, PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.utils.divisao_por_data import BuscaComTeto, baixar_dividindo_por_data
from juscraper.utils.pagination import (
    AvisoVazio,
    ContagemComTeto,
    PaginaEsperada,
    avisar_contagem_no_teto,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    exigir_pagina,
    extract_count_with_cascade,
    recusar_alem_do_teto,
)
from juscraper.utils.params import data_usuario_iso, ler_data_usuario, to_br_date

from .parse import (
    CELULA_DO_DOCUMENTO,
    arvore_da_pagina,
    cjsg_parse,
    documentos_da_pagina,
    is_results_page,
    recusa_da_busca,
)
from .schemas import InputCJSGTJPE, TipoDecisao

logger = logging.getLogger(__name__)

BASE_URL = "https://www.tjpe.jus.br/consultajurisprudenciaweb/xhtml/consulta"

CONSULTA_URL = f"{BASE_URL}/consulta.xhtml"
ESCOLHA_URL = f"{BASE_URL}/escolhaResultado.xhtml"
RESULTADO_URL = f"{BASE_URL}/resultado.xhtml"

RESULTS_PER_PAGE = 5

# Teto de documentos por busca. O portal entrega os 1000 primeiros de
# acórdãos e monocráticas somados, e só depois separa os tipos: na escolha
# com os dois tipos marcados, a busca cortada soma exatamente 1000 (953 + 47
# em "dano moral", 847 + 153 nesse termo em 2011), e a contagem de um tipo
# só fica abaixo disso, até em zero (as monocráticas de "dano moral" em 2025,
# com 107 só em janeiro). A página pedida além da última repete a última.
# Sondagem de 01/12/2026: os anos de "dano moral" somam 16.691 acórdãos,
# contra 988 na busca sem data.
MAX_RESULTS = 1000
# Início das janelas da divisão quando a busca não tem data inicial: o
# acórdão mais antigo do acervo é de 22/10/1979 (busca só por data, nos
# físicos; nenhum eletrônico antes de 2008), em 01/12/2026.
PISO_DATA_JULGAMENTO = date(1979, 1, 1)
_NO_TETO = ContagemComTeto("TJPE", MAX_RESULTS, "data_julgamento")
_PAGINAS_NO_TETO = _NO_TETO.ultima_pagina(RESULTS_PER_PAGE)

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
# Com 1000 documentos, o número vem com o ponto de milhar: "1.000 documentos encontrados".
_LINK_DE_DOCUMENTOS_RE = re.compile(r"(\d[\d.]*)\s+documentos?\s+encontrados?", re.IGNORECASE)
_PAGINATION_REGEXES: tuple[re.Pattern[str], ...] = (_ROTULO_RE, _LINK_DE_DOCUMENTOS_RE)
# O portal põe o aviso numa célula da tabela de escolha do tipo, no lugar do
# link do tipo (samples ``no_results*.html``). A outra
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


def extract_total_docs(html: str | Tag) -> int | None:
    """Lê o total de documentos do cabeçalho ou da página de escolha (refs #87).

    Sem os seletores, o HTML da página (``fallback_html``) só é lido com o
    rótulo "Documentos encontrados: N", que exige os dois-pontos: "3 documentos
    encontrados" numa ementa não vira total. O aviso de busca vazia só vale
    quando nenhuma contagem aparece, e só nas células da tabela de escolha.

    Args:
        html: A página, ou a página já lida, para não lê-la de novo.

    Returns:
        O total; ``None`` quando a página não traz a contagem nem o aviso de
            busca vazia (markup novo, resposta parcial). O download levanta
            nesse caso, por :func:`contagem_pelos_resultados`.
    """
    soup = html if isinstance(html, Tag) else BeautifulSoup(html, "html.parser")
    n = extract_count_with_cascade(soup, css_selectors=_PAGINATION_CSS_SELECTORS, regex_patterns=_PAGINATION_REGEXES)
    if n is None:
        n = extract_count_with_cascade(
            soup, regex_patterns=(_ROTULO_RE,), aviso_vazio=_AVISO_VAZIO, fallback_html=True
        )
    return n


def _tem_link_de_documentos(soup: Tag) -> bool:
    """Diz se a tabela da escolha traz algum link do tipo (:data:`_LINK_DE_DOCUMENTOS_RE`)."""
    links = soup.select(f"{_TABELA_DA_ESCOLHA} a")
    return any(_LINK_DE_DOCUMENTOS_RE.search(link.get_text()) for link in links)


def is_escolha_page(html: str) -> bool:
    """Diz se a resposta é a escolha do tipo com algum tipo com documentos.

    É a tabela ``div.escolha-resultado-table`` com ao menos um link ``N
    documentos encontrados`` ou ``1 documento encontrado``. A página sem a
    classe da tabela não é parseada.
    """
    return _CLASSE_DA_ESCOLHA in html and _tem_link_de_documentos(BeautifulSoup(html, "html.parser"))


def is_sem_resultados_page(html: str) -> bool:
    """Diz se o portal respondeu que nenhum tipo de decisão tem documento.

    É a página de escolha em que algum tipo pedido traz ``Nenhum documento
    encontrado`` e nenhum traz o link com o número de documentos. O aviso
    só conta na tabela de escolha: na página de resultados, uma ementa pode
    citar a frase. A página sem a classe da tabela não é parseada.
    """
    if _CLASSE_DA_ESCOLHA not in html:
        return False
    soup = BeautifulSoup(html, "html.parser")
    return _AVISO_VAZIO.presente(soup) and not _tem_link_de_documentos(soup)


def _e_resposta_da_busca(html: str) -> bool:
    """A lista, a escolha do tipo (:func:`is_escolha_page`) ou o aviso de busca vazia (:func:`is_sem_resultados_page`).

    O HTML fora da lista é lido uma vez só, e só com a classe da tabela de escolha.
    """
    if is_results_page(html):
        return True
    if _CLASSE_DA_ESCOLHA not in html:
        return False
    soup = BeautifulSoup(html, "html.parser")
    return _tem_link_de_documentos(soup) or _AVISO_VAZIO.presente(soup)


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
    _e_resposta_da_busca,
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
    """POST to choose Acordaos or Decisoes Monocraticas; return (results HTML, ViewState).

    A lista devolvida é conferida pelo tipo (:func:`_exigir_tipo`): em
    ``"todos"``, o segundo tipo é escolhido na mesma sessão, e a resposta que
    repetisse a lista do primeiro passaria pela conferência da página.

    Raises:
        PaginaInesperadaError: A resposta não é a lista, ou traz blocos do outro tipo.
    """
    button_id = extract_escolha_button_id(escolha_html, tipo)

    data = {
        "resultadoForm": "resultadoForm",
        "javax.faces.ViewState": viewstate,
        button_id: button_id,
    }
    resp = request_fn("POST", ESCOLHA_URL, data=data, perfil="cjsg")
    resp.encoding = resp.apparent_encoding
    html = _exigir_tipo(exigir_pagina(resp.text, _ESCOLHA, pagina=1, url=ESCOLHA_URL), tipo, _ESCOLHA, 1, ESCOLHA_URL)
    return html, extract_viewstate(html)


def _exigir_tipo(html: str, tipo: str, etapa: PaginaEsperada, pagina: int, url: str) -> str:
    """Devolve a página da lista de ``tipo``; levanta se ela traz blocos do outro tipo (:data:`_BLOCO_DO_TIPO`).

    Confere a ausência do rótulo do outro tipo, e não a presença do rótulo
    do ``tipo``: o bloco sem o texto da decisão não reprova a página.

    Raises:
        PaginaInesperadaError: A página traz o rótulo do texto do outro tipo.
    """
    outro = _MONOCRATICAS if tipo == _ACORDAOS else _ACORDAOS
    if _BLOCO_DO_TIPO[outro].search(html):
        raise PaginaInesperadaError(
            f"{etapa.tribunal} {etapa.etapa}: a lista de {tipo!r} veio com blocos de {outro!r}, como a lista do "
            "outro tipo.",
            tribunal=etapa.tribunal,
            etapa=etapa.etapa,
            pagina=pagina,
            url=url,
        )
    return html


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


def _paginar_lista(
    request_fn: RequestFn, viewstate: str, pagina_1: str, pesquisa: str | None, tipo: str
) -> Callable[[int], str]:
    """A página (1-based) da lista de ``tipo`` aberta em ``pagina_1``, conferida pelo tipo (:func:`_exigir_tipo`)."""
    ids = extract_pagination_ids(pagina_1)

    def paginar(pagina: int) -> str:
        html = step4_paginate(request_fn, viewstate, ids, pesquisa or "", pagina)
        return _exigir_tipo(html, tipo, _PAGINA, pagina, RESULTADO_URL)

    return paginar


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


def contagens_da_escolha(html: str) -> dict[str, int]:
    """Documentos de cada tipo na página de escolha, pelo rótulo da linha (``"Acórdãos"``).

    Lê o link ``N documentos encontrados`` (com o ponto de milhar de
    ``1.000`` e o singular ``1 documento encontrado``) ou o aviso ``Nenhum
    documento encontrado``, que conta zero.

    Raises:
        PaginaInesperadaError: Uma linha da tabela traz o rótulo do tipo sem a
            contagem nem o aviso, ou a tabela não traz linha de tipo.
    """
    soup = BeautifulSoup(html, "html.parser")
    contagens: dict[str, int] = {}
    for linha in soup.select(f"{_TABELA_DA_ESCOLHA} tr"):
        if not (rotulo := _rotulo_da_linha(linha)):
            continue
        if achado := _LINK_DE_DOCUMENTOS_RE.search(linha.get_text(" ", strip=True)):
            contagens[rotulo] = int(achado.group(1).replace(".", ""))
        elif _AVISO_VAZIO.presente(linha):
            contagens[rotulo] = 0
        else:
            contagens = {}
            break
    if not contagens:
        raise PaginaInesperadaError(
            "TJPE passo 2: busca: a escolha do tipo não traz a contagem de documentos de cada tipo.",
            tribunal="TJPE",
            etapa="passo 2: busca",
            url=CONSULTA_URL,
        )
    return contagens


_ACORDAOS = "Acórdãos"
_MONOCRATICAS = "Decisões Monocráticas"
_ROTULO_DO_TIPO: dict[str, str] = {"acordaos": _ACORDAOS, "monocraticas": _MONOCRATICAS}
_TIPO_DO_ROTULO = {rotulo: tipo for tipo, rotulo in _ROTULO_DO_TIPO.items()}
# O rótulo do texto da decisão em cada bloco da lista: "Acórdão" nos acórdãos,
# "Decisão" nas monocráticas (com entidades HTML na página 1, sem elas no XML
# da paginação).
_BLOCO_DO_TIPO = {
    _ACORDAOS: re.compile(r"Ac(?:&oacute;|ó)rd(?:&atilde;|ã)o\s*</label>"),
    _MONOCRATICAS: re.compile(r"Decis(?:&atilde;|ã)o\s*</label>"),
}


@dataclass(frozen=True)
class _Escolha:
    """A busca aberta numa sessão JSF, com os dois tipos marcados: a página de escolha e o ViewState dela.

    ``contagens`` é a contagem de cada tipo (:func:`contagens_da_escolha`);
    zero em cada um quando o portal respondeu "Nenhum documento encontrado".
    """

    html: str
    viewstate: str
    contagens: dict[str, int]

    @property
    def soma(self) -> int:
        """Acórdãos e monocráticas somados, o número que o teto corta."""
        return sum(self.contagens.values())

    @property
    def no_teto(self) -> bool:
        """Se a busca chegou ao teto: a lista de cada tipo pode estar cortada."""
        return self.soma >= MAX_RESULTS


def _abrir_busca(request_fn: RequestFn, inp: InputCJSGTJPE, sleep_time: float) -> _Escolha:
    """Faz os passos 1 e 2 com os dois tipos marcados e lê a escolha.

    Sempre os dois tipos, qualquer que seja ``inp.tipo_decisao``: só a soma
    deles na escolha diz se a busca chegou ao teto (:data:`MAX_RESULTS`).
    A busca de um tipo só também perde documentos dele: em janeiro de 2010,
    "dano moral" nos físicos dava 38 acórdãos, e pela escolha 39, os mesmos
    e mais um (01/12/2026).
    """
    search_html, vs = step1_get_session(request_fn)
    time.sleep(sleep_time)
    html, vs = step2_post_search(request_fn, vs, inp.model_copy(update={"tipo_decisao": "todos"}), search_html)
    if is_results_page(html):  # com os dois tipos, o portal responde com a escolha
        raise PaginaInesperadaError(
            "TJPE passo 2: busca: com os dois tipos marcados, o portal devolveu a lista de resultados, "
            "e não a escolha do tipo, que traz a contagem de cada um.",
            tribunal="TJPE",
            etapa="passo 2: busca",
            url=CONSULTA_URL,
        )
    return _Escolha(html, vs, contagens_da_escolha(html))


def _rotulos_pedidos(tipo_decisao: TipoDecisao) -> tuple[str, ...]:
    """Os tipos a baixar, na ordem em que saem: em ``"todos"``, os acórdãos e depois as monocráticas."""
    return (_ACORDAOS, _MONOCRATICAS) if tipo_decisao == "todos" else (_ROTULO_DO_TIPO[tipo_decisao],)


def cjsg_download(
    inp: InputCJSGTJPE,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    ao_vazio: Callable[[str | None], None] = _avisar_busca_vazia,
) -> list[str]:
    """Download raw HTML pages from the TJPE jurisprudence search.

    Faz uma busca só, com ``inp.meio_tramitacao`` como veio; a busca sem
    meio, que pede os dois, é :func:`cjsg_download_dos_meios`. A busca vai
    sempre com os dois tipos de decisão marcados, e o tipo pedido é escolhido
    na página de escolha, que traz a contagem dos dois (:func:`_abrir_busca`).
    Em ``"todos"``, a lista de cada tipo com documentos é baixada na mesma
    sessão, os acórdãos e depois as monocráticas, e ``paginas`` vale para
    cada uma.

    O portal entrega no máximo :data:`MAX_RESULTS` documentos por busca,
    somados os dois tipos. Com ``paginas=None`` e ``inp.auto_chunk``, a busca
    que chega ao teto é dividida por data de julgamento e baixada inteira
    (:func:`juscraper.utils.divisao_por_data.baixar_dividindo_por_data`); a
    que não chega vai ao laço de páginas comum.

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
            "Nenhum documento encontrado" ao tipo pedido, numa busca abaixo
            do teto; o padrão avisa. :func:`cjsg_download_dos_meios` anota o
            meio vazio e avisa só quando os dois voltam assim.

    Returns a list of HTML strings, one per page.

    Raises:
        ValueError: Uma página pedida passa de 200, a última do teto, antes
            de qualquer requisição.
        BuscaRecusadaError: A busca devolve o formulário com a mensagem de
            validação do portal (:func:`~.parse.mensagens_de_validacao`).
        PaginaInesperadaError: Uma etapa do fluxo devolve outra página (o
            formulário, a resposta da busca, a escolha do tipo ou uma página
            da paginação); a escolha vem sem a contagem de um tipo; a página
            de resultados vem sem a contagem "Documentos encontrados: N" ou
            com mais documentos que ela; a página 1 de uma busca de várias
            não traz ``RESULTS_PER_PAGE`` documentos; uma página dentro do
            total vem sem documentos ou repete outra; ou a escolha de um tipo
            devolve a lista do outro. Herda de ``ValueError``, o erro
            levantado antes dela.
        ColetaParcialError: Uma página falha depois de outra pedida já
            baixada, também quando a lista das monocráticas falha depois da
            dos acórdãos em ``"todos"``, ou uma requisição falha depois da
            divisão por data.
        Exception: A falha da primeira lista, sem página a guardar, sobe
            como veio (``requests.HTTPError``, ``PaginaInesperadaError`` etc.).
    """
    paginas = inp.paginas_normalizadas
    recusar_alem_do_teto(paginas, _PAGINAS_NO_TETO, tribunal="TJPE")
    escolha = _abrir_busca(request_fn, inp, sleep_time)
    rotulos = _rotulos_pedidos(inp.tipo_decisao)
    com_documentos = [rotulo for rotulo in rotulos if escolha.contagens.get(rotulo)]
    if not com_documentos and not escolha.no_teto:
        ao_vazio(inp.pesquisa)
        return []
    if paginas is None and inp.auto_chunk and escolha.no_teto:
        divididas = _baixar_dividindo(inp, escolha, rotulos, request_fn=request_fn, sleep_time=sleep_time)
        if not divididas:
            ao_vazio(inp.pesquisa)
        return divididas
    zerados = [rotulo for rotulo in rotulos if rotulo not in com_documentos]
    if escolha.no_teto and zerados:  # zerado no teto não diz que o tipo não tem documento
        avisar(
            f"TJPE: a busca chegou ao teto de {MAX_RESULTS} documentos, somados acórdãos e monocráticas, e "
            f"nenhum dos que o portal entrega é de {' nem de '.join(zerados)}, que fica fora do resultado. Com "
            "paginas=None e auto_chunk=True, a busca é dividida por data_julgamento e baixada inteira."
        )
    if not com_documentos:
        return []

    return _baixar_listas(request_fn, escolha, com_documentos, inp, sleep_time=sleep_time)


def _baixar_listas(
    request_fn: RequestFn, escolha: _Escolha, rotulos: list[str], inp: InputCJSGTJPE, *, sleep_time: float
) -> list[str]:
    """Baixa a lista de cada tipo de ``rotulos``, na ordem, na sessão da ``escolha`` (:func:`_baixar_lista`).

    Raises:
        ColetaParcialError: Com dois tipos, quando a lista do segundo falha
            depois da do primeiro, ou a do primeiro falha no meio da paginação.
        Exception: A falha da lista de um tipo só, ou do primeiro sem página
            a guardar, como veio.
    """
    baixadas: list[str] = []
    for posicao, rotulo in enumerate(rotulos):
        try:
            baixadas += _baixar_lista(request_fn, escolha, rotulo, inp, sleep_time=sleep_time)
        except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
            if len(rotulos) > 1:
                seguinte = rotulos[posicao + 1] if posicao + 1 < len(rotulos) else None
                _levantar_parcial(
                    exc,
                    baixadas,
                    inp.tipo_decisao,
                    refazer=f"tipo_decisao={_TIPO_DO_ROTULO[rotulo]!r}",
                    nao_feita=f"tipo_decisao={_TIPO_DO_ROTULO[seguinte]!r}" if seguinte else None,
                )
            raise
    return baixadas


def _baixar_lista(
    request_fn: RequestFn, escolha: _Escolha, rotulo: str, inp: InputCJSGTJPE, *, sleep_time: float
) -> list[str]:
    """Escolhe o tipo ``rotulo`` na sessão da ``escolha`` e baixa as páginas pedidas da lista dele (passos 3 e 4).

    O aviso da busca no teto sai uma vez por busca, na lista do primeiro tipo com documentos.
    """
    paginas = inp.paginas_normalizadas
    time.sleep(sleep_time)
    results_html, vs = step3_choose_tipo(request_fn, escolha.viewstate, escolha.html, rotulo)
    contagem = contagem_pelos_resultados(
        extract_total_docs(results_html),
        resultados_por_pagina=RESULTS_PER_PAGE,
        tribunal="TJPE cjsg",
        n_linhas=_documentos(results_html)[0],
    )
    logger.info("TJPE: %d documents of %s found (%d pages)", contagem.n_resultados, rotulo, contagem.n_pags)
    primeiro = next(tipo for tipo in _rotulos_pedidos(inp.tipo_decisao) if escolha.contagens.get(tipo))
    if escolha.no_teto and rotulo == primeiro:
        avisar_contagem_no_teto(_NO_TETO, paginas, escolha.soma, contagem.n_pags)

    # A busca abre na página 1, que traz o total; ela vai ao laço comum em
    # ``pagina_1``, e as demais saem de ``buscar``.
    return baixar_paginas_pedidas(
        paginas,
        _paginar_lista(request_fn, vs, results_html, inp.pesquisa, rotulo),
        contagem,
        tribunal="TJPE",
        ler_parcial=functools.partial(cjsg_parse, tipo_decisao=inp.tipo_decisao),
        sleep_time=sleep_time,
        pagina_1=results_html,
        itens_da_pagina=_documentos,
        itens="documentos",
    )


@dataclass(eq=False)
class _PaginaDaDivisao:
    """Uma página da busca dividida por data: a escolha de uma janela ou uma página da lista do tipo pedido.

    Na escolha, ``contagem`` é a soma dos dois tipos, que decide a divisão,
    ``documentos`` é ``None`` e ``listas`` pede as páginas (1-based) da lista
    de cada tipo pedido nessa sessão. Na lista, ``documentos`` são as decisões
    lidas (:func:`~.parse.documentos_da_pagina`), de que a divisão retira, no
    lugar, a que já veio numa janela anterior; :meth:`texto` remonta o HTML
    sem ela. ``html`` vazio é a lista de um tipo pedido sem documento na janela.
    """

    html: str
    contagem: int | None
    documentos: list[dict] | None = None
    listas: list[Callable[[int], "_PaginaDaDivisao"]] = field(default_factory=list)
    # O índice de cada decisão lida na tabela da lista, pela identidade do dicionário.
    _indices: dict[int, str] = field(default_factory=dict)

    @classmethod
    def da_lista(cls, html: str, *, primeira: bool = False) -> "_PaginaDaDivisao":
        """Página da lista, lida uma vez: as decisões e, na ``primeira``, o total do tipo pedido.

        A página já passou por :func:`exigir_pagina` (no passo 3 ou em :func:`step4_paginate`): é a lista.
        """
        soup = arvore_da_pagina(html)
        pares = documentos_da_pagina(html, soup)
        documentos = [documento for _, documento in pares]
        indices = {id(documento): indice for indice, documento in pares}
        return cls(html, extract_total_docs(soup) if primeira else None, documentos, _indices=indices)

    def texto(self) -> str:
        """O HTML da página sem as decisões que a divisão retirou, que :func:`cjsg_parse` lê."""
        if self.documentos is None or len(self.documentos) == len(self._indices):
            return self.html
        ficaram = {self._indices[id(documento)] for documento in self.documentos}
        retiradas = set(self._indices.values()) - ficaram
        soup = arvore_da_pagina(self.html)
        for celula in soup.find_all("td", id=CELULA_DO_DOCUMENTO):
            achado = CELULA_DO_DOCUMENTO.search(str(celula["id"]))
            if achado and achado.group(1) in retiradas and celula.parent is not None:
                celula.parent.decompose()
        return str(soup)


def _contagem_na_divisao(pagina: _PaginaDaDivisao) -> int | None:
    """Na escolha, a soma dos dois tipos, que decide a divisão; na lista, o total do tipo pedido."""
    return pagina.contagem


def _documentos_na_divisao(pagina: _PaginaDaDivisao) -> list[dict] | None:
    """Os documentos da página da lista, que a divisão confere e de que retira os repetidos; ``None`` na escolha."""
    return pagina.documentos


def _chave_do_documento(documento: dict) -> Hashable:
    """O documento inteiro: o mesmo documento que reaparece noutra janela vem igual."""
    return tuple(sorted(documento.items()))


def _data_do_documento(documento: dict) -> date | None:
    """A data de julgamento; ``None`` nas monocráticas, que o portal publica sem ela."""
    return ler_data_usuario(documento.get("data_julgamento"))


def _baixar_dividindo(
    inp: InputCJSGTJPE, escolha: _Escolha, rotulos: tuple[str, ...], *, request_fn: RequestFn, sleep_time: float
) -> list[str]:
    """Baixa a busca inteira, dividida por data de julgamento quando chega ao teto.

    Cada janela abre a sua sessão (:func:`_abrir_busca`): a escolha dá a
    soma dos dois tipos, que decide a divisão, e a lista de cada tipo de
    ``rotulos`` sai pelo gancho ``listas_da_janela``, na mesma sessão,
    contada e conferida como uma janela. ``escolha`` é a da busca original,
    já aberta, e não é pedida de novo.

    Raises:
        ColetaParcialError: Uma requisição falha depois da divisão, com o
            que foi baixado em ``resultado``.
    """
    inicio = data_usuario_iso(inp.data_julgamento_inicio)
    fim = data_usuario_iso(inp.data_julgamento_fim)
    guardadas = {(inicio, fim): escolha}

    def lista(sessao: _Escolha, rotulo: str) -> Callable[[int], _PaginaDaDivisao]:
        paginar: Callable[[int], str] | None = None

        def pedir(pagina: int) -> _PaginaDaDivisao:
            nonlocal paginar
            try:
                if paginar is not None:  # a página 1 já veio e abriu a paginação
                    return _PaginaDaDivisao.da_lista(paginar(pagina))
                if not sessao.contagens.get(rotulo):
                    return _PaginaDaDivisao("", 0, [])
                html, vs = step3_choose_tipo(request_fn, sessao.viewstate, sessao.html, rotulo)
            except Exception as exc:
                exc.add_note(f"TJPE: falhou a página {pagina} da lista de {rotulo}.")
                raise
            paginar = _paginar_lista(request_fn, vs, html, inp.pesquisa, rotulo)
            return _PaginaDaDivisao.da_lista(html, primeira=True)

        return pedir

    def buscar(janela_inicio: str | None, janela_fim: str | None, pagina: int) -> _PaginaDaDivisao:
        if pagina > 1:  # a janela é a escolha, e as páginas saem da lista (``listas_da_janela``)
            raise PaginaInesperadaError(
                "TJPE: a divisão pediu a página de uma escolha, e não da lista.", tribunal="TJPE", etapa="divisão"
            )
        sessao = guardadas.pop((janela_inicio, janela_fim), None)
        if sessao is None:
            datas = {"data_julgamento_inicio": to_br_date(janela_inicio), "data_julgamento_fim": to_br_date(janela_fim)}
            sessao = _abrir_busca(request_fn, inp.model_copy(update=datas), sleep_time)
        return _PaginaDaDivisao(sessao.html, sessao.soma, listas=[lista(sessao, rotulo) for rotulo in rotulos])

    busca: BuscaComTeto[_PaginaDaDivisao] = BuscaComTeto(
        tribunal="TJPE",
        rotulo="data_julgamento",
        teto=MAX_RESULTS,
        por_pagina=RESULTS_PER_PAGE,
        piso=PISO_DATA_JULGAMENTO,
        buscar=buscar,
        contar_resultados=_contagem_na_divisao,
        itens=_documentos_na_divisao,
        chave=_chave_do_documento,
        parse=lambda paginas: cjsg_parse([p.texto() for p in paginas if p.html], tipo_decisao=inp.tipo_decisao),
        sleep_time=sleep_time,
        contagem_para_no_teto=True,
        data_do_item=_data_do_documento,
        # A contagem de cada janela é a da escolha, com os dois tipos, mesmo quando só um é baixado.
        nome_dos_itens="documentos, somados acórdãos e monocráticas",
        listas_da_janela=lambda pagina: pagina.listas,
    )
    return [p.texto() for p in baixar_dividindo_por_data(busca, inicio, fim) if p.html]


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
            _levantar_parcial(
                exc,
                baixadas,
                inp.tipo_decisao,
                refazer=f"meio_tramitacao={meio!r}",
                nao_feita=f"meio_tramitacao={seguinte!r}" if seguinte else None,
            )
            raise
    if len(vazios) == len(MEIOS_DE_TRAMITACAO):
        _avisar_busca_vazia(inp.pesquisa, " nos dois meios de tramitação")
    return baixadas


def _levantar_parcial(
    exc: Exception,
    baixadas: list[str],
    tipo_decisao: TipoDecisao,
    *,
    refazer: str,
    nao_feita: str | None,
) -> None:
    """Levanta o ``ColetaParcialError`` da busca que falhou depois de outra, se há páginas a guardar.

    Serve à busca do segundo meio de tramitação e à lista das monocráticas
    depois da dos acórdãos, em ``"todos"``. ``baixadas`` são as páginas das
    buscas anteriores. Quando ``exc`` já é um ``ColetaParcialError`` (falha
    no meio da paginação), o ``resultado`` dele entra depois delas. Sem nada
    a guardar, ou quando ``baixadas`` não pode ser lida, volta sem levantar,
    e quem chamou relança ``exc``, como no laço comum.

    Args:
        exc: A falha da busca.
        baixadas: As páginas das buscas anteriores.
        tipo_decisao: O pedido, para ler ``baixadas``.
        refazer: O filtro que repete a busca que falhou (``"meio_tramitacao='FISICO'"``).
        nao_feita: O filtro da busca seguinte, que não foi feita; ``None`` sem ela.

    Raises:
        ColetaParcialError: Com as páginas lidas das buscas já feitas.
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
                f"Essa é a busca com {refazer}. As {len(baixadas)} página(s) da busca anterior não puderam ser lidas "
                f"({erro_de_leitura!r}); o resultado parcial delas se perdeu."
            )
            return
    if parcial is not None:
        partes.append(parcial.resultado)
        mensagem = f"{parcial} Essa é a busca com {refazer}, que vale no que for pedido de novo."
        falhas, causa = parcial.falhas, parcial.__cause__
    else:
        mensagem = (
            f"TJPE cjsg: a busca com {refazer} falhou ({exc!r}), e a coleta parou; pode ser refeita com {refazer}."
        )
        falhas, causa = [(None, None, exc)], exc
    if baixadas:
        mensagem += f" As {len(baixadas)} página(s) da busca anterior estão, já lidas, no atributo .resultado do erro."
    if nao_feita:
        mensagem += f" A busca com {nao_feita} não foi feita."
    raise ColetaParcialError(mensagem, resultado=pd.concat(partes, ignore_index=True), falhas=falhas) from causa
