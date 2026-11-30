"""Downloads processes from the TJSP Consulta de Processos Originarios do Primeiro Grau (CPOSG)."""
import logging
import re
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any, cast

import requests
from bs4 import BeautifulSoup, Tag
from tqdm import tqdm

from ...core.failures import MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO
from ...utils.cnj import clean_cnj, format_cnj
from .._esaj.prazos import TIMEOUT as _TIMEOUT
from .._esaj.processo import paginas_movimentacoes, processos_da_busca
from ._falhas import chave_do_registro, cnj_invalido, motivo_do_processo, registrar_falhas

logger = logging.getLogger('juscraper.cposg_download')

# A página do processo traz o container de movimentações vazio e o link
# "Exibir movimentações"; o JavaScript do eSAJ busca a lista em
# carregarMovimentacoesAjax.do, cinco linhas por página, com a sessão que
# abriu o processo.
_CONTAINER_VAZIO = re.compile(r'<div id="containerMovimentacoesAjax"[^>]*>\s*</div>')
_LINK_EXIBIR = re.compile(r'<div id="divExibirMovimentacoes".*?</div>', re.DOTALL)


def cposg_download_html(
    id_cnj_list: str | list,
    session: requests.Session,
    u_base: str,
    download_path: str,
    sleep_time: float = 0.5,
) -> dict[str, str]:
    """Downloads the HTML of one or more processes from the CPOSG.

    Returns:
        ``{CNJ formatado: motivo}`` dos processos que ficaram sem arquivo, no
            vocabulário de :mod:`juscraper.core.failures`. O processo que a
            consulta de 2º grau não mostra ("Não existem informações disponíveis")
            sai ``nao_encontrado``. Vazio quando todos foram baixados. As falhas
            ficam gravadas em ``<download_path>/cposg``, de onde
            ``cposg_parse_manager`` as lê; o ``UserWarning`` delas sai de
            ``TJSPScraper.cposg_download``.
    """
    if isinstance(id_cnj_list, str):
        id_cnj_list = [id_cnj_list]
    # A pasta existe mesmo sem processo encontrado: sem ela, cposg_parse_manager
    # leria o download_path inteiro, inclusive os arquivos do cpopg.
    Path(download_path, 'cposg').mkdir(parents=True, exist_ok=True)
    falhas: dict[str, str] = {}
    for id_cnj in tqdm(id_cnj_list, desc="Baixando processos"):
        # Entrada que não é texto vira chave ``str``, como no registro que o parse lê.
        cnj = chave_do_registro(id_cnj)
        if cnj_invalido(id_cnj):
            falhas[cnj] = MOTIVO_ENTRADA_INVALIDA
            continue
        # PaginaInesperadaError herda de ValueError: o processo sai como falha
        # resposta_inesperada, sem arquivo.
        try:
            if _cposg_download_html_single(id_cnj, session, u_base, download_path) is None:
                falhas[cnj] = MOTIVO_NAO_ENCONTRADO
        except (OSError, UnicodeDecodeError, ValueError, AttributeError,
                RuntimeError, requests.RequestException) as e:
            logger.error("Erro ao baixar o processo %s: %s", id_cnj, e)  # noqa: TRY400 - falha por item, sem traceback
            falhas[cnj] = motivo_do_processo(e)
        # Também depois de um erro: o eSAJ bloqueia buscas em sequência rápida.
        time.sleep(sleep_time)
    registrar_falhas(Path(download_path, 'cposg'), id_cnj_list, falhas)
    return falhas


def _cposg_download_html_single(
    id_cnj: str, session: requests.Session, u_base: str, download_path: str | Path,
) -> str | None:
    id_clean = clean_cnj(id_cnj)
    id_format = format_cnj(id_clean)
    # A página inicial garante cookies válidos para a busca.
    session.get(f"{u_base}cposg/open.do?gateway=true", timeout=_TIMEOUT)
    get = partial(_get, session)
    paginas = processos_da_busca(get, f"{u_base}cposg/", id_format, "TJSP")
    if paginas is None:
        return None
    url_movimentacoes = f"{u_base}cposg/carregarMovimentacoesAjax.do"
    documentos = {cd: _incluir_movimentacoes(html, cd, get, url_movimentacoes) for cd, html in paginas}
    # Os arquivos só são gravados depois do último documento: a falha de um
    # incidente não deixa os outros na pasta, lidos como o processo completo.
    # id_clean vem de clean_cnj (so digitos), seguro como componente de path.
    path = Path(download_path, 'cposg', id_clean)
    path.mkdir(parents=True, exist_ok=True)
    for codigo, html in documentos.items():
        (path / f"{id_clean}_cd_processo_{codigo}.html").write_text(html, encoding='utf-8')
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
    bloco = BeautifulSoup(next(paginas), 'html.parser')
    # A conferência da primeira página garante a tabela.
    tabela = cast(Tag, bloco.find('tbody', id='tabelaMovimentacoesAjax'))
    for pagina in paginas:
        linhas = BeautifulSoup(f"<table><tbody>{pagina}</tbody></table>", 'html.parser')
        tabela.extend(linhas.find_all('tr', class_='movimentacaoProcesso'))
    links_paginacao = bloco.find('div', id='divLinksMovimentacoesPaginadas')
    if links_paginacao is not None:
        links_paginacao.decompose()
    html = _LINK_EXIBIR.sub('', html, count=1)
    return _CONTAINER_VAZIO.sub(
        lambda _: f'<div id="containerMovimentacoesAjax">{bloco}</div>', html, count=1,
    )
