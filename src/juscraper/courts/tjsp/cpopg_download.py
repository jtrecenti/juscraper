"""
Downloads of processes from the TJSP Consulta de Processos Originarios do Primeiro Grau (CPOPG).
"""
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm

from ...core.exceptions import PaginaInesperadaError
from ...core.failures import EXCECOES_DE_FALHA_POR_LINHA, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, avisar_falhas
from ...utils import safe_path_component
from ...utils.cnj import clean_cnj, format_cnj, split_cnj
from ...utils.pagination import PaginaEsperada, exigir_pagina
from .._esaj.pasta import DocumentoIndisponivelError, documentos_vinculados, gravar_pdf, pdf_pela_pasta
from .._esaj.prazos import TENTATIVAS as _TENTATIVAS
from .._esaj.prazos import TIMEOUT as _TIMEOUT
from .._esaj.processo import busca_sem_informacoes, codigos_dos_links, listagem_de_processos, pagina_do_processo
from ._falhas import chave_do_registro, cnj_invalido, motivo_do_processo, registrar_falhas

logger = logging.getLogger('juscraper.cpopg_download')


# Aviso que o e-SAJ devolve, no lugar do resultado, quando recebe buscas em
# sequência rápida na mesma sessão. O bloqueio passa em alguns segundos.
_AVISO_CONSULTAS_SIMULTANEAS = "multiplas consultas simult"


class _ConsultaBloqueadaError(RuntimeError):
    """A busca voltou com o aviso de consultas simultâneas do e-SAJ."""


class _ProcessoNaoEncontradoError(LookupError):
    """A busca respondeu "Não existem informações disponíveis" para o CNJ."""


# O que pode passar ao refazer a busca: a falha de transporte, o bloqueio por
# consultas simultâneas (com recuo próprio) e a página fora do formato no
# show.do e nas movimentações (a página de erro do eSAJ com HTTP 200, a
# sessão que perdeu o processo). Erro de parse da busca, de código impróprio
# ou de disco dá o mesmo resultado a cada tentativa e sai na primeira.
_FALHAS_PASSAGEIRAS: tuple[type[Exception], ...] = (
    requests.RequestException, _ConsultaBloqueadaError, PaginaInesperadaError,
)


def _verificar_bloqueio(texto: str) -> None:
    """Levanta :class:`_ConsultaBloqueadaError` se a busca voltou com o aviso de consultas simultâneas."""
    # Sem esta checagem, a página de aviso (que não tem links) faria o
    # processo parecer inexistente.
    if _AVISO_CONSULTAS_SIMULTANEAS in texto.lower():
        raise _ConsultaBloqueadaError(
            "e-SAJ bloqueou a busca por consultas simultâneas; aumente o sleep_time."
        )


# A página do processo traz o bloco de movimentações vazio e um botão "Exibir
# movimentações"; o JavaScript do eSAJ busca a lista em
# carregarMovimentacoesAjax.do, cinco linhas por página, e segue o cursor de
# cada página até a última. O fragmento só sai com a sessão que abriu o
# processo: sem ela, o eSAJ devolve a div mensagemErroMovimentacoes.
_ROTA_MOVIMENTACOES = "cpopg/carregarMovimentacoesAjax.do"
# O PaginaInesperadaError destas conferências entra em _FALHAS_PASSAGEIRAS:
# cpopg_download_html_single refaz a busca, como na falha de rede.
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


def validar_download_pecas(*, baixar_movimentacoes: bool, download_pecas: bool) -> None:
    """Recusa ``download_pecas`` onde não há links de documento para seguir."""
    if not download_pecas:
        return
    if not baixar_movimentacoes:
        raise ValueError(
            "download_pecas=True exige baixar_movimentacoes=True: os documentos vêm das movimentações."
        )


