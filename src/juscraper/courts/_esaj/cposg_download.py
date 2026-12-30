"""Baixa os processos da consulta de 2º grau (``cposg``) do eSAJ, pelo número CNJ."""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast

from juscraper.common.sob_demanda import requests

from ...common.cnj import clean_cnj, format_cnj
from ...core.download import gravar_textos
from ...core.html import HtmlElement, css_first, css_select, parse_html
from ...core.http import RaspadorHTTP
from .falhas_processo import NaRetomada, baixar_processos
from .processo import (
    ETAPA_DA_BUSCA,
    LISTA_DO_CPOSG,
    abrir_processo,
    buscar_processos,
    conferir_busca_refeita,
    juntar_no_container,
    paginas_movimentacoes,
    partir_no_container,
)
from .tentativas import PAUSA_NO_PROCESSO, com_novas_tentativas, verificar_bloqueio
from .tentativas import TIMEOUT as _TIMEOUT

if TYPE_CHECKING:
    from ...core.intervalo import IntervaloEntrePedidos


class _RaspadorCposg(RaspadorHTTP, Protocol):
    """Contrato estrutural do raspador do cposg (:class:`~juscraper.courts._esaj.cposg.EsajCposgScraper`)."""

    TRIBUNAL_NAME: str
    session: requests.Session
    sleep_time: float

    @property
    def url_cposg(self) -> str:
        """Raiz das páginas do cposg, terminada em barra."""

    @property
    def intervalo_entre_pedidos(self) -> IntervaloEntrePedidos:
        """Relógio que controla a pausa entre pedidos do raspador."""


logger = logging.getLogger('juscraper.cposg_download')

# A página do processo traz o container de movimentações vazio e o link
# "Exibir movimentações"; o JavaScript do eSAJ busca a lista em
# carregarMovimentacoesAjax.do, cinco linhas por página, com a sessão que
# abriu o processo.
_LINK_EXIBIR = re.compile(r"""<div\b[^>]*\sid=["']divExibirMovimentacoes["'].*?</div>""", re.DOTALL)


