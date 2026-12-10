"""Downloads of processes from the TJSP Consulta de Processos Originarios do Primeiro Grau (CPOPG)."""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from ...core.download import baixar_pdf, erro_de_gravacao, gravar_textos, pdf_ja_baixado
from ...core.exceptions import PaginaInesperadaError
from ...core.failures import (
    EXCECOES_DE_FALHA_POR_LINHA,
    MOTIVOS_DEFINITIVOS,
    avisar_falhas,
    motivo_falha_ou_inesperada,
)
from ...core.intervalo import IntervaloEntrePedidos
from ...utils import safe_path_component
from ...utils.cnj import clean_cnj, format_cnj, split_cnj
from ...utils.pagination import PaginaEsperada, exigir_pagina
from .._esaj.pasta import DocumentoIndisponivelError, documentos_vinculados, pdf_pela_pasta
from .._esaj.prazos import TIMEOUT as _TIMEOUT
from .._esaj.processo import (
    MarcacaoInesperadaError,
    busca_sem_informacoes,
    codigos_dos_links,
    erro_da_busca,
    listagem_de_processos,
    pagina_do_processo,
    problema_da_busca,
)
from ._falhas import TabelaDoProcesso, baixar_processos
from ._tentativas import com_novas_tentativas, verificar_bloqueio

if TYPE_CHECKING:
    from ...utils.pagination.retomada import Retomada

logger = logging.getLogger('juscraper.cpopg_download')

_ETAPA_DA_BUSCA = "cpopg search.do"


class _ProcessoNaoEncontradoError(LookupError):
    """A busca respondeu "Não existem informações disponíveis" para o CNJ."""


# A página do processo traz o bloco de movimentações vazio e um botão "Exibir
# movimentações"; o JavaScript do eSAJ busca a lista em
# carregarMovimentacoesAjax.do, cinco linhas por página, e segue o cursor de
# cada página até a última. O fragmento só sai com a sessão que abriu o
# processo: sem ela, o eSAJ devolve a div mensagemErroMovimentacoes.
_ROTA_MOVIMENTACOES = "cpopg/carregarMovimentacoesAjax.do"
# O PaginaInesperadaError destas conferências é falha passageira
# (_tentativas.falha_passageira): cpopg_download_html_single refaz a busca,
# como na falha de rede.
_PAGINA_DO_PROCESSO = pagina_do_processo("TJSP", "cpopg show.do")
_PRIMEIRA_PAGINA_DE_MOVIMENTACOES = PaginaEsperada(
    "TJSP",
    _ROTA_MOVIMENTACOES,
    re.compile(r"""id=["']tabelaPrimeiraPaginaMovimentacoes["']""").search,
    "a primeira página das movimentações",
    "falta #tabelaPrimeiraPaginaMovimentacoes; gravada, a resposta leria como processo sem movimentações",
)
_CONTAINER_VAZIO = re.compile(r'<div id="containerMovimentacoes">\s*</div>')
_BOTAO_EXIBIR = re.compile(r'<div id="containerExibirMovimentacoes".*?</div>', re.DOTALL)

PASTA_DOCUMENTOS = "documentos"
"""Subpasta do processo onde ``download_pecas`` grava os PDFs."""


def caminho_do_documento(pasta_processo: str | Path, cd_documento: str) -> Path:
    """``<pasta do processo>/documentos/<cdDocumento>.pdf``; o parser e o download usam o mesmo."""
    return Path(pasta_processo) / PASTA_DOCUMENTOS / f"{safe_path_component(cd_documento, field='cdDocumento')}.pdf"


# Todo erro de requests, e não só os de EXCECOES_DE_FALHA_POR_LINHA: um
# TooManyRedirects que subisse de _PecasPublicas.baixar faria o processo
# inteiro falhar, quando o que falhou foi um documento.
_FALHAS_DE_DOCUMENTO: tuple[type[BaseException], ...] = (
    DocumentoIndisponivelError, requests.RequestException, *EXCECOES_DE_FALHA_POR_LINHA,
)


