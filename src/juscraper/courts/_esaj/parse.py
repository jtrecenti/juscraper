"""HTML parsers for eSAJ cjsg results.

Absorbs the 6 near-identical ``cjsg_parse.py`` modules from the courts.
``cjsg_n_results`` le o total do ``input#totalResultadoAbaRetornoFiltro-*``
quando ele existe; sem ele, o resumo "Resultados X a Y de N" ou o aviso de
busca vazia no contêiner dele (:func:`contar_pelo_texto`, comum ao cjpg). Sem
nenhum dos três, a contagem levanta em vez de ser estimada. The parser treats latin-1 as
the expected server encoding (falls back to utf-8 for test samples that were
re-saved).
"""
from __future__ import annotations

import functools
import logging
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import NoReturn, TypeVar

from lxml import etree
from tqdm import tqdm

from juscraper.common.sob_demanda import pd

from ...common.caminhos import ler_arquivo_ou_pasta
from ...common.texto import normalizar_texto, para_ascii
from ...core.exceptions import BuscaRecusadaError, ColetaParcialError, PaginaInesperadaError
from ...core.failures import descrever_erro, falha_vira_linha
from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ...core.tabelas import coerce_br_date_columns, esvaziar_data_ausente, juntar_tabelas
from ...schemas.cjsg import Instancia
from ...utils.pagination import (
    AvisoVazio,
    ConferenciaDePaginas,
    Contagem,
    extract_count_with_cascade,
    resolve_total_pages,
)
from .classes import com_classe_e_assunto
from .processo import mensagem_do_esaj
from .schemas import TipoDecisao

logger = logging.getLogger("juscraper._esaj.parse")

_TYPO_FIXES = {
    # latin-1 → utf-8 mangling occasionally seen on the TJSP cjsg page.
    "data_publicassapso": "data_publicacao",
    "argapso_julgador": "orgao_julgador",
}

# "Relator(a):" vira ``relator``, e não ``relatora`` (#713).
_GENDER_MARKER_RE = re.compile(r"\s*\(a\)")

_ERROR_CLASS_RE = re.compile(r"error|erro|mensagem.*erro", re.I)
_FORM_ID_RE = re.compile(r"form|consulta", re.I)
# Célula acima e abaixo das linhas: "Resultados 1 a 10 de 3565472".
_RESUMO_RE = re.compile(r"Resultados?\s+\d+\s+a\s+\d+\s+de\s+(\d+)", re.IGNORECASE)
# Linhas de resultado do cjsg.
SELETOR_LINHAS_CJSG = "tr.fundocinza1"
# Busca vazia: o cjsg põe o aviso num ``div.ementaClass`` fora das linhas. As
# ementas citam a frase do aviso, e por isso ela só vale dentro do contêiner.
AVISO_VAZIO_CJSG = AvisoVazio(("div.ementaClass",), ("nenhum resultado",))
# Resultados por página do cjsg na maioria dos tribunais; TJAM e TJMS servem
# outro tamanho (``EsajSearchScraper.CJSG_RESULTADOS_POR_PAGINA``).
CJSG_RESULTADOS_POR_PAGINA = 20


def _raise_page_error(doc: HtmlElement) -> None:
    error_divs: list[HtmlElement] = []
    for elem in doc.iter("div", "span", "p"):
        classes = elem.get("class")
        if classes and _ERROR_CLASS_RE.search(classes):
            error_divs.append(elem)
            if len(error_divs) >= 3:
                break
    if not error_divs:
        return

    error_text = " ".join(element_text(elem).lower() for elem in error_divs)
    if "captcha" in error_text or "verificação" in error_text:
        raise ValueError(
            "Captcha não foi resolvido. A página pode requerer verificação manual."
        )

    error_msg = " ".join(element_text(elem) for elem in error_divs).strip()
    if error_msg:
        raise ValueError(f"Erro detectado na página: {error_msg[:200]}")


# Mensagens de ``#mensagemRetorno`` com que o eSAJ recusa a busca em si (30/11/2026).
_RECUSAS_DA_BUSCA = ("Preencha ao menos um campo de pesquisa",)


