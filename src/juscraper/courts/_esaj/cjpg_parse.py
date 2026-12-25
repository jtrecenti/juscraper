"""Parse do cjpg do eSAJ (consulta de julgados de primeiro grau), comum a TJSP e TJMS."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from ...common.caminhos import ler_arquivo_ou_pasta
from ...core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ...core.tabelas import coerce_br_date_columns, esvaziar_data_ausente
from ...utils.pagination import AvisoVazio, extract_count_with_cascade
from .parse import (
    DATA_AUSENTE,
    _levantar_sem_contagem,
    _raise_page_error,
    contar_pelo_texto,
    ler_diretorio,
    paginas_da_busca,
)

_CJPG_PAGE_SIZE = 10
SELETOR_LINHAS_CJPG = "#divDadosResultado tr.fundocinza1"
# Busca vazia: o aviso fica num ``div.aviso``; as sentenças citam a frase.
AVISO_VAZIO_CJPG = AvisoVazio(("div.aviso",), ("nenhum resultado",))

MARCA_PAGINA_NAO_BAIXADA = "juscraper-pagina-nao-baixada"
"""``id`` do elemento que ``cjpg_download`` grava no lugar da página que não conseguiu baixar."""

# Chaves que saem do rótulo da página com outro nome: "Magistrado:" vira a
# coluna canônica ``relator``, e "Vara:", ``orgao_julgador`` (#12), as mesmas do
# ``cjsg`` e dos demais tribunais.
_CHAVES_CANONICAS = {
    'data_de_disponibilização': 'data_disponibilizacao',
    'magistrado': 'relator',
    'vara': 'orgao_julgador',
}

# Colunas da busca sem resultado, as mesmas que a página com resultados traz
# no TJSP e no TJMS. Com resultados, as colunas saem dos rótulos do HTML.
_COLUNAS = [
    'cd_processo', 'cd_foro', 'nm_alias', 'cd_documento', 'processo', 'classe', 'assunto',
    'relator', 'comarca', 'foro', 'orgao_julgador', 'data_disponibilizacao', 'inteiro_teor',
]


def cjpg_n_results(page_source: str | bytes | HtmlElement, *, tribunal: str = "eSAJ") -> int:
    """Total de resultados de uma busca do cjpg, lido da primeira página.

    Usado pelo ``count_only=True`` de
    :meth:`~juscraper.courts._esaj.cjpg.EsajCjpgScraper.cjpg` (#92) e, por
    :func:`cjpg_n_pags`, pelo download. Lê o texto da página como o
    :func:`~juscraper.courts._esaj.parse.cjsg_n_results` (a página do cjpg
    não traz o input oculto com o total): o resumo "Resultados X a Y de N"
    ou o aviso de busca vazia no ``div.aviso``.

    Returns:
        Número de resultados (0 quando a busca não trouxe nada).

    Raises:
        ValueError: Página com marcador de erro ou captcha.
        PaginaInesperadaError: Página sem o resumo e sem o aviso de busca
            vazia (formulário, página de erro, markup novo). Herda de
            ``ValueError``.
    """
    doc = parse_html(page_source)  # o ``HtmlElement`` recebido perde as linhas em ``contar_pelo_texto``
    _raise_page_error(doc)
    return contar_pelo_texto(doc, seletor_linhas=SELETOR_LINHAS_CJPG, aviso=AVISO_VAZIO_CJPG, tribunal=tribunal)


def cjpg_n_pags(page_source: str | bytes | HtmlElement, *, tribunal: str = "eSAJ") -> int:
    """Extracts the number of pages from a CJPG first-page HTML.

    Divide :func:`cjpg_n_results` por 10, o tamanho de página do cjpg (o do
    cjsg é 20). Numa busca de várias páginas, a página lida tem de vir cheia,
    como no :func:`~juscraper.courts._esaj.parse.cjsg_contagem`.

    Raises:
        ValueError: As de :func:`cjpg_n_results`.
        PaginaInesperadaError: Numa busca de várias páginas, quando a página
            lida não traz 10 linhas, ou quando traz mais linhas que a contagem.
    """
    doc = parse_html(page_source)
    n_linhas = cjpg_n_itens(doc)  # antes da contagem, que pode tirar as linhas da árvore
    n_results = cjpg_n_results(doc, tribunal=tribunal)
    return paginas_da_busca(n_results, n_linhas, resultados_por_pagina=_CJPG_PAGE_SIZE, tribunal=tribunal)


def cjpg_n_itens(page_source: str | bytes | HtmlElement) -> int | None:
    """Linhas de resultado de uma página do cjpg; ``None`` se ela não é página de resultados.

    A página com resultados os traz em ``#divDadosResultado``; a da busca
    vazia, o aviso no ``div.aviso`` (conta ``0``). O formulário, a página de
    erro e a sessão expirada não trazem nenhum dos dois.
    """
    doc = parse_html(page_source)
    if css_first(doc, "#divDadosResultado") is not None:
        return len(css_select(doc, SELETOR_LINHAS_CJPG))
    return 0 if extract_count_with_cascade(doc, aviso_vazio=AVISO_VAZIO_CJPG) == 0 else None


def cjpg_chaves(page_source: str | bytes | HtmlElement) -> list[str]:
    """``name`` do link de inteiro teor de cada linha do cjpg, para conferir a repetição de páginas."""
    linhas = css_select(parse_html(page_source), SELETOR_LINHAS_CJPG)
    links = (css_first(linha, "a[style='vertical-align: top'][name]") for linha in linhas)
    return [str(link.get("name")) for link in links if link is not None]


def pagina_baixada(page_source: str | bytes | HtmlElement) -> bool:
    """A página que chegou, e não a marca da que falhou em todas as tentativas (:data:`MARCA_PAGINA_NAO_BAIXADA`)."""
    return css_first(parse_html(page_source), f"#{MARCA_PAGINA_NAO_BAIXADA}") is None


def _codigos_inteiro_teor(nome: str | None) -> dict:
    """Os códigos do ``name`` do link de inteiro teor, ``cdProcesso-cdForo-nmAlias-cdDocumento``.

    São as colunas que :meth:`~juscraper.courts._esaj.sentenca.EsajSentencaScraper.baixar_sentencas`
    lê. O ``nm_alias`` vazio, o comum no TJSP, vira ``None``. Um ``name`` com
    outro número de partes só preenche ``cd_processo``, como antes das colunas
    novas.
    """
    partes = str(nome).split('-') if nome else []
    codigos = (partes if len(partes) == 4 else partes[:1]) + [None] * 4
    cd_processo, cd_foro, nm_alias, cd_documento = codigos[:4]
    return {
        'cd_processo': cd_processo,
        'cd_foro': cd_foro,
        'nm_alias': nm_alias or None,
        'cd_documento': cd_documento,
    }


def _extrair_dados_processo(tabela_dados: HtmlElement) -> dict:
    """Extrai identificadores, detalhes e decisão de uma tabela CJPG."""
    dados_processo: dict = {}
    link_inteiro_teor = css_first(tabela_dados, "a[style='vertical-align: top']")
    if link_inteiro_teor is not None:
        dados_processo.update(_codigos_inteiro_teor(link_inteiro_teor.get('name')))
        span_negrito = css_first(link_inteiro_teor, 'span.fonteNegrito')
        dados_processo['processo'] = element_text(span_negrito).strip() if span_negrito is not None else None

    for linha in css_select(tabela_dados, 'tr.fonte'):
        if linha.find('.//strong') is not None:
            chave, valor = element_text(linha).strip().split(':', 1)
            chave = chave.strip().lower().replace(' ', '_').replace('-', '')
            chave = _CHAVES_CANONICAS.get(chave, chave)
            dados_processo[chave] = valor.strip()

    # A sentença inteira, do cabeçalho à assinatura, em todos os samples do TJSP e do TJMS (#1373).
    div_sentenca = css_first(tabela_dados, "div[align='justify'][style='display: none;']")
    if div_sentenca is not None:
        spans = list(div_sentenca.iter('span'))
        dados_processo['inteiro_teor'] = element_text(spans[-1], " ", strip=True) if spans else ''
    return dados_processo


def cjpg_parse_single(path: str | Path) -> pd.DataFrame:
    """Parseia um HTML baixado por :func:`~juscraper.courts._esaj.cjpg_download.cjpg_download`."""
    return _tabela_das_paginas([cjpg_linhas_do_arquivo(path)], pd.DataFrame(columns=_COLUNAS))


def cjpg_linhas_do_arquivo(path: str | Path) -> list[dict]:
    """As sentenças da página gravada em ``path``, uma por dicionário."""
    return _linhas_da_pagina(Path(path).read_text(encoding='utf-8'))


def cjpg_ler_paginas(paginas: list[str]) -> pd.DataFrame:
    """As páginas do cjpg como chegam do portal, lidas como o arquivo gravado: a tabela que a retomada grava."""
    return _tabela_das_paginas([_linhas_da_pagina(pagina) for pagina in paginas], pd.DataFrame(columns=_COLUNAS))


def _linhas_da_pagina(texto: str) -> list[dict]:
    doc = parse_html(texto)
    # Página de erro do eSAJ (captcha, por exemplo) não traz resultados, mas
    # não é página sem resultados: levanta, para não sair como página lida.
    _raise_page_error(doc)
    nao_baixada = css_first(doc, f"#{MARCA_PAGINA_NAO_BAIXADA}")
    if nao_baixada is not None:
        raise ValueError(f"o download falhou: {element_text(nao_baixada)}")
    processos = []
    div_dados_resultado = css_first(doc, 'div#divDadosResultado')
    if div_dados_resultado is not None:
        for tr_processo in css_select(div_dados_resultado, 'tr.fundocinza1'):
            tabela_dados = tr_processo.find('.//table')
            if tabela_dados is not None:
                processos.append(_extrair_dados_processo(tabela_dados))
    if not processos and cjpg_n_itens(doc) is None:
        # Nem resultados nem o aviso de busca vazia: a recusa ("Preencha ao
        # menos um campo de pesquisa."), o formulário ou outra página de
        # erro, que o download também levanta.
        _levantar_sem_contagem(doc, tribunal="eSAJ")
    return processos


def _tabela_das_paginas(paginas: list[list[dict]], vazia: pd.DataFrame) -> pd.DataFrame:
    """A tabela das linhas de todas as ``paginas``, montada uma vez; ``vazia`` sem nenhuma linha."""
    linhas = [linha for pagina in paginas for linha in pagina]
    if not linhas:
        return vazia
    # A disponibilização que falta vem como a data do cjsg (:data:`~juscraper.courts._esaj.parse.DATA_AUSENTE`).
    colunas_de_data = ["data_disponibilizacao"]
    return coerce_br_date_columns(
        esvaziar_data_ausente(pd.DataFrame(linhas), colunas_de_data, DATA_AUSENTE), colunas_de_data
    )


def cjpg_parse_manager(path: str | Path) -> pd.DataFrame:
    """Processa os arquivos baixados por ``cjpg_download``.

    ``path`` pode ser um arquivo HTML ou um diretório, percorrido de forma
    recursiva.

    Returns:
        Uma linha por processo. Vazio quando o diretório não tem
            arquivo HTML ou quando nenhuma página traz resultados.

    Raises:
        FileNotFoundError: Quando ``path`` não existe ou não é arquivo nem
            diretório acessível.
        ValueError: Quando o HTML de um arquivo passado diretamente não pôde
            ser interpretado, ou quando todos os arquivos de um diretório
            falharam.
        BuscaRecusadaError: Quando um arquivo passado diretamente é a recusa
            do eSAJ ("Preencha ao menos um campo de pesquisa."), com a
            mensagem do portal, como no download.
        PaginaInesperadaError: Quando um arquivo passado diretamente não é
            página de resultados nem de busca vazia (formulário, outra
            mensagem do eSAJ).
        ColetaParcialError: Quando parte dos arquivos de um diretório falha;
            ``.resultado`` traz o DataFrame das páginas lidas e ``.falhas`` uma tupla
            ``(None, None, excecao)`` por página perdida, nomeada na mensagem.
        OSError: Quando um arquivo passado diretamente não pôde ser lido.
    """
    return ler_arquivo_ou_pasta(
        path,
        cjpg_parse_single,
        lambda pasta: ler_diretorio(
            pasta, cjpg_linhas_do_arquivo, _COLUNAS, endpoint="cjpg", montar=_tabela_das_paginas
        ),
    )
