"""Shared POST-then-paginated-GET download flow for eSAJ cjsg.

Junta os ``cjsg_download.py`` quase iguais dos cinco eSAJ-puros
(TJAC/TJAL/TJAM/TJCE/TJMS) e o do TJSP. O TJSP manda um corpo um pouco
diferente (montado pelo seu ``_build_cjsg_body``) e o User-Agent do Chrome
(``CJSG_CHROME_UA``). A URL base, a pausa e o User-Agent saem do raspador; o
tipo de decisão e as páginas, do ``inp``.

Todas as chamadas HTTP — POST inicial (``resultadoCompleta.do``), GET da
primeira página (``trocaDePagina.do?pagina=1``, usado também para
descobrir o total de páginas) e GETs paginados — delegam ao retry
centralizado :meth:`juscraper.core.http.HTTPScraper._request_with_retry`
(backoff exponencial, ``Retry-After`` numérico, retry em 403/429/5xx).
Originalmente (#203) apenas os GETs paginados estavam cobertos; o gap do
POST/GET inicial foi fechado no #255 (refs #233).

``_request_with_retry`` é API contratual de ``HTTPScraper`` para subclasses
e código irmão em ``juscraper.courts.*``: o underscore marca "interno ao
juscraper" (não exportado em ``__all__``), não "privado da instância".
Decisão registrada em #201. Daí o ``pylint: disable=protected-access``
abaixo no nível de módulo.
"""
# pylint: disable=protected-access
from __future__ import annotations

import logging
import shutil
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from bs4 import BeautifulSoup, Tag
from tqdm import tqdm

from ...core.download import gravar_arquivo
from ...utils.pagination import ConferenciaDePaginas, Contagem, baixar_paginas_pedidas, paginas_no_intervalo
from .parse import (
    _raise_page_error,
    cjsg_chaves,
    cjsg_ler_paginas,
    cjsg_n_itens,
    cjsg_n_results,
    paginas_da_busca,
)

if TYPE_CHECKING:
    import requests

    from ...utils.pagination.retomada import Retomada
    from .base import EsajSearchScraper
    from .schemas import InputCJSGEsajBase

logger = logging.getLogger("juscraper._esaj.download")

_ESAJ_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "User-Agent": "juscraper/0.1 (https://github.com/jtrecenti/juscraper)",
}

_CHROME_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36"
    ),
}


def citar_pasta(erro: BaseException, pasta: str | Path) -> None:
    """Põe no ``erro`` uma nota com o caminho absoluto de ``pasta``, se a mensagem ainda não o traz."""
    caminho = str(Path(pasta).resolve())
    if caminho not in str(erro):
        erro.add_note(f"Os arquivos baixados ficaram em {caminho}.")


@contextmanager
def pasta_da_chamada(download_path: str, endpoint: str) -> Iterator[Path]:
    """Pasta nova ``<download_path>/<endpoint>/<AAAAMMDDhhmmss>_<sufixo>`` para um download.

    Própria de cada chamada: a do mesmo segundo leria as páginas desta, e o
    ``cjsg``/``cjpg`` que mantém a pasta da leitura que falhou a apagaria com
    a outra. Se o download para depois de gravar alguma página, inclusive
    por ``KeyboardInterrupt``, a pasta fica, e o erro leva o caminho dela
    numa nota: as páginas custaram pedidos ao portal. Sem arquivo (vazia, ou
    só com a pasta de um processo cujo download não chegou a gravar), ela sai.
    """
    raiz = Path(download_path) / endpoint
    raiz.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().astimezone().strftime("%Y%m%d%H%M%S")
    pasta = Path(tempfile.mkdtemp(prefix=f"{timestamp}_", dir=raiz))
    try:
        yield pasta
    except BaseException as erro:
        # ``is_dir``: se a pasta sumiu no meio, o erro do download segue sendo o levantado.
        if pasta.is_dir() and any(item.is_file() for item in pasta.rglob("*")):
            citar_pasta(erro, pasta)
        else:
            shutil.rmtree(pasta, ignore_errors=True)
        raise