def _levantar_sem_contagem(doc: HtmlElement, tribunal: str) -> NoReturn:
    # O eSAJ põe em ``#mensagemRetorno`` tanto a recusa da busca ("Preencha ao
    # menos um campo de pesquisa." no cjpg sem campo) quanto erros passageiros
    # ("Tente novamente mais tarde", consultas simultâneas). Só a recusa vira
    # ``BuscaRecusadaError``; o texto das demais vai na mensagem do erro.
    mensagem = mensagem_do_esaj(doc)
    if mensagem and any(recusa in mensagem for recusa in _RECUSAS_DA_BUSCA):
        raise BuscaRecusadaError(mensagem, tribunal=tribunal, etapa="contagem")
    if mensagem:
        motivo = f'traz no lugar dos resultados a mensagem do eSAJ "{mensagem}"'
    elif any(_FORM_ID_RE.search(form.get("id") or "") for form in doc.iter("form")):
        motivo = "ainda é a página de consulta; o formulário pode não ter sido submetido corretamente"
    else:
        motivo = "não traz a contagem de resultados nem o aviso de busca vazia"
    raise PaginaInesperadaError(
        f"{tribunal}: a página de resultados {motivo}; o total não pode ser determinado sem estimar.",
        tribunal=tribunal,
        etapa="contagem",
    )


def _total_do_resumo(doc: HtmlElement) -> int | None:
    # A célula tem de ser só o resumo: a de layout, que envolve a página
    # inteira, também contém "Resultados ..." e termina nos links de
    # paginação, de onde um ``\d+$`` tiraria o "1" de uma página só.
    for celula in doc.iter("td"):
        resumo = _RESUMO_RE.fullmatch(element_text(celula).strip())
        if resumo is not None:
            return int(resumo.group(1))
    return None


def contar_pelo_texto(doc: HtmlElement, *, seletor_linhas: str, aviso: AvisoVazio, tribunal: str) -> int:
    """Total de resultados lido do texto da página, comum ao ``cjsg`` e ao ``cjpg``.

    As ementas e sentenças ficam nas linhas de ``seletor_linhas`` e citam
    "resultados" ou "nenhum resultado"; os marcadores de contagem ficam fora
    delas, e por isso as linhas saem antes da procura. Lê o resumo
    "Resultados X a Y de N", numa célula só com ele; sem o resumo, ``0`` se a
    página traz o ``aviso`` de busca vazia no contêiner dele.

    Raises:
        PaginaInesperadaError: A página não traz o resumo nem o aviso (página
            de consulta, de erro ou markup novo): estimar o total pelas
            linhas ou pelos números soltos da página faria o download parar
            antes do fim sem aviso.
    """
    for linha in css_select(doc, seletor_linhas):
        linha.drop_tree()
    total = _total_do_resumo(doc)
    if total is not None:
        return total
    if extract_count_with_cascade(doc, aviso_vazio=aviso) == 0:
        return 0
    _levantar_sem_contagem(doc, tribunal)


# O input oculto com o total da busca; o fim do ``id`` é a aba, como no ``tipoDeDecisao`` da URL.
_INPUT_DO_TOTAL = 'input[id^="totalResultadoAbaRetornoFiltro-"]'
_TIPO_POR_ABA: dict[str, TipoDecisao] = {"A": "acordao", "D": "monocratica"}


def _total_declarado(doc: HtmlElement) -> int | None:
    # A página de ``trocaDePagina.do`` traz um único input, o da aba pedida
    # em ``tipoDeDecisao``: ``-A`` (acórdãos) ou ``-D`` (monocráticas).
    inputs = css_select(doc, _INPUT_DO_TOTAL)
    if len(inputs) != 1:
        return None
    valor = (inputs[0].get("value") or "").strip()
    return int(valor) if re.fullmatch(r"[0-9]+", valor) else None