@dataclass
class _PecasPublicas:
    """PDFs dos documentos públicos das movimentações, pedidos na sessão que as listou.

    O eSAJ só libera documento cuja página de movimentações a sessão já
    carregou; por isso :func:`_completar_documento` chama :meth:`baixar`
    logo depois das movimentações de cada processo, antes de abrir o seguinte.
    Falha de um documento não derruba o processo: ela vai para ``falhas``, o
    PDF fica faltando, e o próximo download com ``download_pecas`` no mesmo
    diretório pede de novo só o que falta.

    ``falhas`` guarda o último motivo de cada documento: quando outro erro faz
    o processo ser refeito, o documento que falhou é pedido de novo e não deve
    sair duas vezes no aviso, nem sair nele se desta vez foi gravado.
    ``passageiras`` guarda, por processo, o motivo da primeira peça que falhou
    por motivo passageiro na última vez que ele foi baixado: é o que faz a
    retomada pedir o processo de novo (:func:`~._falhas.baixar_processos`); a
    peça de falha definitiva fica.

    ``pasta``, quando dada, é a base dos PDFs (``<pasta>/cpopg/<cnj>/documentos``)
    no lugar da pasta do HTML: a retomada baixa cada processo numa pasta
    temporária e grava os PDFs direto no destino, onde o PDF já baixado numa
    sessão anterior não é pedido de novo.

    Cada pedido de documento sai a ``sleep_time`` ou mais do fim do anterior
    (``intervalo``, o do lote em :func:`cpopg_download_html`); o primeiro de
    um processo, do fim das movimentações.
    """

    sleep_time: float
    falhas: dict[str, str] = field(default_factory=dict)
    pasta: str | Path | None = None
    passageiras: dict[str, str] = field(default_factory=dict)
    intervalo: IntervaloEntrePedidos = field(default_factory=IntervaloEntrePedidos)

    def baixar(
        self, html: str, sessao: requests.Session, url_base: str, pasta_processo: str | Path, id_limpo: str,
    ) -> None:
        """Grava em ``pasta_processo`` (ou na de :attr:`pasta`) o PDF de cada documento público de ``html``."""
        if self.pasta is not None:
            pasta_processo = Path(self.pasta, "cpopg", id_limpo)
        self.intervalo.marcar_pedido()  # as movimentações em ``html``, que acabaram de chegar

        def get(url: str) -> requests.Response:
            with self.intervalo.pedido(self.sleep_time):
                resposta = sessao.get(url, timeout=_TIMEOUT)
            resposta.raise_for_status()
            return resposta

        self.passageiras.pop(id_limpo, None)
        for documento in documentos_vinculados(html):
            destino = caminho_do_documento(pasta_processo, documento.cd_documento)
            if not documento.publico:
                continue
            chave = f"{id_limpo}/{documento.cd_documento}"
            pedir = partial(pdf_pela_pasta, get, f"{url_base}{documento.url}", url_base, documento.cd_documento)
            try:
                baixar_pdf(destino, pedir)
            except _FALHAS_DE_DOCUMENTO as erro:
                logger.warning("Processo %s, documento %s: %s", id_limpo, documento.cd_documento, erro)
                self.falhas[chave] = motivo = motivo_falha_ou_inesperada(erro)
                if motivo not in MOTIVOS_DEFINITIVOS:
                    self.passageiras.setdefault(id_limpo, motivo)
                continue
            self.falhas.pop(chave, None)


