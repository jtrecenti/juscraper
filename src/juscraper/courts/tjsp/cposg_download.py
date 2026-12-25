"""Downloads processes from the TJSP Consulta de Processos Originarios do Primeiro Grau (CPOSG)."""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast

import requests

from ...common.cnj import clean_cnj, format_cnj
from ...core.download import gravar_textos
from ...core.html import HtmlElement, css_first, css_select, inner_html, parse_html
from ...core.http import RaspadorHTTP
from .._esaj.falhas_processo import NaRetomada, baixar_processos
from .._esaj.processo import paginas_movimentacoes, processos_da_busca
from .._esaj.tentativas import TIMEOUT as _TIMEOUT
from .._esaj.tentativas import com_novas_tentativas, verificar_bloqueio

if TYPE_CHECKING:
    from ...core.intervalo import IntervaloEntrePedidos


class _RaspadorCposg(RaspadorHTTP, Protocol):
    """Contrato estrutural do raspador do cposg (:class:`~juscraper.courts.tjsp.client.TJSPScraper`)."""

    u_base: str
    session: requests.Session
    sleep_time: float

    @property
    def intervalo_entre_pedidos(self) -> IntervaloEntrePedidos:
        """Relógio que controla a pausa entre pedidos do raspador."""


logger = logging.getLogger('juscraper.cposg_download')

# A página do processo traz o container de movimentações vazio e o link
# "Exibir movimentações"; o JavaScript do eSAJ busca a lista em
# carregarMovimentacoesAjax.do, cinco linhas por página, com a sessão que
# abriu o processo.
_CONTAINER_VAZIO = re.compile(r'<div id="containerMovimentacoesAjax"[^>]*>\s*</div>')
_LINK_EXIBIR = re.compile(r'<div id="divExibirMovimentacoes".*?</div>', re.DOTALL)


def baixar_cposg(
    raspador: _RaspadorCposg,
    id_cnj_list: str | list,
    download_path: str,
    *,
    na_retomada: NaRetomada | None = None,
    baixar_movimentacoes: bool = True,
) -> dict[str, str]:
    """Downloads the HTML of one or more processes from the CPOSG.

    A sessão, a raiz do eSAJ e a pausa são as de ``raspador``. Com
    ``na_retomada``, cada processo vai para a pasta como
    ``na_retomada.tabela_do_processo`` (:func:`~juscraper.courts._esaj.falhas_processo.baixar_processos`).
    Cada processo começa a ``sleep_time`` ou mais do fim do anterior pelo
    ``intervalo_entre_pedidos`` do raspador, que separa também as chamadas
    seguidas. Com ``baixar_movimentacoes=False``, a página fica como a busca a
    traz, sem os pedidos da lista de movimentações.

    Returns:
        ``{CNJ formatado: motivo}`` dos processos que ficaram sem arquivo, no
            vocabulário de :mod:`juscraper.core.failures`. O processo que a
            consulta de 2º grau não mostra ("Não existem informações disponíveis")
            sai ``nao_encontrado``. Vazio quando todos foram baixados. As falhas
            ficam gravadas em ``<download_path>/cposg``, de onde
            ``cposg_parse_manager`` as lê; o ``UserWarning`` delas sai de
            ``TJSPScraper.cposg_download``. O laço, as novas tentativas e o
            motivo de cada falha são os do cpopg (:func:`~juscraper.courts._esaj.falhas_processo.baixar_processos`
            e :func:`~juscraper.courts._esaj.tentativas.com_novas_tentativas`).
    """
    if isinstance(id_cnj_list, str):
        id_cnj_list = [id_cnj_list]
    # A pasta existe mesmo sem processo encontrado: sem ela, cposg_parse_manager
    # leria o download_path inteiro, inclusive os arquivos do cpopg.
    Path(download_path, 'cposg').mkdir(parents=True, exist_ok=True)

    sleep_time = raspador.sleep_time

    def baixar(id_cnj: str) -> bool:
        # Entre um processo e o seguinte, também depois de um erro: o eSAJ bloqueia buscas em sequência rápida.
        with raspador.intervalo_entre_pedidos.pedido(sleep_time):
            return _baixar_um_cposg(
                id_cnj, raspador, download_path, baixar_movimentacoes=baixar_movimentacoes,
            ) is not None

    return baixar_processos(
        id_cnj_list, Path(download_path, 'cposg'), baixar, logger, na_retomada=na_retomada,
    )


