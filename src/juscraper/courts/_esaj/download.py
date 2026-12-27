"""Busca do cjsg do eSAJ. O POST abre a busca e os GETs trazem as páginas em latin1.

A página 1 dá a contagem para ``count_only``, para o download em HTML e
para a retomada. Todos os pedidos passam pela política HTTP do raspador.
"""
from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from datetime import datetime
from functools import cache, partial
from importlib import import_module
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Protocol

from ...core.download import gravar_arquivo
from ...core.html import HtmlElement, parse_html
from ...core.http import RaspadorHTTP, requisitar_pelo_raspador
from ...utils.pagination import (
    ConferenciaDePaginas,
    baixar_paginas_pedidas,
    paginas_no_intervalo,
    paginas_restantes,
)
from ...utils.pagination.laco import OpcoesDoLaco
from .parse import (
    _raise_page_error,
    cjsg_chaves,
    cjsg_contagem,
    cjsg_ler_paginas,
    cjsg_n_itens,
)

if TYPE_CHECKING:
    import requests

    from ...core.intervalo import IntervaloEntrePedidos
    from ...utils.pagination.retomada import Retomada
    from .schemas import InputCJSGEsajBase

    HEADERS_DO_ESAJ: Mapping[str, str]


class RaspadorDaBusca(RaspadorHTTP, Protocol):
    """Contrato estrutural do raspador das buscas do eSAJ (:class:`~juscraper.courts._esaj.base.EsajSearchScraper`)."""

    BASE_URL: str
    CJSG_RESULTADOS_POR_PAGINA: int
    session: requests.Session
    tribunal_name: str
    sleep_time: float

    @property
    def download_path(self) -> str:
        """Pasta padrão dos arquivos baixados."""

    @property
    def intervalo_entre_pedidos(self) -> IntervaloEntrePedidos:
        """Relógio que controla a pausa entre pedidos do raspador."""


HEADERS_ESAJ_SEM_UA: Mapping[str, str] = MappingProxyType({
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
})


@cache
def _headers_do_esaj() -> Mapping[str, str]:
    """Os headers de todo pedido do raspador ao eSAJ (``headers_por_perfil`` de ``EsajSearchScraper``)."""
    ua: str = import_module("juscraper.core.http").USER_AGENT_DO_JUSCRAPER
    return MappingProxyType({**HEADERS_ESAJ_SEM_UA, "User-Agent": ua})


if not TYPE_CHECKING:

    def __getattr__(nome: str) -> object:
        """Adia ``HEADERS_DO_ESAJ`` para não ler ``importlib.metadata`` na criação do raspador."""
        if nome == "HEADERS_DO_ESAJ":
            valor = _headers_do_esaj()
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")


def citar_pasta(erro: BaseException, pasta: str | Path) -> None:
    """Põe no ``erro`` uma nota com o caminho absoluto de ``pasta``, se a mensagem ainda não o traz."""
    caminho = str(Path(pasta).resolve())
    if caminho not in str(erro):
        erro.add_note(f"Os arquivos baixados ficaram em {caminho}.")


@contextmanager
def pasta_da_chamada(download_path: str, endpoint: str) -> Generator[Path, None, None]:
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


def fetch_cjsg_first_page(*, scraper: RaspadorDaBusca, body: dict, tipo_decisao: str) -> str:
    """Abre a busca pelo POST e lê a primeira página, também usada na contagem sem download."""
    link_cjsg = f"{scraper.BASE_URL}cjsg/resultadoCompleta.do"
    intervalo = scraper.intervalo_entre_pedidos
    with intervalo.pedido(scraper.sleep_time):
        requisitar_pelo_raspador(scraper)(
            "POST", link_cjsg, data=body, perfil="cjsg", allow_redirects=True
        )
    return _pedir_pagina_cjsg(scraper, tipo_decisao, 1).text