def cpopg_download_html(  # noqa: PLR0913 - os testes de caracterização injetam sessão e extrator de links (Mock), sem raspador
    id_cnj_list: list,
    session: requests.Session,
    u_base: str,
    download_path: str,
    sleep_time: float = 0.5,
    get_links_callback: Callable[[BeautifulSoup], list[str]] | None = None,
    *,
    baixar_movimentacoes: bool = True,
    download_pecas: bool = False,
    retomada: Retomada | None = None,
    tabela_do_processo: TabelaDoProcesso | None = None,
    pasta_pecas: str | Path | None = None,
    intervalo: IntervaloEntrePedidos | None = None,
) -> dict[str, str]:
    """Baixa em HTML os processos da Consulta de Processos de Primeiro Grau (CPOPG) do TJSP.

    Args:
        id_cnj_list: Números CNJ dos processos.
        session: Sessão ``requests.Session`` autenticada.
        u_base: URL base do eSAJ.
        download_path: Pasta base onde os arquivos são gravados.
        sleep_time: Pausa, em segundos, entre tentativas, e intervalo mínimo
            entre o fim de um processo e o começo do seguinte e entre os
            pedidos de documento.
        get_links_callback: Função que extrai os links da busca já parseada.
            Default ``None``, que usa :func:`links_da_busca`.
        baixar_movimentacoes: Com ``False``, não pede as movimentações.
        download_pecas: Com ``True``, grava também o PDF de cada documento público das movimentações.
        retomada: A pasta da coleta retomável; com ela, cada processo vai para
            a pasta como ``tabela_do_processo`` (:func:`~._falhas.baixar_processos`).
        tabela_do_processo: As tabelas de um processo, obrigatória com ``retomada``.
        pasta_pecas: Base dos PDFs de ``download_pecas``, no lugar de
            ``download_path`` (:class:`_PecasPublicas`). Com ``retomada``, a
            peça que falhou por motivo passageiro faz a pasta pedir o processo
            de novo.
        intervalo: O intervalo que separa os processos e os documentos; o
            raspador passa o da instância, que separa também as chamadas
            seguidas. ``None``, um novo, e o primeiro processo não espera.

    Returns:
        ``{CNJ formatado: motivo}`` dos processos que ficaram sem arquivo, no
            vocabulário de :mod:`juscraper.core.failures`; o número que a busca
            diz não ter sai ``nao_encontrado``, e o que não tem 20 dígitos,
            ``entrada_invalida``. Vazio quando todos foram baixados. As falhas
            ficam gravadas em ``<download_path>/cpopg``, de onde
            ``cpopg_parse_manager`` as lê; o ``UserWarning`` delas sai de
            ``TJSPScraper.cpopg_download``. O laço e o motivo de cada falha
            são os do cposg (:func:`~._falhas.baixar_processos`).
    """
    intervalo = intervalo or IntervaloEntrePedidos()
    pecas = _PecasPublicas(sleep_time, pasta=pasta_pecas, intervalo=intervalo) if download_pecas else None

    def baixar(id_cnj: str) -> bool:
        try:
            cpopg_download_html_single(
                id_cnj, session, u_base, download_path, sleep_time, get_links_callback,
                baixar_movimentacoes=baixar_movimentacoes, pecas=pecas, intervalo=intervalo,
            )
        except _ProcessoNaoEncontradoError:
            return False
        return True

    try:
        return baixar_processos(
            id_cnj_list, Path(download_path, 'cpopg'), baixar, logger,
            retomada=retomada, tabela_do_processo=tabela_do_processo,
            motivo_das_pecas=None if pecas is None else pecas.passageiras.get,
        )
    finally:
        # Também quando um erro do raspador encerra o lote: a falha do
        # documento não fica registrada em outro lugar.
        if pecas is not None:
            avisar_falhas(
                [f"{chave}: {motivo}" for chave, motivo in pecas.falhas.items()],
                "TJSPScraper.cpopg_download",
                "download(s) de documento público",
            )