def _baixar_um_cposg(
    id_cnj: str, raspador: _RaspadorCposg, download_path: str | Path, *, baixar_movimentacoes: bool,
) -> str | None:
    """Baixa um processo, refazendo a busca na falha passageira; ``None`` quando a consulta não o encontra.

    Cada tentativa refaz a busca, que reabre o processo na sessão; o documento
    que já tem as movimentações não as pede de novo na tentativa seguinte.
    """
    id_clean = clean_cnj(id_cnj)
    session, u_base = raspador.session, raspador.u_base
    get = partial(_get, session)
    url_movimentacoes = f"{u_base}cposg/carregarMovimentacoesAjax.do"
    # Documentos completos de uma tentativa que falhou depois deles.
    concluidos: dict[str, str] = {}

    def baixar() -> dict[str, str] | None:
        # A página inicial garante cookies válidos para a busca.
        session.get(f"{u_base}cposg/open.do?gateway=true", timeout=_TIMEOUT)
        paginas = processos_da_busca(get, f"{u_base}cposg/", format_cnj(id_clean), "TJSP", verificar_bloqueio)
        if paginas is None:
            return None
        for cd, html in paginas:
            if cd not in concluidos:
                concluidos[cd] = (
                    _incluir_movimentacoes(html, cd, get, url_movimentacoes) if baixar_movimentacoes else html
                )
        return {cd: concluidos[cd] for cd, _ in paginas}

    documentos = com_novas_tentativas(baixar, id_clean, raspador.sleep_time, logger)
    if documentos is None:
        return None
    # Os arquivos só são gravados depois do último documento, e juntos: a
    # falha de um incidente, na rede ou no disco, não deixa os outros na
    # pasta, lidos como o processo completo. id_clean vem de clean_cnj (só
    # dígitos), seguro como componente de path.
    path = Path(download_path, 'cposg', id_clean)
    gravar_textos({path / f"{id_clean}_cd_processo_{codigo}.html": html for codigo, html in documentos.items()})
    return str(path)


def _get(session: requests.Session, url: str, **kwargs: Any) -> requests.Response:
    """GET com o timeout do eSAJ; status de erro levanta ``requests.HTTPError``, e a página não vira processo."""
    resposta: requests.Response = session.get(url, timeout=_TIMEOUT, **kwargs)
    resposta.raise_for_status()
    return resposta


def _incluir_movimentacoes(
    html: str, cd_processo: str, get: Callable[..., requests.Response], url_movimentacoes: str,
) -> str:
    """Grava no HTML do processo a lista completa de movimentações.

    O arquivo fica como a página no navegador depois de "Exibir movimentações"
    e de "Mais" até a última página, e o parser lê só o arquivo. Página sem o
    container vazio (formato antigo, com ``tabelaTodasMovimentacoes``) sai
    como veio. ``cd_processo`` é o código já conferido na página
    (``processos_da_busca``). Página de movimentações fora do formato levanta
    ``PaginaInesperadaError`` (``paginas_movimentacoes``): gravada, ela leria
    como processo sem movimentações, ou com a lista cortada.
    """
    if not _CONTAINER_VAZIO.search(html):
        return html
    paginas = paginas_movimentacoes(get, url_movimentacoes, cd_processo, "TJSP")
    # ``paginas_movimentacoes`` confere cada página (a primeira com a tabela,
    # as seguintes com a linha de metadados) antes de entregá-la.
    bloco = parse_html(next(paginas))
    # A conferência da primeira página garante a tabela.
    tabela = cast(HtmlElement, css_first(bloco, 'tbody#tabelaMovimentacoesAjax'))
    for pagina in paginas:
        linhas = parse_html(f"<table><tbody>{pagina}</tbody></table>")
        for linha in css_select(linhas, 'tr.movimentacaoProcesso'):
            tabela.append(linha)
    links_paginacao = css_first(bloco, 'div#divLinksMovimentacoesPaginadas')
    if links_paginacao is not None:
        links_paginacao.drop_tree()
    html = _LINK_EXIBIR.sub('', html, count=1)
    corpo = bloco.find('body')
    conteudo = inner_html(corpo) if corpo is not None else inner_html(bloco)
    return _CONTAINER_VAZIO.sub(
        lambda _: f'<div id="containerMovimentacoesAjax">{conteudo}</div>', html, count=1,
    )