def baixar_cposg(
    raspador: _RaspadorCposg,
    id_cnj_list: str | list,
    download_path: str,
    *,
    na_retomada: NaRetomada | None = None,
    baixar_movimentacoes: bool = True,
) -> dict[str, str]:
    """Baixa o HTML de um ou mais processos do cposg.

    A sessão, a raiz da consulta e a pausa são as de ``raspador``. Com
    ``na_retomada``, cada processo vai para a pasta como
    ``na_retomada.tabela_do_processo`` (:func:`~juscraper.courts._esaj.falhas_processo.baixar_processos`).
    Cada pedido, também dentro do mesmo processo, sai a ``sleep_time`` ou mais
    do fim do anterior pelo ``intervalo_entre_pedidos`` do raspador, que separa
    também as chamadas seguidas. Com ``baixar_movimentacoes=False``, a página fica como a busca a
    traz, sem os pedidos da lista de movimentações.

    Returns:
        ``{CNJ formatado: motivo}`` dos processos que ficaram sem arquivo, no
            vocabulário de :mod:`juscraper.core.failures`. O processo que a
            consulta de 2º grau não mostra ("Não existem informações disponíveis")
            sai ``nao_encontrado``. Vazio quando todos foram baixados. As falhas
            ficam gravadas em ``<download_path>/cposg``, de onde
            ``cposg_parse_manager`` as lê; o ``UserWarning`` delas sai de
            ``EsajCposgScraper.cposg_download``. O laço, as novas tentativas e o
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
    """Baixa um processo, refazendo a busca na falha passageira; ``None`` quando a consulta não o encontra."""
    id_clean = clean_cnj(id_cnj)
    concluidos: dict[str, str] = {}
    listados: set[str] = set()
    baixar = partial(
        _completar_documentos, id_clean, raspador, concluidos, listados, baixar_movimentacoes=baixar_movimentacoes,
    )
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


def _completar_documentos(
    id_clean: str,
    raspador: _RaspadorCposg,
    concluidos: dict[str, str],
    listados: set[str],
    *,
    baixar_movimentacoes: bool,
) -> dict[str, str] | None:
    """Uma tentativa: ``{cdProcesso: html}`` do número, com os de ``concluidos`` sem novo pedido.

    Cada documento entra em ``concluidos`` assim que está completo, e fica lá
    se um pedido seguinte falhar. A busca é sempre refeita, porque reabre a
    sessão; o documento sem as movimentações volta a passar pelo ``show.do``,
    que elas exigem na mesma sessão. A busca refeita que não traz um processo
    de ``listados``, os das tentativas anteriores, é falha passageira
    (:func:`~juscraper.courts._esaj.processo.conferir_busca_refeita`).
    """
    # Um processo custa vários pedidos (uma página a cada cinco movimentações): a pausa separa pedidos, não processos.
    pausa = min(raspador.sleep_time, PAUSA_NO_PROCESSO)
    get = raspador.intervalo_entre_pedidos.em_cada(pausa, partial(_get, raspador.session))
    tribunal = raspador.TRIBUNAL_NAME
    processos = buscar_processos(
        get, raspador.url_cposg, format_cnj(id_clean), tribunal, verificar_bloqueio,
    )
    conferir_busca_refeita(listados, processos or (), format_cnj(id_clean), tribunal, ETAPA_DA_BUSCA)
    if processos is None:
        return None
    sem_movimentacoes: dict[str, tuple[str, str]] = {}
    for cd, da_busca in processos.items():
        if cd in concluidos:
            continue
        html = abrir_processo(get, raspador.url_cposg, cd, tribunal) if da_busca is None else da_busca
        # A página que já traz as movimentações (TJAC, TJAM e TJCE) não tem container a preencher.
        if baixar_movimentacoes and (
            partes := partir_no_container(html, LISTA_DO_CPOSG, tribunal, f"cposg do cdProcesso {cd}")
        ) is not None:
            sem_movimentacoes[cd] = partes
        else:
            concluidos[cd] = html
    # Só depois do último show.do: se um deles falha até o fim, nenhuma lista, que pode ter dezenas de
    # páginas, foi pedida à toa. Em troca, a falha dele faz reabrir os processos ainda sem movimentações.
    for cd, partes in sem_movimentacoes.items():
        concluidos[cd] = _incluir_movimentacoes(partes, cd, get, raspador)
    return {cd: concluidos[cd] for cd in processos}


def _get(session: requests.Session, url: str, **kwargs: Any) -> requests.Response:
    """GET com o timeout do eSAJ; status de erro levanta ``requests.HTTPError``, e a página não vira processo."""
    resposta: requests.Response = session.get(url, timeout=_TIMEOUT, **kwargs)
    resposta.raise_for_status()
    return resposta


def _incluir_movimentacoes(
    partes: tuple[str, str], cd_processo: str, get: Callable[..., requests.Response], raspador: _RaspadorCposg,
) -> str:
    """Grava no HTML do processo a lista completa de movimentações.

    O arquivo fica como a página no navegador depois de "Exibir movimentações"
    e de "Mais" até a última página, e o parser lê só o arquivo. ``partes`` é a
    página dividida no container (``partir_no_container``), e ``cd_processo``, o código já conferido nela
    (``buscar_processos`` e ``abrir_processo``). Página de movimentações fora do formato levanta
    ``PaginaInesperadaError`` (``paginas_movimentacoes``): gravada, ela leria
    como processo sem movimentações, ou com a lista cortada.
    """
    paginas = paginas_movimentacoes(
        get, f"{raspador.url_cposg}carregarMovimentacoesAjax.do", cd_processo, raspador.TRIBUNAL_NAME,
    )
    # ``paginas_movimentacoes`` confere cada página (a primeira com a tabela,
    # as seguintes com a linha de metadados) antes de entregá-la.
    bloco = parse_html(next(paginas))
    # A conferência da primeira página garante a tabela.
    tabela = cast(HtmlElement, css_first(bloco, 'tbody#tabelaMovimentacoesAjax'))
    for pagina in paginas:
        linhas = parse_html(f"<table><tbody>{pagina}</tbody></table>")
        for linha in css_select(linhas, LISTA_DO_CPOSG.linha):
            tabela.append(linha)
    links_paginacao = css_first(bloco, 'div#divLinksMovimentacoesPaginadas')
    if links_paginacao is not None:
        links_paginacao.drop_tree()
    return juntar_no_container(partes, bloco, _LINK_EXIBIR)