def cpopg_download_html_single(  # noqa: PLR0913 - os testes de caracterização injetam sessão e extrator de links (Mock), sem raspador
    id_cnj: str,
    session: requests.Session,
    u_base: str,
    download_path: str,
    sleep_time: float = 0.5,
    get_links_callback: Callable[[BeautifulSoup], list[str]] | None = None,
    *,
    baixar_movimentacoes: bool = True,
    pecas: _PecasPublicas | None = None,
    intervalo: IntervaloEntrePedidos | None = None,
) -> str:
    """Baixa em HTML um processo da Consulta de Processos de Primeiro Grau (CPOPG) do TJSP.

    Refaz a busca só na falha passageira, como o cposg
    (:func:`~._tentativas.com_novas_tentativas`); as demais saem na primeira
    tentativa. O documento já baixado, com as movimentações e os PDFs, não é
    pedido de novo na tentativa seguinte.

    Args:
        id_cnj: Número CNJ do processo.
        session: Sessão ``requests.Session`` autenticada.
        u_base: URL base do eSAJ.
        download_path: Pasta base onde os arquivos são gravados.
        sleep_time: Pausa, em segundos, entre tentativas, e intervalo mínimo
            do fim do processo anterior (``intervalo``) ao começo deste.
        get_links_callback: Função que extrai os links da busca já parseada.
            Default ``None``, que usa :func:`links_da_busca`.
        baixar_movimentacoes: Com ``False``, não pede as movimentações.
        pecas: Um ``_PecasPublicas``, quando os documentos públicos também são pedidos.
        intervalo: O intervalo do lote; ``None``, um novo, e o processo não espera.

    Returns:
        Pasta onde os arquivos do processo foram gravados.
    """
    id_clean = clean_cnj(id_cnj)
    path = f"{download_path}/cpopg/{id_clean}"
    logger.info("Salvando em %s", path)
    try:
        Path(path).mkdir(parents=True, exist_ok=True)
    except OSError as erro:
        raise erro_de_gravacao(erro) from erro
    if _ja_baixado(path, baixar_movimentacoes=baixar_movimentacoes, download_pecas=pecas is not None):
        logger.info("O processo %s ja foi baixado.", id_clean)
        return path
    extrair_links = get_links_callback or links_da_busca
    # Documentos completos de uma tentativa que falhou depois deles.
    concluidos: dict[str, str] = {}

    def baixar() -> dict[str, str]:
        busca = _buscar(session, u_base, id_clean)
        soup = BeautifulSoup(busca.text, 'html.parser')
        links, codigos_processo = _ler_busca(soup, busca, id_clean, extrair_links)
        return _baixar_documentos(
            busca, soup, links, codigos_processo, session, u_base, path, id_clean,
            baixar_movimentacoes=baixar_movimentacoes, pecas=pecas, concluidos=concluidos,
        )

    with (intervalo or IntervaloEntrePedidos()).pedido(sleep_time):
        documentos = com_novas_tentativas(baixar, id_clean, sleep_time, logger)
    _gravar_documentos(documentos, path, id_clean)
    return path


def links_da_busca(bsoup: BeautifulSoup) -> list[str]:
    """Links de ``show.do`` da busca do cpopg já parseada: os da listagem ou o do processo aberto."""
    lista = listagem_de_processos(bsoup)
    links: list[str] = []
    if lista is None:
        id_tag = bsoup.find('form', {'id': 'popupSenha'})
        if id_tag is None:
            return links
        href = id_tag.get('action')
        if href is not None and 'show.do' in str(href):
            links.append(str(href))
    else:
        # A listagem também traz âncoras de interface, como o colapso
        # "Incidentes e recursos" (href="#"); só os links para show.do
        # são processos.
        links.extend(
            str(a['href']) for a in lista.find_all('a', href=True)
            if 'show.do' in str(a['href'])
        )
    return links


def _buscar(sessao: requests.Session, url_base: str, id_limpo: str) -> requests.Response:
    """A busca do CNJ no ``search.do``; status de erro e bloqueio por consultas simultâneas levantam."""
    partes = split_cnj(id_limpo)
    resposta = sessao.get(f"{url_base}cpopg/search.do", params={
        'conversationId': '',
        'cbPesquisa': 'NUMPROC',
        'numeroDigitoAnoUnificado': f"{partes['num']}-{partes['dv']}.{partes['ano']}",
        'foroNumeroUnificado': partes['orgao'],
        'dadosConsulta.valorConsultaNuUnificado': format_cnj(id_limpo),
        'dadosConsulta.valorConsulta': '',
        'dadosConsulta.tipoNuProcesso': 'UNIFICADO'
    }, timeout=_TIMEOUT)
    resposta.raise_for_status()
    verificar_bloqueio(resposta.text)
    return resposta