def cjsg_n_results(html_source: str | bytes | HtmlElement, *, tribunal: str = "eSAJ") -> int:
    """Extract the total number of results from a cjsg first-page HTML.

    Canonical implementation — used by all six eSAJ courts. Sibling of
    :func:`cjsg_contagem`, which divides it by the page size.

    Used by the ``count_only=True`` short-circuit in
    :meth:`EsajSearchScraper.cjsg` (issue #92) and, through
    :func:`cjsg_contagem`, by
    :func:`juscraper.courts._esaj.download.download_cjsg_pages` to size the
    pagination loop.

    Le primeiro o ``input#totalResultadoAbaRetornoFiltro-*`` oculto que o eSAJ
    poe na pagina de resultados; o valor nao depende do texto da pagina, entao
    uma ementa que cite "resultados" nao muda a contagem. Sem esse input, ou
    com valor vazio ou nao numerico, le o resumo "Resultados X a Y de N" ou o
    aviso de busca vazia (:func:`contar_pelo_texto`).

    Raises:
        ValueError: If the HTML contains a captcha/error marker.
        PaginaInesperadaError: Quando a página não traz o input, o resumo nem
            o aviso de busca vazia (formulário de consulta, página de erro,
            markup novo). Herda de ``ValueError``.

    Returns:
        Number of results (0 when the search returned no hits, >=1 otherwise).
    """
    doc = parse_html(html_source)  # o ``HtmlElement`` recebido perde as linhas em :func:`contar_pelo_texto`
    _raise_page_error(doc)
    total = _total_declarado(doc)
    if total is not None:
        return total
    return contar_pelo_texto(doc, seletor_linhas=SELETOR_LINHAS_CJSG, aviso=AVISO_VAZIO_CJSG, tribunal=tribunal)


def cjsg_contagem(
    html_source: str | bytes | HtmlElement,
    *,
    resultados_por_pagina: int = CJSG_RESULTADOS_POR_PAGINA,
    tribunal: str = "eSAJ",
) -> Contagem[int]:
    """Os totais da busca do cjsg, lidos da primeira página: o que o download usa para o laço de páginas.

    O de páginas divide :func:`cjsg_n_results` por ``resultados_por_pagina``
    (20 na maioria dos tribunais; 10 no TJAM e 100 no TJMS). Numa busca de
    mais de uma página, a página lida tem de vir cheia: com outro número de
    linhas, o tamanho de página do portal não é o esperado, e a conta pediria
    páginas a mais (vazias) ou a menos (resultados perdidos). As chaves da
    página saem antes (:func:`cjsg_chaves`): a contagem pelo resumo pode tirar
    as linhas da árvore recebida.

    Raises:
        ValueError: Same conditions as :func:`cjsg_n_results`.
        PaginaInesperadaError: Numa busca de várias páginas, quando a página
            lida não traz ``resultados_por_pagina`` linhas, ou quando traz
            mais linhas que a contagem.

    Returns:
        Os totais da busca, com ``n_pags`` igual a 0 quando ela não trouxe resultados.
    """
    doc = parse_html(html_source)
    n_linhas = cjsg_n_itens(doc)  # antes da contagem, que pode tirar as linhas da árvore
    n_results = cjsg_n_results(doc, tribunal=tribunal)
    n_pags = paginas_da_busca(n_results, n_linhas, resultados_por_pagina=resultados_por_pagina, tribunal=tribunal)
    return Contagem(n_pags=n_pags, n_resultados=n_results, resultados_por_pagina=resultados_por_pagina)


def paginas_da_busca(n_results: int, n_linhas: int | None, *, resultados_por_pagina: int, tribunal: str) -> int:
    """Total de páginas da busca, conferido com as linhas da primeira página (cjsg e cjpg); ``0`` sem resultados.

    ``n_linhas`` é ``None`` quando a página não é de resultados.

    Raises:
        PaginaInesperadaError: Quando a primeira página não é de resultados
            ou vem sem linhas (:class:`~juscraper.utils.pagination.ConferenciaDePaginas`),
            traz mais linhas que a contagem ou, numa busca de várias páginas,
            não vem cheia (:func:`~juscraper.utils.pagination.exigir_pagina_cheia`).
    """
    if n_results == 0:
        return 0
    n_pags = resolve_total_pages(
        n_results, resultados_por_pagina=resultados_por_pagina, tribunal=tribunal, n_linhas=n_linhas
    )
    conferencia = ConferenciaDePaginas(
        tribunal, n_pags=n_pags, n_resultados=n_results, resultados_por_pagina=resultados_por_pagina
    )
    conferencia.conferir(1, n_linhas)
    return n_pags


