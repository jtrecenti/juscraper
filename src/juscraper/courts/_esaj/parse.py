"""HTML parsers for eSAJ cjsg results.

Absorbs the 6 near-identical ``cjsg_parse.py`` modules from the courts.
``cjsg_n_results`` le o total do ``input#totalResultadoAbaRetornoFiltro-*``
quando ele existe; sem ele, o resumo "Resultados X a Y de N" ou o aviso de
busca vazia no contêiner dele (:func:`contar_pelo_texto`, comum ao cjpg). Sem
nenhum dos três, a contagem levanta em vez de ser estimada (``CONTRIBUTING.md``
> **Contagem de páginas e resultados em HTML**). The parser treats latin-1 as
the expected server encoding (falls back to utf-8 for test samples that were
re-saved).
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

import pandas as pd
from bs4 import BeautifulSoup
from bs4.element import Tag
from tqdm import tqdm

from ...core.exceptions import BuscaRecusadaError, ColetaParcialError, PaginaInesperadaError
from ...core.failures import descrever_erro
from ...core.parse_utils import juntar_tabelas, normalizar_texto, traduzir_c1_cp1252
from ...utils.pagination import AvisoVazio, ConferenciaDePaginas, extract_count_with_cascade, resolve_total_pages
from ...utils.texto import para_ascii
from .processo import mensagem_do_esaj

FALHAS_DE_LEITURA: tuple[type[Exception], ...] = (OSError, ValueError, AttributeError)
"""Exceções da leitura de um arquivo baixado que perdem só aquele arquivo, e não encerram a leitura do diretório.