def _ler_busca(
    soup: BeautifulSoup,
    busca: requests.Response,
    id_limpo: str,
    get_links_callback: Callable[[BeautifulSoup], list[str]],
) -> tuple[list[str], list[str]]:
    """Links e códigos dos processos que a busca devolveu.

    Levanta ``_ProcessoNaoEncontradoError`` para a busca sem informações e
    ``PaginaInesperadaError`` para a página que não é a listagem nem a do
    processo (a página de erro do eSAJ com HTTP 200, que costuma passar ao
    refazer a busca). Na página certa, a marcação que o código não lê (busca
    sem links, link sem código, como no cposg) levanta
    :class:`~juscraper.courts._esaj.processo.MarcacaoInesperadaError`, e o
    código impróprio para nome de arquivo, ``ValueError``; nenhum dos dois
    repete a busca.
    """
    if busca_sem_informacoes(soup):
        raise _ProcessoNaoEncontradoError(id_limpo)
    if listagem_de_processos(soup) is None and not _PAGINA_DO_PROCESSO.reconhece(busca.text):
        problema = problema_da_busca(soup, id_limpo, _PAGINA_DO_PROCESSO)
        raise erro_da_busca("TJSP", _ETAPA_DA_BUSCA, problema, busca.url)
    links = get_links_callback(soup)
    if not links:
        problema = f"nenhum link de processo encontrado na busca de {id_limpo}"
        raise erro_da_busca("TJSP", _ETAPA_DA_BUSCA, problema, busca.url, MarcacaoInesperadaError)
    codigos = codigos_dos_links(links, id_limpo, "TJSP", _ETAPA_DA_BUSCA, busca.url)
    return links, [safe_path_component(codigo, field="processo.codigo") for codigo in codigos]


def _ja_baixado(path: str, *, baixar_movimentacoes: bool, download_pecas: bool) -> bool:
    """Indica se a pasta do processo já tem o download completo; ver :func:`_incompleto`."""
    # Os documentos de um processo são gravados juntos no fim
    # (_gravar_documentos), então um .html na pasta indica o processo
    # inteiro. O de 0 byte vem de versão que gravava antes de ler a resposta.
    salvos = [
        file for file in Path(path).iterdir() if file.name.endswith('.html') and file.stat().st_size > 0
    ]
    return bool(salvos) and not _incompleto(
        salvos, baixar_movimentacoes=baixar_movimentacoes, download_pecas=download_pecas,
    )


def _baixar_documentos(  # noqa: PLR0913 - a busca lida, a sessão, a pasta e o estado da tentativa
    resposta: requests.Response,
    soup: BeautifulSoup,
    links: list[str],
    codigos_processo: list[str],
    sessao: requests.Session,
    url_base: str,
    caminho: str,
    id_limpo: str,
    *,
    baixar_movimentacoes: bool,
    pecas: _PecasPublicas | None,
    concluidos: dict[str, str],
) -> dict[str, str]:
    """``{código: html}`` da busca que abriu o processo ou de cada ``show.do`` listado.

    Cada documento completo (com as movimentações e, com ``pecas``, os PDFs)
    entra em ``concluidos``, que sobrevive à tentativa: o documento que já
    está lá não é pedido de novo. Os documentos ficam em memória até o último
    ser baixado; quem chama os grava com :func:`_gravar_documentos`.
    """
    # Uma lista com um único processo (e o colapso "Incidentes e recursos")
    # não é a página dele: o show.do ainda precisa ser pedido.
    busca_e_o_processo = len(links) == 1 and listagem_de_processos(soup) is None
    for link, codigo in zip(links, codigos_processo, strict=True):
        if codigo in concluidos:
            continue
        if busca_e_o_processo:
            html = exigir_pagina(resposta.text, _PAGINA_DO_PROCESSO, url=resposta.url)
        else:
            html = _show_do(sessao, urljoin(url_base, link), id_limpo, codigo)
        # As movimentações de cada documento saem logo depois do show.do
        # dele, enquanto a sessão está nesse processo.
        concluidos[codigo] = _completar_documento(
            html, sessao, url_base, codigo, caminho, id_limpo, baixar_movimentacoes=baixar_movimentacoes, pecas=pecas,
        )
    return {codigo: concluidos[codigo] for codigo in codigos_processo}