def cjsg_n_itens(pagina: str | bytes | HtmlElement) -> int | None:
    """Linhas de resultado de uma página do cjsg; ``None`` se ela não é página de resultados.

    A página de resultados, com ou sem linhas, traz o input oculto
    ``totalResultadoAbaRetornoFiltro-*`` (ver :func:`_total_declarado`);
    o formulário, a página de erro e a sessão expirada, não.
    """
    doc = parse_html(pagina)
    if not css_select(doc, _INPUT_DO_TOTAL):
        return None
    return len(css_select(doc, SELETOR_LINHAS_CJSG))


def chave_da_decisao(cd_acordao: str, cd_foro: str | None) -> str:
    """O ``cd_acordao`` da decisão do tribunal; na da turma recursal, com o foro, que no TJSP numera à parte."""
    return cd_acordao if _instancia(cd_foro) != "turma_recursal" else f"{cd_acordao}_{cd_foro}"


def cjsg_chaves(pagina: str | bytes | HtmlElement) -> list[str]:
    """A chave da decisão de cada linha de uma página do cjsg, para conferir a repetição de páginas.

    A linha traz o link da ementa duas vezes; vale o primeiro.
    """
    linhas = css_select(parse_html(pagina), SELETOR_LINHAS_CJSG)
    links = (css_first(linha, "a.downloadEmenta[cdacordao]") for linha in linhas)
    return [chave_da_decisao(str(link.get("cdacordao")), link.get("cdforo")) for link in links if link is not None]


@functools.cache
def _normalize_key(label: str) -> str:
    key = label.replace(":", "").strip().lower()
    key = _GENDER_MARKER_RE.sub("", key)
    key = para_ascii(key)
    key = key.replace(" ", "_").replace("(", "").replace(")", "").replace("/", "_")
    key = key.replace("_de_", "_").replace("_do_", "_")
    key = re.sub(r"_+", "_", key).strip("_")
    return _TYPO_FIXES.get(key, key)


def _instancia(cd_foro: str | None) -> Instancia | None:
    """De quem é a decisão, pelo ``cdforo`` do link dela: ``0`` é o tribunal, e outro código, o foro da turma recursal.

    Em 26/12/2026, com uma origem por vez no TJSP, TJAC, TJAL e TJMS, as 160 linhas da ``T`` tinham ``0``, e as 130 da
    ``R``, ``9000`` ou ``9061``; no TJSP, também as de 2010 (``T``) e as de 2012 (``R``: ``9001`` e ``9006``).
    """
    if not cd_foro:
        return None
    return "segundo_grau" if cd_foro == "0" else "turma_recursal"


def com_instancia(tabela: pd.DataFrame) -> pd.DataFrame:
    """A tabela com ``instancia`` também nas páginas que a pasta de ``retomada`` da 0.7.0 guardou sem ela."""
    if "cd_foro" not in tabela or ("instancia" in tabela and tabela["instancia"].notna().all()):
        return tabela
    foros = tabela["cd_foro"].astype(object).where(tabela["cd_foro"].notna(), None)
    return tabela.assign(instancia=pd.Series([_instancia(foro) for foro in foros], index=tabela.index, dtype=object))


def _extract_process_metadata(details_table: HtmlElement, data: dict) -> None:
    process_link = css_first(details_table, "a.esajLinkLogin.downloadEmenta")
    if process_link is None:
        return

    data["processo"] = element_text(process_link, strip=True)
    data["cd_acordao"] = process_link.get("cdacordao")
    data["cd_foro"] = process_link.get("cdforo")


def _extract_ementa(detail_row: HtmlElement) -> str:
    """Devolve a ementa sem o rótulo ``Ementa:`` do início do texto.

    Ementa longa vem em duas ``div align="justify"``: a prévia truncada,
    visível e sem ``style``, e a completa, com ``display: none``. Ementa curta
    vem numa ``div`` só. Preferir a oculta evita colar a prévia na ementa (#713).
    """
    divs = css_select(detail_row, 'div[align="justify"]')
    ocultas = [div for div in divs if "display: none" in (div.get("style") or "")]
    fonte = ocultas[0] if ocultas else divs[0] if divs else detail_row
    text = normalizar_texto(element_text(fonte, " ", strip=True))
    return text.removeprefix("Ementa:").strip()