def fetch_cjsg_first_page(*, scraper: EsajSearchScraper, body: dict, tipo_decisao: str) -> str:
    """Run ``POST resultadoCompleta + GET pagina=1`` and return the HTML.

    Shared by :func:`download_cjsg_pages` (continues into paginated download)
    and by the ``count_only=True`` short-circuit in
    :meth:`EsajSearchScraper.cjsg` (issue #92), which only needs the
    first-page HTML to extract ``n_results``.

    Side effect: updates ``scraper.session.headers`` with the eSAJ or Chrome
    UA, mirroring :func:`download_cjsg_pages`.

    Args:
        scraper: Raspador eSAJ que provê ``session``, ``_request_with_retry``
            (#203 retry policy), ``BASE_URL``, ``sleep_time`` e ``intervalo_entre_pedidos``
            (o intervalo mínimo entre os pedidos da instância, também entre o
            POST e o GET seguinte) e ``CJSG_CHROME_UA`` (com ``True``, o UA do
            Chrome, do TJSP; senão, o UA do juscraper).
        body: Corpo do ``POST cjsg/resultadoCompleta.do``.
        tipo_decisao: ``"acordao"`` ou ``"monocratica"``.

    Returns:
        First-page HTML as a ``str`` (latin1-decoded).
    """
    base_url = scraper.BASE_URL
    session = scraper.session
    session.headers.update(_CHROME_HEADERS if scraper.CJSG_CHROME_UA else _ESAJ_HEADERS)

    tipo_param = "A" if tipo_decisao == "acordao" else "D"
    link_cjsg = f"{base_url}cjsg/resultadoCompleta.do"
    first_page_url = f"{base_url}cjsg/trocaDePagina.do?tipoDeDecisao={tipo_param}&pagina=1"

    # Body do POST descartado: a resposta é só o "ack" do form submit; o HTML
    # com os resultados vem do GET subsequente em ``trocaDePagina.do?pagina=1``.
    intervalo = scraper.intervalo_entre_pedidos
    with intervalo.pedido(scraper.sleep_time):
        scraper._request_with_retry(  # noqa: SLF001 - API interna do pacote (#201)
            "POST", link_cjsg, data=body, perfil="cjsg", allow_redirects=True,
        )
    with intervalo.pedido(scraper.sleep_time):
        first_resp = scraper._request_with_retry(  # noqa: SLF001 - API interna do pacote (#201)
            "GET",
            first_page_url,
            perfil="cjsg",
            headers={"Accept": "text/html; charset=latin1;", "Referer": link_cjsg},
        )
    first_resp.encoding = "latin1"
    return first_resp.text