def download_cjsg_pages(
    *,
    scraper: RaspadorDaBusca,
    inp: InputCJSGEsajBase,
    body: dict,
    diretorio: str | Path | None,
    retomada: Retomada | None,
) -> str:
    """Abre a busca uma vez e grava as páginas pedidas em HTML ou as tabelas na retomada."""
    sigla = scraper.tribunal_name
    paginas = inp.paginas_normalizadas
    html = fetch_cjsg_first_page(scraper=scraper, body=body, tipo_decisao=inp.tipo_decisao)
    doc = parse_html(html)
    chaves = cjsg_chaves(doc)  # antes da contagem, que pode tirar as linhas da árvore
    contagem = cjsg_contagem(doc, resultados_por_pagina=scraper.CJSG_RESULTADOS_POR_PAGINA, tribunal=sigla)
    n_pags = contagem.n_pags
    pedir = partial(_pedir_pagina_cjsg, scraper, inp.tipo_decisao)
    ler_itens = itens_da_pagina_esaj(cjsg_n_itens, cjsg_chaves)
    if retomada is not None:
        baixar_paginas_pedidas(
            paginas, lambda pag: pedir(pag).text,
            contagem,
            OpcoesDoLaco(
                tribunal=sigla,
                ler_parcial=cjsg_ler_paginas,
                sleep_time=scraper.sleep_time,
                pagina_1=html,
                intervalo=scraper.intervalo_entre_pedidos,
                itens_da_pagina=ler_itens,
                itens="acórdãos",
                retomada=retomada,
            )
        )
        return str(retomada.pasta)

    with pasta_da_chamada(str(diretorio or scraper.download_path), "cjsg") as pasta:
        validas = paginas_no_intervalo(paginas, n_pags, tribunal=sigla)
        conferencia = ConferenciaDePaginas(sigla, n_pags=n_pags, itens="acórdãos")
        gravar = partial(_gravar_pagina_cjsg, pasta)
        if not n_pags or 1 in validas:
            # Mesmo sem resultados, o HTML da busca vazia fica na pasta.
            conferencia.registrar(1, chaves)
            gravar(1, html)

        for pag in paginas_restantes(validas, 1, descricao=f"Baixando CJSG {sigla}"):
            resposta = pedir(pag)
            texto = resposta.text
            conferencia.conferir_itens(pag, ler_itens(texto), url=resposta.url)
            gravar(pag, texto)
        return str(pasta)


def _gravar_pagina_cjsg(pasta: Path, pag: int, html: str) -> None:
    """Grava a página em ``cjsg_NNNNN.html`` por :func:`~juscraper.core.download.gravar_arquivo`.

    Em latin1, como a página chega e como o parse a lê. A queda no meio da
    gravação não deixa página cortada com o nome final.
    """
    gravar_arquivo(html.encode("latin1"), pasta / f"cjsg_{pag:05d}.html")


def _pedir_pagina_cjsg(scraper: RaspadorDaBusca, tipo_decisao: str, pag: int) -> requests.Response:
    """A página ``pag`` da busca do cjsg já aberta, em latin1 (o mesmo pedido com e sem ``retomada``).

    O pedido sai a ``sleep_time`` ou mais do fim do anterior da instância (``scraper.intervalo_entre_pedidos``).
    """
    with scraper.intervalo_entre_pedidos.pedido(scraper.sleep_time):
        resp = requisitar_pelo_raspador(scraper)(
            "GET",
            f"{scraper.BASE_URL}cjsg/trocaDePagina.do",
            params={"tipoDeDecisao": "A" if tipo_decisao == "acordao" else "D", "pagina": pag},
            perfil="cjsg",
            headers={
                "Accept": "text/html; charset=latin1;",
                "Referer": f"{scraper.BASE_URL}cjsg/resultadoCompleta.do",
            },
        )
    resp.encoding = "latin1"
    return resp


def itens_da_pagina_esaj(
    n_itens: Callable[[HtmlElement], int | None], chaves: Callable[[HtmlElement], list[str]]
) -> Callable[[str | HtmlElement], tuple[int, list[str]] | None]:
    """O gancho ``itens_da_pagina`` do laço comum para o cjsg e o cjpg do eSAJ, com uma leitura só da página.

    A página de erro ou de captcha levanta (``_raise_page_error``); a que não é
    de resultados dá ``None``, que a conferência do laço recusa.
    """

    def itens(pagina: str | HtmlElement) -> tuple[int, list[str]] | None:
        soup = parse_html(pagina)
        _raise_page_error(soup)
        n = n_itens(soup)
        return None if n is None else (n, chaves(soup))

    return itens


__all__ = ["HEADERS_DO_ESAJ", "download_cjsg_pages", "fetch_cjsg_first_page"]