def _extract_labeled_value(detail_row: HtmlElement, label: str) -> tuple[str, str] | None:
    full_text = element_text(detail_row, " ", strip=True)
    value = normalizar_texto(full_text).replace(label, "", 1).strip().lstrip(":").strip()
    key = _normalize_key(label)
    if key == "outros_numeros":
        return None
    return key, value


def _extract_detail(detail_row: HtmlElement, data: dict) -> None:
    strong = next(detail_row.iter("strong"), None)
    if strong is None:
        return

    label = element_text(strong, strip=True)
    if "ementa:" in label.lower():
        data["ementa"] = _extract_ementa(detail_row)
        return

    labeled_value = _extract_labeled_value(detail_row, label)
    if labeled_value is not None:
        key, value = labeled_value
        data[key] = value


def _parse_result_row(result_row: HtmlElement) -> dict | None:
    cells = [c for c in result_row if c.tag == "td"]
    if len(cells) < 2:
        cells = list(result_row.iter("td"))
    if len(cells) < 2:
        return None

    details_table = next(cells[1].iter("table"), None)
    if details_table is None:
        return None

    # Decisão sem ementa vem sem a linha ``Ementa:``; o ``N/A`` do eSAJ fica
    # só no texto oculto de "ementa sem formatação" (#713).
    data: dict = {"ementa": None}
    _extract_process_metadata(details_table, data)
    for detail_row in details_table.iter("tr"):
        if "ementaClass2" in (detail_row.get("class") or ""):
            _extract_detail(detail_row, data)
    return data


# Colunas da busca sem resultado, as mesmas que a página com resultados traz
# nos tribunais do eSAJ. Com resultados, as colunas saem dos rótulos do HTML.
_COLUNAS_CJSG = [
    "processo", "cd_acordao", "cd_foro", "classe_assunto", "classe", "assunto", "relator", "comarca",
    "orgao_julgador", "data_julgamento", "data_publicacao", "instancia", "tipo_decisao", "ementa",
]


#: Como o eSAJ grava a data que falta: 30/12/1899, o "zero" de data do Delphi e do OLE. Em
#: 19/12/2026, sem termo, o cjsg do TJMS tinha 61 decisões "julgadas" (e 7 "publicadas") nesse dia,
#: de processos de 2009 em diante e publicadas de 2010 a 2026 (o tribunal é de 1979), e o cjpg do
#: TJSP 65 sentenças "disponibilizadas", de processos de 2007 a 2015. TJSP (cjsg), TJAC, TJAM, TJCE
#: e o cjpg do TJMS tinham 0. As datas do cjsg e do cjpg saem em ``date``, e a que falta, ``NaT``.
#: Na consulta de processo, em 21/12/2026, o cpopg do TJSP trazia nesse dia a condenação e o trânsito
#: em julgado de dois processos de 2011 e 2015, no fim das movimentações (``cpopg_parse``).
DATA_AUSENTE = date(1899, 12, 30)


def tabela_de_decisoes(
    linhas: list[dict], sem_linhas: list[str], colunas_de_data: list[str], colunas: list[str] | None = None
) -> pd.DataFrame:
    """A tabela do cjsg ou do cjpg, com as datas em ``date`` e a :data:`DATA_AUSENTE` vazia.

    As ``colunas`` são as das linhas, na ordem em que aparecem, se não vierem; sem nenhuma linha, as ``sem_linhas``.
    """
    if not linhas:
        return pd.DataFrame(columns=sem_linhas)
    return coerce_br_date_columns(
        esvaziar_data_ausente(pd.DataFrame(linhas, columns=colunas), colunas_de_data, DATA_AUSENTE), colunas_de_data
    )


def _colunas_da_pagina(linhas: list[dict]) -> list[str]:
    """As colunas que as linhas de uma página trazem, na ordem em que aparecem, com ``ementa`` no fim."""
    colunas = dict.fromkeys(coluna for linha in linhas for coluna in linha)
    return sorted(colunas, key=lambda coluna: coluna == "ementa")