def _show_do(sessao: requests.Session, url: str, id_limpo: str, codigo: str) -> str:
    """A página de um processo da listagem, conferida; status diferente de 200 levanta ``HTTPError``."""
    # urljoin junta base e href com barra simples; "//cpopg/show.do" dá 404.
    resposta = sessao.get(url, timeout=_TIMEOUT)
    if resposta.status_code != 200:
        raise requests.HTTPError(
            f"A consulta ao site falhou. Processo: {id_limpo}; código: {codigo}; "
            f"status code {resposta.status_code}.",
            response=resposta,
        )
    return exigir_pagina(resposta.text, _PAGINA_DO_PROCESSO, url=resposta.url)


def _gravar_documentos(documentos: dict[str, str], caminho: str, id_limpo: str) -> None:
    """Grava os documentos do processo juntos (:func:`~juscraper.core.download.gravar_textos`).

    Uma falha no meio não deixa na pasta parte dos documentos, nem um
    ``.html`` vazio, e o teste de "já baixado" em
    :func:`cpopg_download_html_single` continua valendo (#455). O erro de
    disco sai ``ErroDeGravacaoError`` (``erro_de_gravacao``).
    """
    # O temporário (``<nome>.html.tmp``) que uma queda deixa não entra no glob do parse (``*.html``).
    destinos = {Path(caminho) / f"{id_limpo}_{codigo}.html": html for codigo, html in documentos.items()}
    logger.info("Salvando em %s", ", ".join(map(str, destinos)))
    gravar_textos(destinos)


def _completar_documento(  # noqa: PLR0913 - sessão, URL e pasta do processo e as opções do download
    html: str,
    sessao: requests.Session,
    url_base: str,
    codigo_processo: str,
    caminho: str,
    id_limpo: str,
    *,
    baixar_movimentacoes: bool,
    pecas: _PecasPublicas | None,
) -> str:
    """Movimentações do documento e, com ``pecas``, os PDFs delas, antes do show.do seguinte.

    Os PDFs saem na sessão que acabou de listar as movimentações: ver :class:`_PecasPublicas`.
    """
    html = _incluir_movimentacoes(
        html, sessao, url_base, codigo_processo, baixar_movimentacoes=baixar_movimentacoes,
    )
    if pecas is not None:
        pecas.baixar(html, sessao, url_base, caminho, id_limpo)
    return html


def _incompleto(salvos: list[Path], *, baixar_movimentacoes: bool, download_pecas: bool) -> bool:
    """Processo salvo que o pedido atual manda baixar de novo.

    Falta o que foi pedido: as movimentações, ou o PDF de algum documento
    público (um que falhou antes, ou um download anterior sem ``download_pecas``).
    """
    if baixar_movimentacoes and any(map(_sem_movimentacoes, salvos)):
        return True
    return download_pecas and any(map(_falta_documento, salvos))


def _falta_documento(arquivo: Path) -> bool:
    """HTML salvo com documento público cujo PDF não está na pasta do processo."""
    return any(
        documento.publico and not pdf_ja_baixado(caminho_do_documento(arquivo.parent, documento.cd_documento))
        for documento in documentos_vinculados(arquivo.read_text(encoding='utf-8'))
    )


def _sem_movimentacoes(arquivo: Path) -> bool:
    """HTML salvo sem as movimentações, com ou sem o botão (baixar_movimentacoes=False o tira)."""
    return _CONTAINER_VAZIO.search(arquivo.read_text(encoding='utf-8')) is not None


def _incluir_movimentacoes(
    html: str, sessao: requests.Session, url_base: str, codigo_processo: str, *, baixar_movimentacoes: bool = True,
) -> str:
    """Grava no HTML do processo a lista completa de movimentações.

    O arquivo fica como a página no navegador depois de "Exibir movimentações"
    e de "Mais" até a última página, e o parser lê só o arquivo. Página sem o
    bloco vazio (formato antigo, com ``tabelaTodasMovimentacoes``) sai como
    veio. Com ``baixar_movimentacoes=False`` sai só o botão: o parser avisa
    quando acha o botão, e quem desligou o download não precisa do aviso. O
    container continua vazio, e ``_sem_movimentacoes`` o reconhece.
    """
    if not _CONTAINER_VAZIO.search(html):
        return html
    if not baixar_movimentacoes:
        return _BOTAO_EXIBIR.sub('', html, count=1)
    primeira = _pagina_movimentacoes(sessao, url_base, codigo_processo, cursor=None)
    bloco = BeautifulSoup(exigir_pagina(primeira, _PRIMEIRA_PAGINA_DE_MOVIMENTACOES), 'html.parser')
    entrada_cursor = bloco.find('input', id='cursorMovimentacoesPaginado')
    if entrada_cursor is not None:
        _anexar_paginas_seguintes(
            bloco, sessao, url_base, codigo_processo, str(entrada_cursor.get('value') or ''),
        )
    paginacao = bloco.find('div', id='divLinkMovimentacoesPaginado')
    if paginacao is not None:
        paginacao.decompose()
    html = _BOTAO_EXIBIR.sub('', html, count=1)
    return _CONTAINER_VAZIO.sub(
        lambda _: f'<div id="containerMovimentacoes">{bloco}</div>', html, count=1,
    )