def download_cjsg_pages(
    *,
    scraper: EsajSearchScraper,
    inp: InputCJSGEsajBase,
    body: dict,
    download_path: str,
    get_n_pags_callback: Callable[[Tag], int],
) -> str:
    """Faz o fluxo de dois passos do cjsg do eSAJ e grava os HTMLs brutos.

    Args:
        scraper: Raspador eSAJ que provê ``session`` (com adapters já
            montados — TJCE TLS via ``_configure_session``), o método
            ``_request_with_retry`` usado nos GETs paginados (#203),
            ``BASE_URL``, ``sleep_time`` (intervalo mínimo entre pedidos) e
            ``CJSG_CHROME_UA`` (ver :func:`fetch_cjsg_first_page`).
        inp: Filtros validados do cjsg. Dele saem ``tipo_decisao``, repetido
            como ``tipoDeDecisao`` na query de ``trocaDePagina.do``, e as
            páginas pedidas (``paginas_normalizadas``; ``None`` baixa todas).
        body: Corpo do ``POST cjsg/resultadoCompleta.do``, montado de ``inp``
            pelo ``_build_cjsg_body`` do raspador, com
            ``tipoDecisaoSelecionados`` (``A`` ou ``D``).
        download_path: Pasta base; os arquivos vão para
            ``<download_path>/cjsg/<AAAAMMDDhhmmss>_<sufixo>/cjsg_NNNNN.html``.
        get_n_pags_callback: Função que recebe a primeira página já lida
            (``Tag``) e devolve o total de páginas. Pode tirar as linhas da
            sopa (:func:`~juscraper.courts._esaj.parse.contar_pelo_texto`); as
            linhas e chaves da conferência são lidas antes.

    Returns:
        Path to the directory containing the downloaded files.

    Raises:
        PaginaInesperadaError: Quando uma página a gravar não é página de
            resultados (formulário, sessão expirada), vem sem linhas dentro
            do total ou repete os acórdãos de outra. Como a falha HTTP de uma
            página, interrompe o download.
        ValueError: Página seguinte com marcador de erro ou captcha.
    """
    tipo_decisao = inp.tipo_decisao

    logger.info("Submetendo formulário de busca...")
    first_html = fetch_cjsg_first_page(scraper=scraper, body=body, tipo_decisao=tipo_decisao)

    # Uma leitura só da página 1, para a contagem e a conferência. As linhas e
    # as chaves saem antes da contagem, que pode tirar as linhas da sopa.
    primeira = BeautifulSoup(first_html, "html.parser")
    n_itens_1, chaves_1 = cjsg_n_itens(primeira), cjsg_chaves(primeira)
    n_pags = get_n_pags_callback(primeira)

    with pasta_da_chamada(download_path, "cjsg") as path:
        if n_pags == 0:
            _gravar_pagina_cjsg(path, 1, first_html)
            logger.info("Nenhum resultado encontrado para a busca.")
            return str(path)

        # A página 1 vem sempre no primeiro GET, porque dela sai o total, mas só
        # é gravada se foi pedida: o parse lê todos os arquivos do diretório, e
        # ``paginas=[2]`` traria as linhas dela junto. As pedidas além do total
        # vão para o log.
        validas = paginas_no_intervalo(inp.paginas_normalizadas, n_pags, tribunal=scraper.tribunal_name)
        paginas_list = [p for p in validas if p != 1]
        logger.info("Total de páginas: %s. Baixando: %s", n_pags, len(validas))

        # Cada página gravada tem de ser de resultados, com linhas dentro do total
        # e sem repetir outra (``CONTRIBUTING.md`` > **Conferência de cada resposta**).
        # Conferida antes de gravada: a pasta do download que falha fica, e o
        # parse dela não pode ler a página recusada.
        conferencia = ConferenciaDePaginas(scraper.tribunal_name, n_pags=n_pags, itens="acórdãos")
        if 1 in validas:
            if paginas_list:  # Sozinha, a página 1 não tem com quem ser comparada.
                conferencia.conferir(1, n_itens_1, chaves=chaves_1)
            _gravar_pagina_cjsg(path, 1, first_html)
        if not paginas_list:
            return str(path)

        progresso = tqdm(
            paginas_list, desc=f"Baixando CJSG {scraper.tribunal_name}", total=len(validas), initial=int(1 in validas),
        )
        for pag in progresso:
            resp = _pedir_pagina_cjsg(scraper, tipo_decisao, pag)
            soup = BeautifulSoup(resp.text, "html.parser")
            _raise_page_error(soup)
            conferencia.conferir(pag, cjsg_n_itens(soup), chaves=cjsg_chaves(soup), url=resp.url)
            _gravar_pagina_cjsg(path, pag, resp.text)

        return str(path)


def _gravar_pagina_cjsg(pasta: Path, pag: int, html: str) -> None:
    """Grava a página em ``cjsg_NNNNN.html`` por :func:`~juscraper.core.download.gravar_arquivo`.

    Em latin1, como a página chega e como o parse a lê. A queda no meio da
    gravação não deixa página cortada com o nome final.
    """
    gravar_arquivo(html.encode("latin1"), pasta / f"cjsg_{pag:05d}.html")