def _tabela_das_paginas(paginas: list[list[dict]]) -> pd.DataFrame:
    """A tabela das linhas de todas as ``paginas``, montada uma vez; com :data:`_COLUNAS_CJSG` sem nenhuma linha."""
    linhas = [linha for pagina in paginas for linha in pagina]
    colunas = list(dict.fromkeys(coluna for pagina in paginas for coluna in _colunas_da_pagina(pagina)))
    return com_classe_e_assunto(
        tabela_de_decisoes(linhas, _COLUNAS_CJSG, ["data_julgamento", "data_publicacao"], colunas)
    )


def cjsg_parse_single_page(path: str | Path) -> pd.DataFrame:
    return _tabela_das_paginas([cjsg_linhas_do_arquivo(path)])


def cjsg_linhas_do_arquivo(path: str | Path) -> list[dict]:
    """As decisões da página gravada em ``path``, uma por dicionário."""
    return _linhas_da_pagina(Path(path).read_bytes())


def cjsg_ler_paginas(paginas: list[str]) -> pd.DataFrame:
    """As páginas do cjsg como chegam do portal (o texto decodificado em latin1), lidas como o arquivo gravado.

    É a tabela que a retomada grava de cada página: a mesma do
    :meth:`~juscraper.courts._esaj.base.EsajSearchScraper.cjsg_parse` da
    página salva em disco, que é o texto em latin1.
    """
    return _tabela_das_paginas([_linhas_da_pagina(pagina.encode("latin1")) for pagina in paginas])


def _tipo_decisao(doc: HtmlElement) -> TipoDecisao | None:
    """A aba da página, ``"acordao"`` ou ``"monocratica"``, pelo ``id`` do input do total; ``None`` sem ele."""
    abas = {no.get("id", "").rpartition("-")[2] for no in css_select(doc, _INPUT_DO_TOTAL)}
    return _TIPO_POR_ABA.get(abas.pop()) if len(abas) == 1 else None


def _linhas_da_pagina(content: bytes) -> list[dict]:
    doc = parse_html(content)
    tipo_decisao = _tipo_decisao(doc)
    processos: list[dict] = []

    for result_row in css_select(doc, SELETOR_LINHAS_CJSG):
        process = _parse_result_row(result_row)
        if process is not None:
            instancia = _instancia(process.get("cd_foro"))
            processos.append({**process, "instancia": instancia, "tipo_decisao": tipo_decisao})

    return processos


_ARVORE_COLUNAS = ["id", "nome", "id_pai", "nivel", "selecionavel", "caminho"]


@functools.cache
def _flags_no_arvore(cls: str | None) -> tuple[bool, bool]:
    """``(é node, é selectable)`` para o atributo ``class`` de um ``<span>`` da árvore."""
    if not cls or "node" not in cls:
        return False, False
    partes = cls.split()
    return "node" in partes, "selectable" in partes


def _preencher_ancestrais(
    pilha: list[list[str | None] | None], id_no: str | None, nome: str
) -> None:
    """Preenche os ``<li>`` ainda sem ``span.node`` com o primeiro ``span.node`` encontrado dentro deles."""
    # O primeiro ``span.node`` visitado em pré-ordem sob um ``<li>`` é o primeiro descendente dele.
    primeiro = len(pilha) - 1
    while primeiro > 0 and pilha[primeiro - 1] is None:
        primeiro -= 1
    anterior = pilha[primeiro - 1] if primeiro > 0 else None
    caminho = anterior[1] if anterior is not None else None
    for idx in range(primeiro, len(pilha)):
        caminho = nome if caminho is None else f"{caminho} > {nome}"
        pilha[idx] = [id_no, caminho]