def _anexar_paginas_seguintes(
    bloco: BeautifulSoup, sessao: requests.Session, url_base: str, codigo_processo: str, cursor: str,
) -> None:
    """Segue o cursor e anexa as linhas de cada página em ``tabelaOutrasPaginasMovimentacoes``.

    Cursor repetido, página sem linhas ou página igual à anterior levantam
    :class:`~juscraper.courts._esaj.processo.MarcacaoInesperadaError`, como
    no cposg: o eSAJ já devolveu a mesma página com um cursor novo a cada
    chamada (#474), e seguir o cursor não terminaria.
    """
    outras_paginas = bloco.find('tbody', id='tabelaOutrasPaginasMovimentacoes')
    vistos: set[str] = set()
    anterior = [str(linha) for linha in bloco.find_all('tr', class_='containerMovimentacao')]
    while cursor:
        if outras_paginas is None or cursor in vistos:
            raise _paginacao_parada(codigo_processo, f"a paginação não avançaria (cursor {cursor!r})")
        vistos.add(cursor)
        pagina = BeautifulSoup(
            f"<table><tbody>{_pagina_movimentacoes(sessao, url_base, codigo_processo, cursor)}</tbody></table>",
            'html.parser',
        )
        linhas = pagina.find_all('tr', class_='containerMovimentacao')
        if not linhas:
            raise _paginacao_parada(codigo_processo, f"página sem linhas no cursor {cursor!r}")
        atual = [str(linha) for linha in linhas]
        if atual == anterior:
            raise _paginacao_parada(codigo_processo, f"o cursor {cursor!r} repetiu a página anterior")
        anterior = atual
        outras_paginas.extend(linhas)
        linha_cursor = pagina.find('tr', id='trCursorMovimentacoes')
        cursor = str(linha_cursor.get('data-cursor') or '') if linha_cursor else ''
    if outras_paginas is not None:
        del outras_paginas['style']


def _paginacao_parada(codigo_processo: str, problema: str) -> MarcacaoInesperadaError:
    return MarcacaoInesperadaError(
        f"Movimentações do processo {codigo_processo}: {problema}.", tribunal="TJSP", etapa=_ROTA_MOVIMENTACOES,
    )


def _pagina_movimentacoes(sessao: requests.Session, url_base: str, codigo_processo: str, cursor: str | None) -> str:
    """Uma página do carregarMovimentacoesAjax.do; ``cursor=None`` pede a primeira."""
    parametros = {'processo.codigo': codigo_processo}
    if cursor:
        parametros['cursor'] = cursor
    resposta = sessao.get(f"{url_base}{_ROTA_MOVIMENTACOES}", params=parametros, timeout=_TIMEOUT)
    if resposta.status_code != 200:
        raise requests.HTTPError(
            f"Movimentações do processo {codigo_processo}: status code {resposta.status_code}.",
            response=resposta,
        )
    if 'mensagemErroMovimentacoes' in resposta.text:
        # Falha passageira: cpopg_download_html_single refaz a busca, que
        # reabre o processo na sessão.
        raise PaginaInesperadaError(
            f"TJSP {_ROTA_MOVIMENTACOES}: o eSAJ recusou as movimentações do processo {codigo_processo}.",
            tribunal="TJSP",
            etapa=_ROTA_MOVIMENTACOES,
            url=resposta.url,
        )
    return resposta.text