def baixar_cjsg_na_retomada(
    *, scraper: EsajSearchScraper, inp: InputCJSGEsajBase, body: dict, retomada: Retomada
) -> str:
    """O cjsg com ``retomada``: as páginas pedidas vão pelo laço comum para a pasta, como a tabela do ``cjsg``.

    Abre a busca como :func:`download_cjsg_pages` e passa a página 1 ao laço
    (``pagina_1``), que não a pede de novo; o laço grava cada página em
    Parquet (:func:`~juscraper.utils.pagination.baixar_paginas_pedidas`), e
    não em HTML.

    Returns:
        A pasta da ``retomada``.
    """
    first_html = fetch_cjsg_first_page(scraper=scraper, body=body, tipo_decisao=inp.tipo_decisao)
    # Uma leitura só da página 1 para o total e as páginas, como em ``cjsg_n_pags``:
    # as linhas antes da contagem, que pode tirá-las da sopa.
    primeira = BeautifulSoup(first_html, "html.parser")
    n_linhas = cjsg_n_itens(primeira)
    n_resultados = cjsg_n_results(primeira, tribunal=scraper.tribunal_name)
    n_pags = paginas_da_busca(
        n_resultados, n_linhas, resultados_por_pagina=scraper.CJSG_RESULTADOS_POR_PAGINA, tribunal=scraper.tribunal_name
    )
    baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        lambda pag: _pedir_pagina_cjsg(scraper, inp.tipo_decisao, pag).text,
        Contagem(
            n_pags=n_pags,
            n_resultados=n_resultados,
            resultados_por_pagina=scraper.CJSG_RESULTADOS_POR_PAGINA,
        ),
        tribunal=scraper.tribunal_name,
        ler_parcial=cjsg_ler_paginas,
        sleep_time=scraper.sleep_time,
        pagina_1=first_html,
        intervalo=scraper.intervalo_entre_pedidos,
        itens_da_pagina=itens_da_pagina_esaj(cjsg_n_itens, cjsg_chaves),
        itens="acórdãos",
        retomada=retomada,
    )
    return str(retomada.pasta)


def _pedir_pagina_cjsg(scraper: EsajSearchScraper, tipo_decisao: str, pag: int) -> requests.Response:
    """A página ``pag`` da busca do cjsg já aberta, em latin1 (o mesmo pedido com e sem ``retomada``).

    O pedido sai a ``sleep_time`` ou mais do fim do anterior da instância (``scraper.intervalo_entre_pedidos``).
    """
    with scraper.intervalo_entre_pedidos.pedido(scraper.sleep_time):
        resp = scraper._request_with_retry(  # noqa: SLF001 - API interna do pacote (#201)
            "GET",
            f"{scraper.BASE_URL}cjsg/trocaDePagina.do",
            params={"tipoDeDecisao": "A" if tipo_decisao == "acordao" else "D", "pagina": pag},
            perfil="cjsg",
            headers={
                "Accept": "text/html; charset=latin1;", "Referer": f"{scraper.BASE_URL}cjsg/resultadoCompleta.do",
            },
        )
    resp.encoding = "latin1"
    return resp


def itens_da_pagina_esaj(
    n_itens: Callable[[Tag], int | None], chaves: Callable[[Tag], list[str]]
) -> Callable[[str], tuple[int, list[str]] | None]:
    """O gancho ``itens_da_pagina`` do laço comum para o cjsg e o cjpg do eSAJ, com uma leitura só da página.

    A página de erro ou de captcha levanta (``_raise_page_error``); a que não é
    de resultados dá ``None``, que a conferência do laço recusa.
    """

    def itens(pagina: str) -> tuple[int, list[str]] | None:
        soup = BeautifulSoup(pagina, "html.parser")
        _raise_page_error(soup)
        n = n_itens(soup)
        return None if n is None else (n, chaves(soup))

    return itens


__all__ = ["baixar_cjsg_na_retomada", "download_cjsg_pages", "fetch_cjsg_first_page"]
