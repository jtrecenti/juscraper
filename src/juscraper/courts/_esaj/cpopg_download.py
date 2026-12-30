"""Download da Consulta de Processos de Primeiro Grau (CPOPG) do eSAJ.

Serve ao ``cpopg`` de :class:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper`
(TJAC, TJAL, TJAM, TJCE, TJMS e TJSP): a busca pelo CNJ, o ``show.do`` de cada
processo listado, as movimentações por AJAX e, com ``download_pecas``, os PDFs
dos documentos públicos. O fluxo é o mesmo nos seis tribunais (sondagem de
10/12/2026, sem login, e do TJMS em 23/12/2026); o tribunal muda a raiz do
eSAJ, a rota do ``cpopg`` (``cpopg5/`` no TJMS) e o nome nas mensagens de erro.
No TJMS, a busca leva também o token de um reCAPTCHA (:mod:`.recaptcha`).
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from functools import cached_property, partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple, Protocol
from urllib.parse import urljoin

from juscraper.common.sob_demanda import requests

from ...common.avisos import avisar
from ...common.caminhos import safe_path_component
from ...common.cnj import clean_cnj, format_cnj, split_cnj
from ...core.download import baixar_arquivo, erro_de_gravacao, gravar_textos, pdf_ja_baixado
from ...core.exceptions import CaptchaEsgotadoError, PaginaInesperadaError
from ...core.failures import (
    MOTIVOS_DEFINITIVOS,
    avisar_falhas,
    falha_vira_linha,
    motivo_falha_ou_inesperada,
)
from ...core.html import HtmlElement, css_first, css_select, html_para_str, parse_html
from ...core.http import RaspadorHTTP
from ...core.intervalo import IntervaloEntrePedidos
from ...core.token_no_navegador import TOKENS_POR_RECUSA
from ...utils.pagination import PaginaEsperada, exigir_pagina
from .falhas_processo import NaRetomada, baixar_processos
from .pasta import documentos_vinculados, pdf_pela_pasta
from .processo import (
    LISTA_DO_CPOPG,
    MarcacaoInesperadaError,
    busca_sem_informacoes,
    codigos_dos_links,
    conferir_busca_refeita,
    erro_da_busca,
    falta_a_lista,
    juntar_no_container,
    listagem_de_processos,
    pagina_do_processo,
    partir_no_container,
    problema_da_busca,
)
from .tentativas import PAUSA_NO_PROCESSO, com_novas_tentativas, verificar_bloqueio
from .tentativas import TIMEOUT as _TIMEOUT

if TYPE_CHECKING:
    from .recaptcha import RecaptchaDoCpopg
    from .schemas import InputCPOPGDownloadEsaj


class _RaspadorCpopg(RaspadorHTTP, Protocol):
    """Contrato estrutural do raspador do cpopg do eSAJ (:class:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper`)."""

    BASE_URL: str
    TRIBUNAL_NAME: str
    CPOPG_PATH: ClassVar[str]
    session: requests.Session
    sleep_time: float

    @property
    def url_cpopg(self) -> str:
        """``BASE_URL`` mais ``CPOPG_PATH``."""

    @property
    def intervalo_entre_pedidos(self) -> IntervaloEntrePedidos:
        """Relógio que controla a pausa entre pedidos do raspador."""


logger = logging.getLogger('juscraper.cpopg_download')

_ETAPA_DA_BUSCA = "cpopg search.do"


class _ProcessoNaoEncontradoError(LookupError):
    """A busca respondeu "Não existem informações disponíveis" para o CNJ."""


# A página do processo traz o bloco de movimentações vazio e um botão "Exibir
# movimentações"; o JavaScript do eSAJ busca a lista em
# carregarMovimentacoesAjax.do (sob a rota do cpopg), cinco linhas por página, e
# segue o cursor de cada página até a última. O fragmento só sai com a sessão
# que abriu o processo: sem ela, o eSAJ devolve a div mensagemErroMovimentacoes.
_MOVIMENTACOES_AJAX = "carregarMovimentacoesAjax.do"
_PRIMEIRA_PAGINA = re.compile(r"""id=["']tabelaPrimeiraPaginaMovimentacoes["']""")
# A página do processo que pede a senha (segredo de justiça, no TJCE) abre o
# popup da senha ao carregar (``popupSenha: {mostrar: 'true' == 'true'``; nas
# demais, o popup existe, escondido, com 'false') e traz o cabeçalho
# .unj-entity-header vazio, sem nenhum campo de dado. O incidente do TJSP não
# tem #numeroProcesso, mas tem foro, vara e assunto.
_POPUP_DA_SENHA_ABERTO = re.compile(r"""popupSenha:\s*\{\s*mostrar:\s*'true'\s*==\s*'true'""")
_DADO_DO_PROCESSO = re.compile(r"""id=["'](?:numeroProcesso|foroProcesso|varaProcesso|assuntoProcesso)["']""")
_BOTAO_EXIBIR = re.compile(r"""<div\b[^>]*\sid=["']containerExibirMovimentacoes["'].*?</div>""", re.DOTALL)


@dataclass
class _Portal:
    """O eSAJ de um tribunal no download: a sessão, a raiz e as conferências das páginas.

    ``pausa`` é o intervalo do raspador, e :meth:`get`, o GET que a cumpre: um
    processo custa vários pedidos (a busca, cada ``show.do`` e uma página a
    cada cinco movimentações), e ``sleep_time`` separa pedidos, não processos, até o teto de
    :data:`~.tentativas.PAUSA_NO_PROCESSO`.

    O ``PaginaInesperadaError`` das conferências é falha passageira
    (:func:`~.tentativas.falha_passageira`): :func:`baixar_um_cpopg`
    refaz a busca, como na falha de rede.
    """

    sessao: requests.Session
    pausa: Callable[[], AbstractContextManager[None]]
    url_base: str
    tribunal: str
    rota: str

    def get(self, url: str, **kwargs: Any) -> requests.Response:
        """GET com o timeout do eSAJ, a ``sleep_time`` ou mais do pedido anterior."""
        with self.pausa():
            return self.sessao.get(url, timeout=_TIMEOUT, **kwargs)

    @property
    def rota_das_movimentacoes(self) -> str:
        """``<rota do cpopg>carregarMovimentacoesAjax.do``, relativa a :attr:`url_base`."""
        return f"{self.rota}{_MOVIMENTACOES_AJAX}"

    @cached_property
    def pagina_do_processo(self) -> PaginaEsperada:
        return pagina_do_processo(self.tribunal, "cpopg show.do")

    @cached_property
    def primeira_pagina_de_movimentacoes(self) -> PaginaEsperada:
        return PaginaEsperada(
            self.tribunal,
            self.rota_das_movimentacoes,
            _PRIMEIRA_PAGINA.search,
            "a primeira página das movimentações",
            "falta #tabelaPrimeiraPaginaMovimentacoes; gravada, a resposta leria como processo sem movimentações",
        )


@dataclass
class DownloadDoCpopg:
    """O que vale para todos os processos de um download do cpopg: o raspador, a pasta e o que o lote acumula.

    A sessão, a raiz do eSAJ, a sigla e a pausa são as de ``raspador``, e o
    intervalo entre os pedidos, o dele (``intervalo_entre_pedidos``), que
    separa também as chamadas seguidas.

    Attributes:
        raspador: O raspador do tribunal.
        pasta: Pasta base onde os arquivos são gravados (``<pasta>/cpopg/<cnj>``).
        baixar_movimentacoes: Com ``False``, não pede as movimentações.
        pecas: Um :class:`_PecasPublicas`, quando os documentos públicos também são pedidos.
        pedem_senha: Recebe ``"<CNJ formatado> (código <código>)"`` de cada
            processo da busca cuja página pede a senha (:func:`_pede_senha`),
            para o aviso do lote.
        get_links_callback: Função que extrai os links da busca já parseada;
            ``None`` usa :func:`links_da_busca`.
        captcha: O reCAPTCHA que a busca leva (:class:`~.recaptcha.RecaptchaDoCpopg`); ``None`` no portal sem ele.
    """

    raspador: _RaspadorCpopg
    pasta: str
    baixar_movimentacoes: bool = True
    pecas: _PecasPublicas | None = None
    pedem_senha: list[str] = field(default_factory=list)
    get_links_callback: Callable[[HtmlElement], list[str]] | None = None
    captcha: RecaptchaDoCpopg | None = None

    @cached_property
    def portal(self) -> _Portal:
        raspador = self.raspador
        pausa = partial(raspador.intervalo_entre_pedidos.pedido, min(raspador.sleep_time, PAUSA_NO_PROCESSO))
        return _Portal(raspador.session, pausa, raspador.BASE_URL, raspador.TRIBUNAL_NAME, raspador.CPOPG_PATH)


class _BuscaLida(NamedTuple):
    """A busca do CNJ já lida: a resposta, a página parseada, os links dos processos e os códigos deles."""

    resposta: requests.Response
    soup: HtmlElement
    links: list[str]
    codigos: list[str]


PASTA_DOCUMENTOS = "documentos"
"""Subpasta do processo onde ``download_pecas`` grava os PDFs."""


def caminho_do_documento(pasta_processo: str | Path, cd_documento: str) -> Path:
    """``<pasta do processo>/documentos/<cdDocumento>.pdf``; o parser e o download usam o mesmo."""
    return Path(pasta_processo) / PASTA_DOCUMENTOS / f"{safe_path_component(cd_documento, field='cdDocumento')}.pdf"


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
    retomada pedir o processo de novo (:func:`~.falhas_processo.baixar_processos`); a
    peça de falha definitiva fica.

    ``pasta``, quando dada, é a base dos PDFs (``<pasta>/cpopg/<cnj>/documentos``)
    no lugar da pasta do HTML: a retomada baixa cada processo numa pasta
    temporária e grava os PDFs direto no destino, onde o PDF já baixado numa
    sessão anterior não é pedido de novo.

    Cada pedido de documento sai a ``sleep_time`` ou mais do fim do anterior
    (``intervalo``, o do lote em :func:`baixar_cpopg`); o primeiro de
    um processo, do fim das movimentações.
    """

    sleep_time: float
    intervalo: IntervaloEntrePedidos
    falhas: dict[str, str] = field(default_factory=dict)
    pasta: str | Path | None = None
    passageiras: dict[str, str] = field(default_factory=dict)

    def baixar(
        self, html: str, sessao: requests.Session, url_base: str, pasta_processo: str | Path, id_limpo: str,
    ) -> None:
        """Grava em ``pasta_processo`` (ou na de :attr:`pasta`) o PDF de cada documento público de ``html``."""
        if self.pasta is not None:
            pasta_processo = Path(self.pasta, "cpopg", id_limpo)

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
                baixar_arquivo(destino, pedir)
            except Exception as erro:
                # A falha do documento fica no documento; a que encerra ou propaga sobe ao processo.
                if not falha_vira_linha(erro):
                    raise
                logger.warning("Processo %s, documento %s: %s", id_limpo, documento.cd_documento, erro)
                self.falhas[chave] = motivo = motivo_falha_ou_inesperada(erro)
                if motivo not in MOTIVOS_DEFINITIVOS:
                    self.passageiras.setdefault(id_limpo, motivo)
                continue
            self.falhas.pop(chave, None)


def baixar_cpopg(  # noqa: PLR0913 - as opções do lote só por nome, com o CAPTCHA aberto pelo raspador
    raspador: _RaspadorCpopg,
    inp: InputCPOPGDownloadEsaj,
    download_path: str,
    *,
    na_retomada: NaRetomada | None = None,
    pasta_pecas: str | Path | None = None,
    captcha: RecaptchaDoCpopg | None = None,
) -> dict[str, str]:
    """Baixa em HTML os processos da Consulta de Processos de Primeiro Grau (CPOPG) do eSAJ.

    Args:
        raspador: O raspador do tribunal: dele saem a sessão, a raiz do eSAJ,
            a sigla (nas mensagens de erro e no aviso) e a pausa, em segundos,
            entre tentativas e o intervalo mínimo entre o fim de um pedido e o
            começo do seguinte, também dentro do mesmo processo
            (``intervalo_entre_pedidos``, que separa também as chamadas seguidas).
        inp: A entrada validada: ``id_cnj`` (os números CNJ dos processos),
            ``baixar_movimentacoes`` (com ``False``, não pede as movimentações)
            e ``download_pecas`` (com ``True``, grava também o PDF de cada
            documento público das movimentações).
        download_path: Pasta base onde os arquivos são gravados.
        na_retomada: A pasta da coleta retomável e as tabelas de cada processo;
            com ela, cada processo vai para a pasta (:func:`~.falhas_processo.baixar_processos`).
        pasta_pecas: Base dos PDFs de ``download_pecas``, no lugar de
            ``download_path`` (:class:`_PecasPublicas`). Com ``na_retomada``, a
            peça que falhou por motivo passageiro faz a pasta pedir o processo
            de novo.
        captcha: O reCAPTCHA que cada busca leva, o do ``_captcha_do_cpopg``
            do raspador (o TJMS); ``None`` no portal sem ele.

    Returns:
        ``{CNJ formatado: motivo}`` dos processos que ficaram sem arquivo, no
            vocabulário de :mod:`juscraper.core.failures`; o número que a busca
            diz não ter sai ``nao_encontrado``, e o que não tem 20 dígitos,
            ``entrada_invalida``. Vazio quando todos foram baixados. As falhas
            ficam gravadas em ``<download_path>/cpopg``, de onde
            ``cpopg_parse_manager`` as lê; o ``UserWarning`` delas sai de
            ``<tribunal>Scraper.cpopg_download``. O laço e o motivo de cada falha
            são os do cposg (:func:`~.falhas_processo.baixar_processos`).
    """
    pecas = (
        _PecasPublicas(raspador.sleep_time, raspador.intervalo_entre_pedidos, pasta=pasta_pecas)
        if inp.download_pecas else None
    )
    if na_retomada is not None and pecas is not None:
        na_retomada = na_retomada._replace(motivo_das_pecas=pecas.passageiras.get)
    lote = DownloadDoCpopg(raspador, download_path, inp.baixar_movimentacoes, pecas, captcha=captcha)
    return _baixar_lote(inp, lote, na_retomada)


def _baixar_lote(inp: InputCPOPGDownloadEsaj, lote: DownloadDoCpopg, na_retomada: NaRetomada | None) -> dict[str, str]:
    """O laço de :func:`baixar_cpopg`, com o aviso dos processos que pedem a senha e o das peças."""
    pecas = lote.pecas
    pedem_senha = lote.pedem_senha
    tribunal = lote.raspador.TRIBUNAL_NAME

    def baixar(id_cnj: str) -> bool:
        try:
            baixar_um_cpopg(id_cnj, lote)
        except _ProcessoNaoEncontradoError:
            return False
        return True

    try:
        return baixar_processos(
            inp.id_cnj, Path(lote.pasta, 'cpopg'), baixar, logger, na_retomada=na_retomada,
        )
    finally:
        if pedem_senha:
            avisar(
                f"{tribunal}Scraper.cpopg_download: a consulta pública pede a senha do processo em "
                f"{', '.join(pedem_senha)}. O processo existe, mas é restrito (segredo de justiça) e só abre "
                "com a senha que o cartório dá às partes; ele fica fora das tabelas, e o CNJ sem outro "
                "processo na busca sai com motivo_falha nao_encontrado, sem dados."
            )
        # Também quando um erro do raspador encerra o lote: a falha do
        # documento não fica registrada em outro lugar.
        if pecas is not None:
            avisar_falhas(
                [f"{chave}: {motivo}" for chave, motivo in pecas.falhas.items()],
                f"{tribunal}Scraper.cpopg_download",
                "download(s) de documento público",
            )


def baixar_um_cpopg(id_cnj: str, lote: DownloadDoCpopg) -> str:
    """Baixa em HTML um processo da Consulta de Processos de Primeiro Grau (CPOPG) do eSAJ.

    Refaz a busca só na falha passageira, como o cposg
    (:func:`~.tentativas.com_novas_tentativas`); as demais saem na primeira
    tentativa. O documento já baixado, com as movimentações e os PDFs, não é
    pedido de novo na tentativa seguinte.

    Args:
        id_cnj: Número CNJ do processo.
        lote: O raspador, a pasta, as opções e o que o lote acumula
            (:class:`DownloadDoCpopg`). A pausa entre tentativas e o
            intervalo mínimo entre os pedidos, também os deste processo, são
            os do raspador.

    Returns:
        Pasta onde os arquivos do processo foram gravados.
    """
    id_clean = clean_cnj(id_cnj)
    pasta = Path(lote.pasta, "cpopg", id_clean)
    path = str(pasta)
    logger.info("Salvando em %s", path)
    try:
        pasta.mkdir(parents=True, exist_ok=True)
    except OSError as erro:
        raise erro_de_gravacao(erro) from erro
    if _ja_baixado(path, baixar_movimentacoes=lote.baixar_movimentacoes, download_pecas=lote.pecas is not None):
        logger.info("O processo %s ja foi baixado.", id_clean)
        return path
    extrair_links = lote.get_links_callback or links_da_busca
    portal = lote.portal
    sleep_time = lote.raspador.sleep_time
    # Documentos completos de uma tentativa que falhou depois deles.
    concluidos: dict[str, str] = {}
    listados: set[str] = set()

    def baixar() -> dict[str, str]:
        busca, doc = _buscar(portal, id_clean, lote.captcha)
        links, codigos_processo = _ler_busca(portal, doc, busca, id_clean, extrair_links)
        conferir_busca_refeita(listados, codigos_processo, format_cnj(id_clean), portal.tribunal, _ETAPA_DA_BUSCA)
        if not links:
            raise _ProcessoNaoEncontradoError(id_clean)
        return _baixar_documentos(lote, _BuscaLida(busca, doc, links, codigos_processo), path, id_clean, concluidos)

    with lote.raspador.intervalo_entre_pedidos.pedido(sleep_time):
        documentos = com_novas_tentativas(baixar, id_clean, sleep_time, logger)
    _gravar_documentos(documentos, path, id_clean)
    return path


def links_da_busca(bsoup: HtmlElement) -> list[str]:
    """Links de ``show.do`` da busca do cpopg já parseada: os da listagem ou o do processo aberto."""
    lista = listagem_de_processos(bsoup)
    links: list[str] = []
    if lista is None:
        id_tag = css_first(bsoup, 'form#popupSenha')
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
            str(a.get('href')) for a in css_select(lista, 'a[href]')
            if 'show.do' in str(a.get('href') or '')
        )
    return links


def _buscar(portal: _Portal, id_limpo: str, captcha: RecaptchaDoCpopg | None) -> tuple[requests.Response, HtmlElement]:
    """A busca do CNJ no ``search.do``, já parseada; status de erro e bloqueio por consultas simultâneas levantam.

    Com ``captcha``, cada busca leva um token novo, e a que ele recusa
    (:meth:`~.recaptcha.RecaptchaDoCpopg.recusou`) é refeita com outro, até
    :data:`~juscraper.core.token_no_navegador.TOKENS_POR_RECUSA` vezes.

    Raises:
        CaptchaEsgotadoError: O portal recusou o token em todas as tentativas.
    """
    partes = split_cnj(id_limpo)
    parametros = {
        'conversationId': '',
        'cbPesquisa': 'NUMPROC',
        'numeroDigitoAnoUnificado': f"{partes['num']}-{partes['dv']}.{partes['ano']}",
        'foroNumeroUnificado': partes['orgao'],
        'dadosConsulta.valorConsultaNuUnificado': format_cnj(id_limpo),
        'dadosConsulta.valorConsulta': '',
        'dadosConsulta.tipoNuProcesso': 'UNIFICADO'
    }
    if captcha is None:
        return _pedir_busca(portal, parametros)
    for tentativa in range(TOKENS_POR_RECUSA):
        # A espera vem antes do token, que vale poucos minutos e vai direto do Chrome para a busca.
        with portal.pausa():
            campos = captcha.campos(portal.sessao, renovar=tentativa > 0)
            resposta, doc = _pedir_busca(portal, {**parametros, **campos})
        if not _recusada(portal, doc, resposta.text, captcha):
            return resposta, doc
        logger.warning("Processo %s: o %s recusou o token do CAPTCHA (tentativa %d).", id_limpo, portal.tribunal,
                       tentativa + 1)
    raise CaptchaEsgotadoError(
        f"{portal.tribunal} {_ETAPA_DA_BUSCA}: o portal recusou o token do reCAPTCHA {TOKENS_POR_RECUSA} vezes "
        f"na busca de {format_cnj(id_limpo)}. Espere alguns minutos e tente de novo."
    )


def _pedir_busca(portal: _Portal, parametros: dict[str, str]) -> tuple[requests.Response, HtmlElement]:
    resposta = portal.get(f"{portal.url_base}{portal.rota}search.do", params=parametros)
    resposta.raise_for_status()
    verificar_bloqueio(resposta.text)
    return resposta, parse_html(resposta.text)


def _recusada(portal: _Portal, doc: HtmlElement, texto: str, captcha: RecaptchaDoCpopg) -> bool:
    """A busca que ``captcha`` reconhece como recusa e que não é uma das páginas de :func:`_busca_conhecida`."""
    return captcha.recusou(doc) and not _busca_conhecida(portal, doc, texto)


def _busca_conhecida(portal: _Portal, doc: HtmlElement, texto: str) -> bool:
    """A busca sem informações, a listagem de processos ou a página do processo."""
    return bool(
        busca_sem_informacoes(doc) or listagem_de_processos(doc) is not None
        or portal.pagina_do_processo.reconhece(texto)
    )


def _ler_busca(
    portal: _Portal,
    soup: HtmlElement,
    busca: requests.Response,
    id_limpo: str,
    get_links_callback: Callable[[HtmlElement], list[str]],
) -> tuple[list[str], list[str]]:
    """Links e códigos dos processos que a busca devolveu; vazios quando ela diz não ter o número.

    Levanta ``PaginaInesperadaError`` para a página que não é a listagem nem a do
    processo (a página de erro do eSAJ com HTTP 200, que costuma passar ao
    refazer a busca). Na página certa, a marcação que o código não lê (busca
    sem links, link sem código, como no cposg) levanta
    :class:`~juscraper.courts._esaj.processo.MarcacaoInesperadaError`, e o
    código impróprio para nome de arquivo, ``ValueError``; nenhum dos dois
    repete a busca.
    """
    if busca_sem_informacoes(soup):
        return [], []
    if not _busca_conhecida(portal, soup, busca.text):
        problema = problema_da_busca(soup, id_limpo, portal.pagina_do_processo)
        raise erro_da_busca(portal.tribunal, _ETAPA_DA_BUSCA, problema, busca.url)
    links = get_links_callback(soup)
    if not links:
        problema = f"nenhum link de processo encontrado na busca de {id_limpo}"
        raise erro_da_busca(portal.tribunal, _ETAPA_DA_BUSCA, problema, busca.url, MarcacaoInesperadaError)
    codigos = codigos_dos_links(links, id_limpo, portal.tribunal, _ETAPA_DA_BUSCA, busca.url)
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


def _baixar_documentos(
    lote: DownloadDoCpopg,
    busca: _BuscaLida,
    caminho: str,
    id_limpo: str,
    concluidos: dict[str, str],
) -> dict[str, str]:
    """``{código: html}`` da busca que abriu o processo ou de cada ``show.do`` listado.

    Cada documento completo (com as movimentações e, com ``pecas``, os PDFs)
    entra em ``concluidos``, que sobrevive à tentativa: o documento que já
    está lá não é pedido de novo, nem o processo que pede a senha, que entra
    em ``lote.pedem_senha`` (``"<CNJ formatado> (código <código>)"``), também
    persistente. Os documentos ficam em memória até o último ser baixado;
    quem chama os grava com :func:`_gravar_documentos`.

    O processo que pede a senha (:func:`_pede_senha`) fica de fora, como na
    consulta pública; sem nenhum outro, o CNJ sai ``nao_encontrado``
    (``_ProcessoNaoEncontradoError``), o motivo que o eSAJ do TJSP dá ao
    processo em segredo de justiça, e o aviso do lote diz que foi a senha.
    """
    # Uma lista com um único processo (e o colapso "Incidentes e recursos")
    # não é a página dele: o show.do ainda precisa ser pedido.
    resposta, soup, links, codigos_processo = busca
    portal = lote.portal
    busca_e_o_processo = len(links) == 1 and listagem_de_processos(soup) is None
    for link, codigo in zip(links, codigos_processo, strict=True):
        rotulo = f"{format_cnj(id_limpo)} (código {codigo})"
        if codigo in concluidos or rotulo in lote.pedem_senha:
            continue
        if busca_e_o_processo:
            html = exigir_pagina(resposta.text, portal.pagina_do_processo, url=resposta.url)
        else:
            html = _show_do(portal, urljoin(portal.url_base, link), id_limpo, codigo)
        if _pede_senha(html):
            logger.info("Processo %s, código %s: a consulta pública pede a senha do processo.", id_limpo, codigo)
            lote.pedem_senha.append(rotulo)
            continue
        # As movimentações de cada documento saem logo depois do show.do
        # dele, enquanto a sessão está nesse processo.
        concluidos[codigo] = _completar_documento(lote, html, codigo, caminho, id_limpo)
    documentos = {codigo: concluidos[codigo] for codigo in codigos_processo if codigo in concluidos}
    if not documentos:
        raise _ProcessoNaoEncontradoError(id_limpo)
    return documentos


def _pede_senha(html: str) -> bool:
    """Página do processo sem os dados dele, só com o pedido da senha (processo em segredo de justiça).

    Lida, daria uma linha sem número, classe, partes nem movimentações, e
    nenhum erro (sondagem do TJCE em 10/12/2026).
    """
    return _POPUP_DA_SENHA_ABERTO.search(html) is not None and _DADO_DO_PROCESSO.search(html) is None


def _show_do(portal: _Portal, url: str, id_limpo: str, codigo: str) -> str:
    """A página de um processo da listagem, conferida; status diferente de 200 levanta ``HTTPError``."""
    # urljoin junta base e href com barra simples; "//cpopg/show.do" dá 404.
    resposta = portal.get(url)
    if resposta.status_code != 200:
        raise requests.HTTPError(
            f"A consulta ao site falhou. Processo: {id_limpo}; código: {codigo}; "
            f"status code {resposta.status_code}.",
            response=resposta,
        )
    return exigir_pagina(resposta.text, portal.pagina_do_processo, url=resposta.url)


def _gravar_documentos(documentos: dict[str, str], caminho: str, id_limpo: str) -> None:
    """Grava os documentos do processo juntos (:func:`~juscraper.core.download.gravar_textos`).

    Uma falha no meio não deixa na pasta parte dos documentos, nem um
    ``.html`` vazio, e o teste de "já baixado" em
    :func:`baixar_um_cpopg` continua valendo (#455). O erro de
    disco sai ``ErroDeGravacaoError`` (``erro_de_gravacao``).
    """
    # O temporário (``<nome>.html.tmp``) que uma queda deixa não entra no glob do parse (``*.html``).
    destinos = {Path(caminho) / f"{id_limpo}_{codigo}.html": html for codigo, html in documentos.items()}
    logger.info("Salvando em %s", ", ".join(map(str, destinos)))
    gravar_textos(destinos)


def _completar_documento(lote: DownloadDoCpopg, html: str, codigo_processo: str, caminho: str, id_limpo: str) -> str:
    """Movimentações do documento e, com ``pecas``, os PDFs delas, antes do show.do seguinte.

    Os PDFs saem na sessão que acabou de listar as movimentações: ver :class:`_PecasPublicas`.
    """
    portal = lote.portal
    html = _incluir_movimentacoes(portal, html, codigo_processo, baixar_movimentacoes=lote.baixar_movimentacoes)
    if lote.pecas is not None:
        lote.pecas.baixar(html, portal.sessao, portal.url_base, caminho, id_limpo)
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
    return falta_a_lista(arquivo.read_text(encoding='utf-8'), LISTA_DO_CPOPG)


def _incluir_movimentacoes(
    portal: _Portal, html: str, codigo_processo: str, *, baixar_movimentacoes: bool = True,
) -> str:
    """Grava no HTML do processo a lista completa de movimentações.

    O arquivo fica como a página no navegador depois de "Exibir movimentações"
    e de "Mais" até a última página, e o parser lê só o arquivo. Página que
    já traz a lista (formato antigo, com ``tabelaTodasMovimentacoes``) sai como
    veio. Com ``baixar_movimentacoes=False`` sai só o botão: o parser avisa
    quando acha o botão, e quem desligou o download não precisa do aviso. O
    container continua sem linhas, e ``_sem_movimentacoes`` o reconhece.
    """
    if not baixar_movimentacoes:
        return _BOTAO_EXIBIR.sub('', html, count=1)
    partes = partir_no_container(html, LISTA_DO_CPOPG, portal.tribunal, f"cpopg do processo.codigo {codigo_processo}")
    if partes is None:
        return html
    primeira = _pagina_movimentacoes(portal, codigo_processo, cursor=None)
    bloco = parse_html(exigir_pagina(primeira, portal.primeira_pagina_de_movimentacoes))
    entrada_cursor = css_first(bloco, 'input#cursorMovimentacoesPaginado')
    if entrada_cursor is not None:
        _anexar_paginas_seguintes(portal, bloco, codigo_processo, str(entrada_cursor.get('value') or ''))
    paginacao = css_first(bloco, 'div#divLinkMovimentacoesPaginado')
    if paginacao is not None:
        paginacao.drop_tree()
    return juntar_no_container(partes, bloco, _BOTAO_EXIBIR)


def _proximo_cursor(pagina: HtmlElement) -> str:
    linha_cursor = css_first(pagina, 'tr#trCursorMovimentacoes')
    return str(linha_cursor.get('data-cursor') or '') if linha_cursor is not None else ''


def _anexar_paginas_seguintes(portal: _Portal, bloco: HtmlElement, codigo_processo: str, cursor: str) -> None:
    """Segue o cursor e anexa as linhas de cada página em ``tabelaOutrasPaginasMovimentacoes``.

    Cursor repetido, página sem linhas ou página igual à anterior levantam
    :class:`~juscraper.courts._esaj.processo.MarcacaoInesperadaError`, como
    no cposg: o eSAJ já devolveu a mesma página com um cursor novo a cada
    chamada (#474), e seguir o cursor não terminaria.
    """
    outras_paginas = css_first(bloco, 'tbody#tabelaOutrasPaginasMovimentacoes')
    vistos: set[str] = set()
    anterior = [
        html_para_str(linha) for linha in css_select(bloco, 'tr.containerMovimentacao')
    ]
    while cursor:
        if outras_paginas is None or cursor in vistos:
            raise _paginacao_parada(portal, codigo_processo, f"a paginação não avançaria (cursor {cursor!r})")
        vistos.add(cursor)
        pagina = parse_html(
            f"<table><tbody>{_pagina_movimentacoes(portal, codigo_processo, cursor)}</tbody></table>"
        )
        linhas = css_select(pagina, 'tr.containerMovimentacao')
        if not linhas:
            raise _paginacao_parada(portal, codigo_processo, f"página sem linhas no cursor {cursor!r}")
        atual = [html_para_str(linha) for linha in linhas]
        if atual == anterior:
            raise _paginacao_parada(portal, codigo_processo, f"o cursor {cursor!r} repetiu a página anterior")
        anterior = atual
        outras_paginas.extend(linhas)
        cursor = _proximo_cursor(pagina)
    if outras_paginas is not None:
        outras_paginas.attrib.pop('style', None)


def _paginacao_parada(portal: _Portal, codigo_processo: str, problema: str) -> MarcacaoInesperadaError:
    return MarcacaoInesperadaError(
        f"Movimentações do processo {codigo_processo}: {problema}.", tribunal=portal.tribunal,
        etapa=portal.rota_das_movimentacoes,
    )


def _pagina_movimentacoes(portal: _Portal, codigo_processo: str, cursor: str | None) -> str:
    """Uma página do carregarMovimentacoesAjax.do; ``cursor=None`` pede a primeira."""
    parametros = {'processo.codigo': codigo_processo}
    if cursor:
        parametros['cursor'] = cursor
    rota = portal.rota_das_movimentacoes
    resposta = portal.get(f"{portal.url_base}{rota}", params=parametros)
    if resposta.status_code != 200:
        raise requests.HTTPError(
            f"Movimentações do processo {codigo_processo}: status code {resposta.status_code}.",
            response=resposta,
        )
    if 'mensagemErroMovimentacoes' in resposta.text:
        # Falha passageira: baixar_um_cpopg refaz a busca, que
        # reabre o processo na sessão.
        raise PaginaInesperadaError(
            f"{portal.tribunal} {rota}: o eSAJ recusou as movimentações do processo {codigo_processo}.",
            tribunal=portal.tribunal,
            etapa=rota,
            url=resposta.url,
        )
    return resposta.text