def _registrar_no_arvore(
    elem: HtmlElement,
    pilha: list[list[str | None] | None],
    colunas: dict[str, list],
) -> None:
    """Registra um ``<span>`` da árvore nas listas de ``colunas``, se tiver a classe ``node``."""
    e_node, selecionavel = _flags_no_arvore(elem.get("class"))
    if not e_node:
        return
    id_no = elem.get("value") or elem.get("searchid") or None
    nome = (elem.text or "").strip() if len(elem) == 0 else element_text(elem, strip=True)
    if pilha and pilha[-1] is None:
        _preencher_ancestrais(pilha, id_no, nome)
    pai = pilha[-2] if len(pilha) >= 2 else None
    topo = pilha[-1] if pilha else None
    colunas["id"].append(str(id_no or ""))
    colunas["nome"].append(nome)
    colunas["id_pai"].append(pai[0] if pai is not None else None)
    colunas["nivel"].append(len(pilha))
    colunas["selecionavel"].append(selecionavel)
    colunas["caminho"].append((topo[1] or "") if topo is not None else "")


def _coletar_arvore(doc: HtmlElement) -> dict[str, list]:
    """Percorre ``<li>`` e ``<span>`` em C (``iterwalk``), preenchendo ancestrais de forma preguiçosa."""
    colunas: dict[str, list] = {nome: [] for nome in _ARVORE_COLUNAS}
    pilha: list[list[str | None] | None] = []
    for evento, elem in etree.iterwalk(doc, events=("start", "end"), tag=("li", "span")):
        if elem.tag == "li":
            if evento == "start":
                pilha.append(None)
            else:
                pilha.pop()
        elif evento == "start":
            _registrar_no_arvore(elem, pilha, colunas)
    return colunas


def parse_arvore(html: str) -> pd.DataFrame:
    """Parseia o HTML de uma arvore eSAJ (classes/assuntos/secoes/varas).

    Le o fragmento retornado por um endpoint ``*TreeSelect.do`` (a arvore
    inteira vem num unico GET) e devolve um ``DataFrame`` achatado, uma linha
    por no, preservando a hierarquia via ``id_pai``/``nivel``/``caminho``.

    A hierarquia e derivada do aninhamento ``<ul>/<li>`` do DOM, nao do
    atributo ``searchValue`` — em arvores reais o ``searchValue`` dos nos
    intermediarios as vezes vem malformado, enquanto o aninhamento e sempre
    confiavel. Um mesmo ``id`` pode aparecer em mais de um ramo; cada
    ocorrencia vira uma linha (a arvore nao e um conjunto de ids unicos).

    Args:
        html: HTML completo retornado pelo endpoint ``*TreeSelect.do``
            (ja decodificado para ``str``).

    Returns:
        pd.DataFrame com as colunas ``id`` (str), ``nome`` (str, caixa
            original), ``id_pai`` (str | None — ``None`` na raiz), ``nivel``
            (int, raiz = 1), ``selecionavel`` (bool — folhas selecionaveis) e
            ``caminho`` (str — nomes dos ancestrais ate o no, juntados por
            `` > ``). Vazio quando o HTML nao contem nos.
    """
    colunas = _coletar_arvore(parse_html(html))
    if not colunas["id"]:
        return pd.DataFrame(columns=_ARVORE_COLUNAS)
    return pd.DataFrame(colunas)


_T = TypeVar("_T")