A mesma em todo parse por arquivo da família eSAJ (``cjsg``, ``cjpg`` e o
``cpopg`` e o ``cposg`` do TJSP); cada um diz o que faz com o arquivo perdido.
``ValueError`` inclui o ``UnicodeDecodeError`` do arquivo que não é UTF-8 e a
página de erro que o parser recusa; o ``AttributeError`` é o sinal
usual da marcação que o parser não lê (um ``find`` que volta ``None``).
``KeyError`` e ``TypeError`` propagam: ver **Limites conhecidos do download
cpopg e cposg** em ``CONTRIBUTING.md``.
"""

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


def _raise_page_error(soup: Tag) -> None:
    error_divs = soup.find_all(["div", "span", "p"], class_=_ERROR_CLASS_RE)
    if not error_divs:
        return

    error_text = " ".join(elem.get_text().lower() for elem in error_divs[:3])
    if "captcha" in error_text or "verificação" in error_text:
        raise ValueError(
            "Captcha não foi resolvido. A página pode requerer verificação manual."
        )

    error_msg = " ".join(elem.get_text() for elem in error_divs[:3]).strip()
    if error_msg:
        raise ValueError(f"Erro detectado na página: {error_msg[:200]}")


# Mensagens de ``#mensagemRetorno`` com que o eSAJ recusa a busca em si (30/11/2026).
_RECUSAS_DA_BUSCA = ("Preencha ao menos um campo de pesquisa",)


def _levantar_sem_contagem(soup: Tag, tribunal: str) -> NoReturn:
    # O eSAJ põe em ``#mensagemRetorno`` tanto a recusa da busca ("Preencha ao
    # menos um campo de pesquisa." no cjpg sem campo) quanto erros passageiros
    # ("Tente novamente mais tarde", consultas simultâneas). Só a recusa vira
    # ``BuscaRecusadaError``; o texto das demais vai na mensagem do erro.
    mensagem = mensagem_do_esaj(soup)
    if mensagem and any(recusa in mensagem for recusa in _RECUSAS_DA_BUSCA):
        raise BuscaRecusadaError(mensagem, tribunal=tribunal, etapa="contagem")
    if mensagem:
        motivo = f'traz no lugar dos resultados a mensagem do eSAJ "{mensagem}"'
    elif soup.find("form", id=_FORM_ID_RE):
        motivo = "ainda é a página de consulta; o formulário pode não ter sido submetido corretamente"
    else:
        motivo = "não traz a contagem de resultados nem o aviso de busca vazia"
    raise PaginaInesperadaError(
        f"{tribunal}: a página de resultados {motivo}; o total não pode ser determinado sem estimar.",
        tribunal=tribunal,
        etapa="contagem",
    )


def _total_do_resumo(soup: Tag) -> int | None:
    # A célula tem de ser só o resumo: a de layout, que envolve a página
    # inteira, também contém "Resultados ..." e termina nos links de
    # paginação, de onde um ``\d+$`` tiraria o "1" de uma página só.
    for celula in soup.find_all("td"):
        resumo = _RESUMO_RE.fullmatch(celula.get_text().strip())
        if resumo is not None:
            return int(resumo.group(1))
    return None


def contar_pelo_texto(soup: Tag, *, seletor_linhas: str, aviso: AvisoVazio, tribunal: str) -> int:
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
    for linha in soup.select(seletor_linhas):
        linha.extract()
    total = _total_do_resumo(soup)
    if total is not None:
        return total
    if extract_count_with_cascade(soup, aviso_vazio=aviso) == 0:
        return 0
    _levantar_sem_contagem(soup, tribunal)


def _total_declarado(soup: Tag) -> int | None:
    # A página de ``trocaDePagina.do`` traz um único input, o da aba pedida
    # em ``tipoDeDecisao``: ``-A`` (acórdãos) ou ``-D`` (monocráticas).
    inputs = soup.select("input[id^=totalResultadoAbaRetornoFiltro-]")
    if len(inputs) != 1:
        return None
    valor = str(inputs[0].get("value") or "").strip()
    return int(valor) if re.fullmatch(r"[0-9]+", valor) else None


def cjsg_n_results(html_source: str | bytes | Tag, *, tribunal: str = "eSAJ") -> int:
    """Extract the total number of results from a cjsg first-page HTML.

    Canonical implementation — used by all six eSAJ courts. Sibling of
    :func:`cjsg_n_pags`, which divides it by the page size.

    Used by the ``count_only=True`` short-circuit in
    :meth:`EsajSearchScraper.cjsg` (issue #92) and by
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
    soup = _sopa(html_source)  # a ``Tag`` recebida perde as linhas em :func:`contar_pelo_texto`
    _raise_page_error(soup)
    total = _total_declarado(soup)
    if total is not None:
        return total
    return contar_pelo_texto(soup, seletor_linhas=SELETOR_LINHAS_CJSG, aviso=AVISO_VAZIO_CJSG, tribunal=tribunal)


def cjsg_n_pags(
    html_source: str | bytes | Tag, *, resultados_por_pagina: int = CJSG_RESULTADOS_POR_PAGINA, tribunal: str = "eSAJ"
) -> int:
    """Extract the total number of pages from a cjsg first-page HTML.

    Divide :func:`cjsg_n_results` por ``resultados_por_pagina`` (20 na
    maioria dos tribunais; 10 no TJAM e 100 no TJMS). Numa busca de mais de
    uma página, a página lida tem de vir cheia: com outro número de linhas, o
    tamanho de página do portal não é o esperado, e a conta pediria páginas a
    mais (vazias) ou a menos (resultados perdidos).

    Raises:
        ValueError: Same conditions as :func:`cjsg_n_results`.
        PaginaInesperadaError: Numa busca de várias páginas, quando a página
            lida não traz ``resultados_por_pagina`` linhas, ou quando traz
            mais linhas que a contagem.

    Returns:
        Number of pages (0 when the search returned no hits, >=1 otherwise).
    """
    soup = _sopa(html_source)
    n_linhas = cjsg_n_itens(soup)  # antes da contagem, que pode tirar as linhas da sopa
    n_results = cjsg_n_results(soup, tribunal=tribunal)
    return paginas_da_busca(n_results, n_linhas, resultados_por_pagina=resultados_por_pagina, tribunal=tribunal)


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


def _sopa(pagina: str | bytes | Tag) -> Tag:
    return pagina if isinstance(pagina, Tag) else BeautifulSoup(pagina, "html.parser")


def cjsg_n_itens(pagina: str | bytes | Tag) -> int | None:
    """Linhas de resultado de uma página do cjsg; ``None`` se ela não é página de resultados.

    A página de resultados, com ou sem linhas, traz o input oculto
    ``totalResultadoAbaRetornoFiltro-*`` (ver :func:`_total_declarado`);
    o formulário, a página de erro e a sessão expirada, não.
    """
    soup = _sopa(pagina)
    if not soup.select("input[id^=totalResultadoAbaRetornoFiltro-]"):
        return None
    return len(soup.select(SELETOR_LINHAS_CJSG))


def cjsg_chaves(pagina: str | bytes | Tag) -> list[str]:
    """``cdacordao`` de cada linha de uma página do cjsg, para conferir a repetição de páginas.

    A linha traz o link da ementa duas vezes; vale o primeiro.
    """
    links = (linha.select_one("a.downloadEmenta[cdacordao]") for linha in _sopa(pagina).select(SELETOR_LINHAS_CJSG))
    return [str(link["cdacordao"]) for link in links if link is not None]


def _normalize_key(label: str) -> str:
    key = label.replace(":", "").strip().lower()
    key = _GENDER_MARKER_RE.sub("", key)
    key = para_ascii(key)
    key = key.replace(" ", "_").replace("(", "").replace(")", "").replace("/", "_")
    key = key.replace("_de_", "_").replace("_do_", "_")
    key = re.sub(r"_+", "_", key).strip("_")
    return _TYPO_FIXES.get(key, key)


def _read_html(path: str | Path) -> str:
    r"""Lê o HTML salvo com os caracteres do windows-1252.

    O eSAJ declara iso-8859-1, mas manda windows-1252: o travessão "–" chega
    como o byte 0x96, que o latin-1 lê como o controle U+0096, e
    :func:`~juscraper.core.parse_utils.traduzir_c1_cp1252` o devolve.

    O ``\r\n`` das respostas do eSAJ sai do texto em :func:`normalizar_texto`,
    aplicada à ementa e aos demais campos.
    """
    return _texto_do_html(Path(path).read_bytes())


def _texto_do_html(raw: bytes) -> str:
    """Os bytes da página em texto: UTF-8, ou latin1 com os caracteres do windows-1252 (:func:`_read_html`)."""
    try:
        texto = raw.decode("utf-8")
    except UnicodeDecodeError:
        texto = raw.decode("latin1")
    return traduzir_c1_cp1252(texto)


def _extract_process_metadata(details_table: Tag, data: dict) -> None:
    process_link = details_table.find("a", class_="esajLinkLogin downloadEmenta")
    if process_link is None:
        return

    data["processo"] = process_link.get_text(strip=True)
    data["cd_acordao"] = process_link.get("cdacordao")
    data["cd_foro"] = process_link.get("cdforo")


def _extract_ementa(detail_row: Tag) -> str:
    """Devolve a ementa sem o rótulo ``Ementa:`` do início do texto.

    Ementa longa vem em duas ``div align="justify"``: a prévia truncada,
    visível e sem ``style``, e a completa, com ``display: none``. Ementa curta
    vem numa ``div`` só. Preferir a oculta evita colar a prévia na ementa (#713).
    """
    divs = detail_row.find_all("div", align="justify")
    ocultas = [div for div in divs if "display: none" in str(div.get("style", ""))]
    fonte = ocultas[0] if ocultas else divs[0] if divs else detail_row
    text = normalizar_texto(fonte.get_text(" ", strip=True))
    return text.removeprefix("Ementa:").strip()


def _extract_labeled_value(detail_row: Tag, label: str) -> tuple[str, str] | None:
    full_text = detail_row.get_text(" ", strip=True)
    value = normalizar_texto(full_text.replace(label, "", 1).strip().lstrip(":").strip())
    key = _normalize_key(label)
    if key == "outros_numeros":
        return None
    return key, value


def _extract_detail(detail_row: Tag, data: dict) -> None:
    strong = detail_row.find("strong")
    if strong is None:
        return

    label = strong.get_text(strip=True)
    if "ementa:" in label.lower():
        data["ementa"] = _extract_ementa(detail_row)
        return

    labeled_value = _extract_labeled_value(detail_row, label)
    if labeled_value is not None:
        key, value = labeled_value
        data[key] = value


def _parse_result_row(result_row: Tag) -> dict | None:
    cells = result_row.find_all("td")
    if len(cells) < 2:
        return None

    details_table = cells[1].find("table")
    if details_table is None:
        return None

    # Decisão sem ementa vem sem a linha ``Ementa:``; o ``N/A`` do eSAJ fica
    # só no texto oculto de "ementa sem formatação" (#713).
    data: dict = {"ementa": None}
    _extract_process_metadata(details_table, data)
    for detail_row in details_table.find_all("tr", class_="ementaClass2"):
        _extract_detail(detail_row, data)
    return data


# Colunas da busca sem resultado, as mesmas que a página com resultados traz
# nos tribunais do eSAJ. Com resultados, as colunas saem dos rótulos do HTML.
_COLUNAS_CJSG = [
    "processo", "cd_acordao", "cd_foro", "classe_assunto", "relator", "comarca",
    "orgao_julgador", "data_julgamento", "data_publicacao", "ementa",
]


def _to_dataframe(processes: list[dict]) -> pd.DataFrame:
    if not processes:
        return pd.DataFrame(columns=_COLUNAS_CJSG)
    dataframe = pd.DataFrame(processes)
    if "ementa" not in dataframe.columns:
        return dataframe
    columns = [column for column in dataframe.columns if column != "ementa"]
    return dataframe[[*columns, "ementa"]]


def cjsg_parse_single_page(path: str | Path) -> pd.DataFrame:
    return _parse_html(_read_html(path))


def cjsg_ler_paginas(paginas: list[str]) -> pd.DataFrame:
    """As páginas do cjsg como chegam do portal (o texto decodificado em latin1), lidas como o arquivo gravado.

    É a tabela que a retomada grava de cada página: a mesma do
    :meth:`~juscraper.courts._esaj.base.EsajSearchScraper.cjsg_parse` da
    página salva em disco, que é o texto em latin1.
    """
    tabelas = [_parse_html(_texto_do_html(pagina.encode("latin1"))) for pagina in paginas]
    return juntar_tabelas(tabelas, pd.DataFrame(columns=_COLUNAS_CJSG))


def _parse_html(content: str) -> pd.DataFrame:
    soup = BeautifulSoup(content, "html.parser")
    processos: list[dict] = []

    for result_row in soup.find_all("tr", class_="fundocinza1"):
        process = _parse_result_row(result_row)
        if process is not None:
            processos.append(process)

    return _to_dataframe(processos)


_ARVORE_COLUNAS = ["id", "nome", "id_pai", "nivel", "selecionavel", "caminho"]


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
    soup = BeautifulSoup(html, "html.parser")
    linhas: list[dict] = []

    for span in soup.select("span.node"):
        node_id = span.get("value") or span.get("searchid") or ""
        classes = span.get_attribute_list("class")
        # ``find_parents("li")`` devolve do mais proximo (o <li> do proprio no)
        # ao mais distante (raiz); cada nivel da arvore e exatamente um <li>.
        lis = span.find_parents("li")
        # Nome proprio de cada ancestral: o primeiro ``span.node`` em ordem de
        # documento dentro do <li> e sempre o no daquele <li> (os filhos vem
        # depois, em <ul> aninhados).
        nomes_ancestrais: list[str] = []
        for li in reversed(lis):  # raiz -> no
            no_span = li.find("span", class_="node")
            if no_span is not None:
                nomes_ancestrais.append(no_span.get_text(strip=True))

        id_pai = None
        if len(lis) >= 2:
            pai_span = lis[1].find("span", class_="node")
            if pai_span is not None:
                id_pai = pai_span.get("value") or pai_span.get("searchid") or None

        linhas.append({
            "id": str(node_id),
            "nome": span.get_text(strip=True),
            "id_pai": id_pai,
            "nivel": len(lis),
            "selecionavel": "selectable" in classes,
            "caminho": " > ".join(nomes_ancestrais),
        })

    if not linhas:
        return pd.DataFrame(columns=_ARVORE_COLUNAS)
    return pd.DataFrame(linhas, columns=_ARVORE_COLUNAS)


EXTENSOES_DE_PAGINA = frozenset({".htm", ".html"})
"""As extensões das páginas que :func:`ler_diretorio` lê."""


def ler_diretorio(
    diretorio: Path,
    ler_pagina: Callable[[Path], pd.DataFrame],
    colunas: list[str],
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
        ler_pagina: Parser de um arquivo; o erro de :data:`FALHAS_DE_LEITURA`
            perde só aquele arquivo, e o resto propaga.
        colunas: Colunas da tabela sem linhas do endpoint.
        endpoint: Nome do método na mensagem do erro (``"cjsg"``, ``"cjpg"``).

    Returns:
        As páginas lidas, juntas; sem linhas, com ``colunas``, quando o
            diretório não tem HTML.

    Raises:
        ColetaParcialError: Quando parte dos arquivos falha.
        ValueError: Quando todos os arquivos falham.
    """
    # Em ordem: a listagem do sistema de arquivos não tem ordem garantida (o ext4 não ordena), e ela
    # decide a ordem das linhas. Pela extensão, e não só pelo glob: ``*.ht*`` pega também o temporário
    # (``cjsg_00001.html.tmp``) que uma queda no meio da gravação deixa.
    arquivos = sorted(
        f for f in diretorio.rglob("*.ht*") if f.is_file() and f.suffix.lower() in EXTENSOES_DE_PAGINA
    )
    resultados = []
    falhas: list[tuple[Path, Exception]] = []
    for arquivo in tqdm(arquivos, desc="Processando documentos"):
        try:
            resultados.append(ler_pagina(arquivo))
        except FALHAS_DE_LEITURA as e:
            falhas.append((arquivo, e))
    for arquivo_falho, erro_falho in falhas:
        logger.error("Erro ao processar %s: %s", arquivo_falho, erro_falho)
    resultado = juntar_tabelas(resultados, pd.DataFrame(columns=colunas))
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
    caminho = Path(path)
    if caminho.is_file():
        return ler_pagina(caminho)
    if caminho.is_dir():
        return ler_diretorio(caminho, ler_pagina, colunas, endpoint=endpoint)
    raise FileNotFoundError(f"Caminho não encontrado ou inacessível: {caminho}")


def cjsg_parse_manager(path: str | Path) -> pd.DataFrame:
    """Lê os HTMLs baixados pelo ``cjsg``; ver :func:`ler_diretorio`."""
    return ler_arquivo_ou_diretorio(path, cjsg_parse_single_page, _COLUNAS_CJSG, endpoint="cjsg")