# Todo erro de requests, e não só os de EXCECOES_DE_FALHA_POR_LINHA: um
# TooManyRedirects que subisse de _PecasPublicas.baixar faria o retry de
# cpopg_download_html_single refazer o processo inteiro cinco vezes e o
# perder, quando o que falhou foi um documento.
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
    """

    sleep_time: float
    falhas: dict[str, str] = field(default_factory=dict)

    def baixar(
        self, html: str, sessao: requests.Session, url_base: str, pasta_processo: str | Path, id_limpo: str,
    ) -> None:
        """Grava em ``pasta_processo`` o PDF de cada documento público de ``html`` que ainda não está lá."""
        def get(url: str) -> requests.Response:
            time.sleep(self.sleep_time)
            resposta = sessao.get(url, timeout=_TIMEOUT)
            resposta.raise_for_status()
            return resposta

        for documento in documentos_vinculados(html):
            destino = caminho_do_documento(pasta_processo, documento.cd_documento)
            if not documento.publico or destino.is_file():
                continue
            chave = f"{id_limpo}/{documento.cd_documento}"
            try:
                conteudo = pdf_pela_pasta(get, f"{url_base}{documento.url}", url_base, documento.cd_documento)
            except _FALHAS_DE_DOCUMENTO as erro:
                logger.warning("Processo %s, documento %s: %s", id_limpo, documento.cd_documento, erro)
                self.falhas[chave] = _motivo_do_documento(erro)
                continue
            gravar_pdf(conteudo, destino)
            self.falhas.pop(chave, None)


def _motivo_do_documento(erro: BaseException) -> str:
    """Motivo de falha de um documento; erro de requests fora do vocabulário vira ``resposta_inesperada``."""
    if isinstance(erro, DocumentoIndisponivelError):
        return erro.motivo
    return motivo_do_processo(erro)


def cpopg_download_html(
    id_cnj_list: list,
    session: requests.Session,
    u_base: str,
    download_path: str,
    sleep_time: float = 0.5,
    get_links_callback: Callable[[BeautifulSoup], list[str]] | None = None,
    *,
    baixar_movimentacoes: bool = True,
    download_pecas: bool = False,
) -> dict[str, str]:
    """
    Baixa em HTML os processos da Consulta de Processos de 1º Grau (CPOPG) do TJSP.
    id_cnj_list: lista de CNJs
    session: requests.Session autenticada
    u_base: URL base do eSAJ
    download_path: diretório base dos arquivos
    sleep_time: pausa entre as tentativas
    get_links_callback: função que extrai os links da busca já parseada
    baixar_movimentacoes: com False, não pede as movimentações
    download_pecas: com True, também grava o PDF de cada documento público das movimentações

    Returns:
        ``{CNJ formatado: motivo}`` dos processos que ficaram sem arquivo, no
            vocabulário de :mod:`juscraper.core.failures`; o número que a busca
            diz não ter sai ``nao_encontrado``, e o que não tem 20 dígitos,
            ``entrada_invalida``. Vazio quando todos foram baixados. As falhas
            ficam gravadas em ``<download_path>/cpopg``, de onde
            ``cpopg_parse_manager`` as lê; o ``UserWarning`` delas sai de
            ``TJSPScraper.cpopg_download``.
    """
    pecas = _PecasPublicas(sleep_time) if download_pecas else None
    falhas: dict[str, str] = {}
    n_items = len(id_cnj_list)
    for idp in tqdm(id_cnj_list, total=n_items, desc="Baixando processos"):
        # Entrada que não é texto vira chave ``str``, como no registro que o parse lê.
        cnj = chave_do_registro(idp)
        if cnj_invalido(idp):
            falhas[cnj] = MOTIVO_ENTRADA_INVALIDA
            continue
        try:
            cpopg_download_html_single(
                idp,
                session,
                u_base,
                download_path,
                sleep_time,
                get_links_callback,
                baixar_movimentacoes=baixar_movimentacoes,
                pecas=pecas,
            )
        except _ProcessoNaoEncontradoError:
            falhas[cnj] = MOTIVO_NAO_ENCONTRADO
        except (OSError, UnicodeDecodeError, ValueError,
                AttributeError, RuntimeError, requests.RequestException) as e:
            logger.error(
                "Erro ao baixar o processo %s: %s",
                idp,
                e
            )
            falhas[cnj] = motivo_do_processo(e)
    if pecas is not None:
        avisar_falhas(
            [f"{chave}: {motivo}" for chave, motivo in pecas.falhas.items()],
            "TJSPScraper.cpopg_download",
            "download(s) de documento público",
        )
    registrar_falhas(Path(download_path, 'cpopg'), id_cnj_list, falhas)
    return falhas


def cpopg_download_html_single(
    id_cnj: str,
    session: requests.Session,
    u_base: str,
    download_path: str,
    sleep_time: float = 0.5,
    get_links_callback: Callable[[BeautifulSoup], list[str]] | None = None,
    *,
    baixar_movimentacoes: bool = True,
    pecas: _PecasPublicas | None = None,
) -> str:
    """
    Baixa em HTML um processo da Consulta de Processos de 1º Grau (CPOPG) do TJSP.
    id_cnj: CNJ do processo
    session: requests.Session autenticada
    u_base: URL base do eSAJ
    download_path: diretório base dos arquivos
    sleep_time: pausa entre as tentativas
    get_links_callback: função que extrai os links da busca já parseada
    baixar_movimentacoes: com False, não pede as movimentações
    pecas: um _PecasPublicas, quando os documentos públicos também são pedidos

    Refaz a busca só nas :data:`_FALHAS_PASSAGEIRAS`; as demais saem na primeira tentativa.
    """
    id_clean = clean_cnj(id_cnj)
    path = f"{download_path}/cpopg/{id_clean}"
    logger.info("Salvando em %s", path)
    if not Path(path).is_dir():
        Path(path).mkdir(parents=True)
    if _ja_baixado(path, baixar_movimentacoes=baixar_movimentacoes, download_pecas=pecas is not None):
        logger.info("O processo %s ja foi baixado.", id_clean)
        return path
    if get_links_callback is None:
        raise RuntimeError("get_links_callback precisa ser fornecido para extrair links do HTML.")
    time.sleep(sleep_time)
    ultimo_erro: Exception | None = None
    for tentativa in range(_TENTATIVAS):
        try:
            busca = _buscar(session, u_base, id_clean)
        except _FALHAS_PASSAGEIRAS as erro:
            ultimo_erro = erro
            _esperar_nova_tentativa(erro, tentativa, sleep_time, id_clean)
            continue
        # Fora do try: o que sai da leitura da busca não muda com nova tentativa.
        soup = BeautifulSoup(busca.text, 'html.parser')
        links, codigos_processo = _ler_busca(soup, busca.url, id_clean, get_links_callback)
        try:
            documentos = _baixar_documentos(
                busca, soup, links, codigos_processo, session, u_base, path, id_clean,
                baixar_movimentacoes=baixar_movimentacoes, pecas=pecas,
            )
        except _FALHAS_PASSAGEIRAS as erro:
            ultimo_erro = erro
            _esperar_nova_tentativa(erro, tentativa, sleep_time, id_clean)
            continue
        _gravar_documentos(documentos, path, id_clean)
        return path
    raise RuntimeError(
        f"Processo {id_clean}: {_TENTATIVAS} tentativas sem sucesso; último erro: {ultimo_erro}"
    ) from ultimo_erro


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
    _verificar_bloqueio(resposta.text)
    return resposta


def _ler_busca(
    soup: BeautifulSoup, url: str, id_limpo: str, get_links_callback: Callable[[BeautifulSoup], list[str]],
) -> tuple[list[str], list[str]]:
    """Links e códigos dos processos que a busca devolveu.

    Levanta ``_ProcessoNaoEncontradoError`` para a busca sem informações,
    ``RuntimeError`` para a busca sem links e, por :func:`_extrair_codigos_processo`,
    ``PaginaInesperadaError`` ou ``ValueError`` para o link sem código ou com
    código impróprio. Nenhum deles repete a busca.
    """
    if busca_sem_informacoes(soup):
        raise _ProcessoNaoEncontradoError(id_limpo)
    links = get_links_callback(soup)
    if not links:
        logger.error("Nenhum link encontrado para o processo %s.", id_limpo)
        raise RuntimeError(f"Nenhum link encontrado para o processo {id_limpo}.")
    return links, _extrair_codigos_processo(links, id_limpo, url)


def _esperar_nova_tentativa(erro: Exception, tentativa: int, sleep_time: float, id_clean: str) -> None:
    """Pausa antes de refazer a busca: recuo exponencial no bloqueio, ``sleep_time`` nas demais falhas.

    Nenhuma pausa depois da última tentativa: nada viria depois dela.
    """
    if isinstance(erro, _ConsultaBloqueadaError):
        _esperar_desbloqueio(tentativa, sleep_time, id_clean)
        return
    if tentativa == _TENTATIVAS - 1:
        return
    logger.error(
        "Erro ao baixar o processo %s. Tentando novamente em %.1f segundos. (%s)",
        id_clean,
        sleep_time,
        erro,
    )
    time.sleep(sleep_time)


def _esperar_desbloqueio(tentativa: int, sleep_time: float, id_clean: str) -> None:
    """Recuo exponencial (piso de 1 s) antes de repetir a busca bloqueada; nenhum depois da última."""
    if tentativa == _TENTATIVAS - 1:
        return
    espera = max(sleep_time, 1) * 2 ** tentativa
    logger.warning(
        "e-SAJ bloqueou a busca do processo %s por consultas simultâneas. "
        "Tentando novamente em %.1f segundos.",
        id_clean,
        espera,
    )
    time.sleep(espera)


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


def _extrair_codigos_processo(links: list[str], id_clean: str, url: str) -> list[str]:
    """Extrai e valida códigos para uso nos nomes dos arquivos.

    O link sem código levanta ``PaginaInesperadaError`` (:func:`codigos_dos_links`),
    como no cposg, e o código impróprio para nome de arquivo, ``ValueError``.
    Nenhum dos dois repete a busca: a leitura da busca fica fora do retry.
    """
    codigos = codigos_dos_links(links, id_clean, "TJSP", "cpopg search.do", url)
    return [safe_path_component(codigo, field="processo.codigo") for codigo in codigos]


def _baixar_documentos(
    resposta: requests.Response,
    soup: BeautifulSoup,
    links: list[str],
    codigos_processo: list[str],
    sessao: requests.Session,
    url_base: str,
    caminho: str,
    id_limpo: str,
    *,
    baixar_movimentacoes: bool = True,
    pecas: _PecasPublicas | None = None,
) -> dict[str, str]:
    """``{código: html}`` da busca que abriu o processo ou de cada ``show.do`` listado.

    Os documentos ficam em memória até o último ser baixado; quem chama os
    grava com :func:`_gravar_documentos`.
    """
    documentos = {}
    # Uma lista com um único processo (e o colapso "Incidentes e recursos")
    # não é a página dele: o show.do ainda precisa ser pedido.
    if len(links) == 1 and listagem_de_processos(soup) is None:
        documentos[codigos_processo[0]] = _completar_documento(
            exigir_pagina(resposta.text, _PAGINA_DO_PROCESSO, url=resposta.url),
            sessao, url_base, codigos_processo[0], caminho, id_limpo,
            baixar_movimentacoes=baixar_movimentacoes, pecas=pecas,
        )
    else:
        for indice, link in enumerate(links):
            # urljoin junta base e href com barra simples; "//cpopg/show.do" dá 404.
            resposta_documento = sessao.get(urljoin(url_base, link), timeout=_TIMEOUT)
            if resposta_documento.status_code != 200:
                raise requests.HTTPError(
                    f"A consulta ao site falhou. Processo: {id_limpo}; "
                    f"código: {codigos_processo[indice]}; status code {resposta_documento.status_code}.",
                    response=resposta_documento,
                )
            # As movimentações de cada documento saem logo depois do show.do
            # dele, enquanto a sessão está nesse processo.
            documentos[codigos_processo[indice]] = _completar_documento(
                exigir_pagina(resposta_documento.text, _PAGINA_DO_PROCESSO, url=resposta_documento.url),
                sessao, url_base, codigos_processo[indice], caminho, id_limpo,
                baixar_movimentacoes=baixar_movimentacoes, pecas=pecas,
            )
    return documentos


def _gravar_documentos(documentos: dict[str, str], caminho: str, id_limpo: str) -> None:
    """Grava os documentos do processo, cada um por arquivo temporário renomeado.

    Uma falha no meio não deixa na pasta parte dos documentos, nem um
    ``.html`` vazio, e o teste de "já baixado" em
    :func:`cpopg_download_html_single` continua valendo (#455).
    """
    # .tmp, e não .html.tmp: o glob do parse ('*.[hj][st]*') pegaria o segundo.
    destinos = {Path(caminho) / f"{id_limpo}_{codigo}.html": html for codigo, html in documentos.items()}
    temporarios = []
    try:
        # Todos os .tmp primeiro: um erro de disco no segundo documento não
        # pode deixar o primeiro já renomeado para .html.
        for destino, html in destinos.items():
            temporario = destino.with_suffix('.tmp')
            temporarios.append(temporario)
            temporario.write_text(html, encoding='utf-8')
    except OSError:
        for temporario in temporarios:
            temporario.unlink(missing_ok=True)
        raise
    for destino in destinos:
        logger.info("Salvando em %s", destino)
        destino.with_suffix('.tmp').replace(destino)


def _completar_documento(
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
        documento.publico and not caminho_do_documento(arquivo.parent, documento.cd_documento).is_file()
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
    ``RuntimeError``: o eSAJ já devolveu a mesma página com um cursor novo a
    cada chamada (#474), e seguir o cursor não terminaria.
    """
    outras_paginas = bloco.find('tbody', id='tabelaOutrasPaginasMovimentacoes')
    vistos: set[str] = set()
    anterior = [str(linha) for linha in bloco.find_all('tr', class_='containerMovimentacao')]
    while cursor:
        if outras_paginas is None or cursor in vistos:
            raise RuntimeError(
                f"Movimentações do processo {codigo_processo}: a paginação não avançaria "
                f"(cursor {cursor!r})."
            )
        vistos.add(cursor)
        pagina = BeautifulSoup(
            f"<table><tbody>{_pagina_movimentacoes(sessao, url_base, codigo_processo, cursor)}</tbody></table>",
            'html.parser',
        )
        linhas = pagina.find_all('tr', class_='containerMovimentacao')
        if not linhas:
            raise RuntimeError(
                f"Movimentações do processo {codigo_processo}: página sem linhas no cursor {cursor!r}."
            )
        atual = [str(linha) for linha in linhas]
        if atual == anterior:
            raise RuntimeError(
                f"Movimentações do processo {codigo_processo}: o cursor {cursor!r} repetiu a página anterior."
            )
        anterior = atual
        outras_paginas.extend(linhas)
        linha_cursor = pagina.find('tr', id='trCursorMovimentacoes')
        cursor = str(linha_cursor.get('data-cursor') or '') if linha_cursor else ''
    if outras_paginas is not None:
        del outras_paginas['style']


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
        # Em _FALHAS_PASSAGEIRAS: cpopg_download_html_single refaz a busca,
        # que reabre o processo na sessão.
        raise PaginaInesperadaError(
            f"TJSP {_ROTA_MOVIMENTACOES}: o eSAJ recusou as movimentações do processo {codigo_processo}.",
            tribunal="TJSP",
            etapa=_ROTA_MOVIMENTACOES,
            url=resposta.url,
        )
    return resposta.text