def ler_diretorio(
    diretorio: Path,
    ler_pagina: Callable[[Path], _T],
    montar: Callable[[list[_T]], pd.DataFrame],
    *,
    endpoint: str,
) -> pd.DataFrame:
    """Lê cada HTML do diretório; arquivo que falha impede devolver o resto como completo.

    Leitura de diretório comum ao ``cjsg`` e ao ``cjpg`` da família eSAJ. Uma
    página traz várias decisões, e a perdida não tem linha onde ser marcada.
    Por isso a falha parcial levanta
    :class:`~juscraper.core.exceptions.ColetaParcialError`, com o DataFrame
    das páginas lidas em ``.resultado``, como no auto-chunk do eSAJ (#459).

    Args:
        diretorio: Pasta percorrida de forma recursiva (``*.htm`` e ``*.html``).
        ler_pagina: Parser de um arquivo; o erro que vira linha na matriz de falhas
            (:func:`~juscraper.core.failures.falha_vira_linha`)
            perde só aquele arquivo, e o resto propaga.
        montar: Faz a tabela com o que ``ler_pagina`` leu de cada arquivo; da lista
            vazia, a tabela sem linhas do endpoint.
        endpoint: Nome do método na mensagem do erro (``"cjsg"``, ``"cjpg"``).

    Returns:
        As páginas lidas, juntas; a tabela sem linhas quando o
            diretório não tem HTML.

    Raises:
        ColetaParcialError: Quando parte dos arquivos falha.
        ValueError: Quando todos os arquivos falham.
        Exception: O erro de leitura que não vira linha na matriz de falhas, como veio.
    """
    # Em ordem: a listagem do sistema de arquivos não tem ordem garantida (o ext4 não ordena), e ela
    # decide a ordem das linhas. Pela extensão, e não só pelo glob: ``*.ht*`` pega também o temporário
    # (``cjsg_00001.html.tmp``) que uma queda no meio da gravação deixa.
    arquivos = sorted(
        f for f in diretorio.rglob("*.ht*") if f.is_file() and f.suffix.lower() in {".htm", ".html"}
    )
    resultados = []
    falhas: list[tuple[Path, Exception]] = []
    for arquivo in tqdm(arquivos, desc="Processando documentos"):
        try:
            resultados.append(ler_pagina(arquivo))
        except Exception as e:
            if not falha_vira_linha(e):
                raise
            falhas.append((arquivo, e))
    for arquivo_falho, erro_falho in falhas:
        logger.error("Erro ao processar %s: %s", arquivo_falho, erro_falho)
    resultado = montar(resultados)
    if not falhas:
        return resultado
    # O caminho relativo, e não só o nome: o auto-chunk grava uma pasta por
    # janela, com os mesmos nomes de arquivo em cada uma.
    perdidas = [str(arquivo.relative_to(diretorio)) for arquivo, _ in falhas]
    # Absoluta: no ``cjsg`` e no ``cjpg``, é a pasta que fica para reler a perdida.
    pasta = diretorio.resolve()
    erro = falhas[0][1]
    # Com falha total, devolver vazio confundiria "o layout mudou e nada foi
    # lido" com "a busca não trouxe resultados".
    if not resultados:
        raise ValueError(
            f"Nenhum dos {len(arquivos)} arquivo(s) em {pasta} pôde ser "
            f"processado. Primeiro erro, em {perdidas[0]}: {descrever_erro(erro)}"
        ) from erro
    # Todas as páginas perdidas vão na mensagem, e não só os exemplos de
    # resumir_falhas: é por ela que se sabe quais baixar de novo.
    raise ColetaParcialError(
        f"{endpoint}: {len(falhas)} de {len(arquivos)} página(s) em {pasta} falharam: "
        f"{', '.join(perdidas)}. Primeiro erro, em {perdidas[0]}: {descrever_erro(erro)}. "
        f"As {len(resultados)} página(s) lidas estão no atributo .resultado do erro; "
        ".falhas traz a exceção de cada página que falhou, na ordem da mensagem.",
        resultado=resultado,
        falhas=[(None, None, falha) for _, falha in falhas],
    ) from erro


def ler_arquivo_ou_diretorio(
    path: str | Path,
    ler_pagina: Callable[[Path], pd.DataFrame],
    colunas: list[str],
    *,
    endpoint: str,
) -> pd.DataFrame:
    """Lê um HTML baixado, cujo erro propaga como veio, ou a pasta deles, por :func:`ler_diretorio`.

    Raises:
        FileNotFoundError: Quando ``path`` não existe ou não é arquivo nem
            diretório acessível.
    """
    return ler_arquivo_ou_pasta(
        path,
        ler_pagina,
        lambda pasta: ler_diretorio(
            pasta, ler_pagina, lambda lidas: juntar_tabelas(lidas, pd.DataFrame(columns=colunas)), endpoint=endpoint
        ),
    )


def cjsg_parse_manager(path: str | Path) -> pd.DataFrame:
    """Lê os HTMLs baixados pelo ``cjsg``; ver :func:`ler_diretorio`."""
    return ler_arquivo_ou_pasta(
        path,
        cjsg_parse_single_page,
        lambda pasta: ler_diretorio(pasta, cjsg_linhas_do_arquivo, _tabela_das_paginas, endpoint="cjsg"),
    )
