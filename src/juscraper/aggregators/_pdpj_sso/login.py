"""Login no gov.br no Chrome da máquina, para capturar o token do PDPJ.

A pessoa faz o login na janela e o código só observa o tráfego: a resposta do
endpoint de token do SSO (access e refresh) e, como reserva, o ``Authorization``
das chamadas a ``*.pdpj.jus.br`` (só access). O navegador abre como processo
comum e o Playwright só se conecta por CDP, porque o captcha do gov.br recusa
navegador lançado pelo ``launch()`` do Playwright, marcado como automatizado
(:mod:`juscraper.core.navegador`).
"""
from __future__ import annotations

import logging
import subprocess  # nosec B404
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import jwt

from ...core.exceptions import ExtraAusenteError, importando_extra
from ...core.navegador import abrir_navegador, encerrar_navegador, localizar_navegador
from ...core.thread_interrompivel import rodar_em_thread_interrompivel
from .credencial import CredencialPdpj, ler_exp

if TYPE_CHECKING:  # pragma: no cover - so o verificador de tipos le este bloco
    # So para anotar: o Playwright e dependencia opcional, importada em ``_obter_credencial``.
    from playwright.sync_api import Page, Request, Response

logger = logging.getLogger(__name__)

PORTAL_CONSULTA = "https://portaldeservicos.pdpj.jus.br/consulta"
_HOST_PORTAL = "portaldeservicos.pdpj.jus.br"
_SUFIXO_PDPJ = ".pdpj.jus.br"
# Caminho do endpoint do SSO que emite o access token.
_CAMINHO_EMISSAO = "/protocol/openid-connect/token"
# Depois de voltar ao portal, a pagina ainda troca o ``code`` pelo token; o
# reload antes disso interromperia a troca.
ESPERA_ANTES_DO_RELOAD = 3.0
# Com o access token em maos, quanto esperar pela resposta do endpoint de
# token, que traz tambem o refresh.
ESPERA_PELO_REFRESH = 5.0
# Teto de cada navegacao do portal, em segundos (o default do Playwright).
TIMEOUT_NAVEGACAO = 30.0
_JANELA_FECHADA = "A janela do navegador foi fechada antes de o login terminar."


def obter_credencial_govbr(timeout: float = 300.0, navegador: str | None = None) -> CredencialPdpj:
    """Abre o portal de serviços do PDPJ, espera o login e devolve a credencial.

    Args:
        timeout: Segundos para a pessoa concluir o login.
        navegador: Executável do Chrome, Chromium ou Edge; ``None`` procura um instalado.

    Returns:
        Access token e, quando o SSO o entrega ao navegador, refresh token.

    Raises:
        ExtraAusenteError: Quando o Playwright não está instalado (extra ``juscraper[navegador]``).
        RuntimeError: Quando não há navegador, a janela é fechada ou o prazo acaba sem token.
    """
    # O Playwright sincrono exige uma thread sem o loop ativo do Jupyter. No
    # Ctrl-C, o navegador e encerrado daqui mesmo: o worker pode estar preso num ``goto``.
    sessao = _SessaoLogin()
    return rodar_em_thread_interrompivel(
        lambda: _obter_credencial(timeout, navegador, sessao),
        nome="govbr",
        ao_interromper=sessao.cancelar_e_fechar,
    )


class _SessaoLogin:
    """Estado que o chamador divide com o worker: o pedido de cancelamento e o navegador aberto."""

    def __init__(self) -> None:
        self.cancelar = threading.Event()
        self.processo: subprocess.Popen[bytes] | None = None

    def cancelar_e_fechar(self) -> None:
        self.cancelar.set()
        # So ``terminate``, sem esperar: quem cancela quer o controle de volta ja.
        # Com o navegador fechado, a chamada do Playwright em que o worker estiver
        # falha e o worker termina.
        if self.processo is not None and self.processo.poll() is None:
            self.processo.terminate()


def _obter_credencial(timeout: float, navegador: str | None, sessao: _SessaoLogin) -> CredencialPdpj:
    # Import tardio: o Playwright e dependencia opcional, do extra ``navegador``.
    with importando_extra(ExtraAusenteError(
        "playwright",
        "navegador",
        uso="o login pelo gov.br",
        complemento="Ou passe um token já obtido em `auth(token)` ou na variável PDPJ_JWT.",
    )):
        from playwright import sync_api as playwright  # noqa: PLC0415 - extra [navegador]

    executavel = localizar_navegador(navegador)
    # ``ignore_cleanup_errors``: no Windows, processos filhos do navegador podem
    # segurar arquivos do perfil por um instante, e o erro da limpeza trocaria a
    # credencial ja obtida por uma excecao.
    with tempfile.TemporaryDirectory(prefix="juscraper-govbr-", ignore_cleanup_errors=True) as diretorio:
        processo, porta = abrir_navegador(executavel, Path(diretorio), sessao)
        try:
            with playwright.sync_playwright() as pw:
                browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{porta}")
                context = browser.contexts[0]
                captura = _Captura(erros_de_leitura=(playwright.Error,))
                context.on("request", captura.ao_requisitar)
                context.on("response", captura.ao_responder)
                page = context.pages[0] if context.pages else context.new_page()
                inicio = time.monotonic()
                _navegar(page, _timeout_de_navegacao(inicio + timeout, inicio), playwright.TimeoutError)
                return _esperar_credencial(page, captura, timeout, sessao.cancelar, playwright.Error)
        finally:
            encerrar_navegador(processo)


class _Captura:
    """Guarda o que as escutas do navegador veem.

    Os handlers só enfileiram, para não bloquear o despacho de eventos do Playwright
    síncrono; o corpo é lido em :meth:`processar`, chamado pelo laço de espera.
    """

    def __init__(self, erros_de_leitura: tuple[type[Exception], ...] = ()) -> None:
        """Cria a captura vazia; ``erros_de_leitura`` soma ao ``ValueError`` os erros de leitura do corpo ignorados."""
        self.bearer: str | None = None
        self.credencial: CredencialPdpj | None = None
        self._respostas_token: list[Response] = []
        self._erros_de_leitura: tuple[type[Exception], ...] = (ValueError, *erros_de_leitura)

    def ao_requisitar(self, request: Request) -> None:
        if self.bearer is not None:
            return
        host = urlparse(request.url).hostname or ""
        if not host.endswith(_SUFIXO_PDPJ):
            return
        valor = request.headers.get("authorization", "")
        if not valor.lower().startswith("bearer "):
            return
        candidato = valor[7:].strip()
        # O front pode mandar ``Bearer undefined`` antes do login; so JWT conta.
        try:
            ler_exp(candidato)
        except jwt.InvalidTokenError:
            return
        self.bearer = candidato

    def ao_responder(self, response: Response) -> None:
        if urlparse(response.url).path.endswith(_CAMINHO_EMISSAO) and response.request.method == "POST":
            self._respostas_token.append(response)

    def processar(self) -> None:
        while self._respostas_token:
            dados = _corpo_json(self._respostas_token.pop(0), self._erros_de_leitura)
            access = dados.get("access_token")
            if isinstance(access, str) and access:
                self.credencial = CredencialPdpj(access, dados.get("refresh_token") or None)

    def resultado(self) -> CredencialPdpj | None:
        if self.credencial is not None:
            return self.credencial
        return CredencialPdpj(self.bearer) if self.bearer is not None else None


def _corpo_json(response: Response, erros: tuple[type[Exception], ...]) -> dict[str, Any]:
    """Corpo JSON de uma resposta bem-sucedida; resposta de erro, corpo ilegível ou não objeto vira ``{}``."""
    if not response.ok:
        return {}
    try:
        dados = response.json()
    except erros:
        return {}
    return dados if isinstance(dados, dict) else {}


def _navegar(page: Page, timeout_ms: float, tolerado: type[BaseException]) -> None:
    """Abre a consulta do portal, tolerando só os erros da classe ``tolerado``.

    Na abertura, ``tolerado`` é o timeout do Playwright, para que falha de rede suba
    na hora; no reload, é o ``Error`` base, porque um clique da pessoa aborta o ``goto``
    sem que o login tenha falhado.
    """
    try:
        page.goto(PORTAL_CONSULTA, wait_until="domcontentloaded", timeout=timeout_ms)
    except Exception as exc:
        if page.is_closed():
            raise RuntimeError(_JANELA_FECHADA) from exc
        if not isinstance(exc, tolerado):
            raise
        # So a classe: a mensagem do Playwright traz a URL de destino, que depois
        # do SSO pode ser a do portal com o ``code`` de autorizacao no fragmento.
        logger.debug("Navegacao da consulta nao terminou (%s); seguindo a espera.", type(exc).__name__)


def _timeout_de_navegacao(prazo: float, agora: float) -> float:
    """Timeout de um ``goto`` em ms: no máximo 30 s, e nunca além do prazo do login."""
    return max(min(prazo - agora, TIMEOUT_NAVEGACAO), 1.0) * 1000


@dataclass
class _Espera:
    """Estado do laço de :func:`_esperar_credencial` entre um passo e o seguinte."""

    page: Page
    captura: _Captura
    prazo: float
    erro_no_reload: type[BaseException]
    saiu_do_portal: bool = False
    voltou_em: float | None = None
    recarregou: bool = False
    token_desde: float | None = None

    def credencial_pronta(self, agora: float) -> CredencialPdpj | None:
        """A credencial a devolver neste passo, ou ``None`` para seguir esperando.

        Só com o access token, espera ``ESPERA_PELO_REFRESH`` pelo refresh antes de devolver.
        """
        credencial = self.captura.credencial
        if credencial is not None and credencial.refresh_token is not None:
            return credencial
        resultado = self.captura.resultado()
        if resultado is None:
            self._acompanhar_portal(agora)
            return None
        if self.token_desde is None:
            self.token_desde = agora
        return resultado if agora - self.token_desde >= ESPERA_PELO_REFRESH else None

    def _acompanhar_portal(self, agora: float) -> None:
        if urlparse(self.page.url).hostname != _HOST_PORTAL:
            self.saiu_do_portal = True
            return
        if not self.saiu_do_portal or self.recarregou:
            return
        # De volta ao portal depois do login e sem token visto: o reload na
        # /consulta dispara as chamadas autenticadas que expoem o token.
        if self.voltou_em is None:
            self.voltou_em = agora
        if agora - self.voltou_em >= ESPERA_ANTES_DO_RELOAD:
            self.recarregou = True
            _navegar(self.page, _timeout_de_navegacao(self.prazo, agora), self.erro_no_reload)


def _conferir_janela(page: Page, cancelar: threading.Event | None) -> None:
    if cancelar is not None and cancelar.is_set():
        raise RuntimeError("Login no gov.br cancelado.")
    if page.is_closed():
        raise RuntimeError(_JANELA_FECHADA)


def _aguardar(page: Page) -> None:
    try:
        page.wait_for_timeout(500)
    except Exception as exc:
        if page.is_closed():
            raise RuntimeError(_JANELA_FECHADA) from exc
        raise


def _esperar_credencial(
    page: Page,
    captura: _Captura,
    timeout: float,
    cancelar: threading.Event | None,
    erro_no_reload: type[BaseException],
) -> CredencialPdpj:
    espera = _Espera(page, captura, time.monotonic() + timeout, erro_no_reload)
    while time.monotonic() < espera.prazo:
        _conferir_janela(page, cancelar)
        captura.processar()
        credencial = espera.credencial_pronta(time.monotonic())
        if credencial is not None:
            return credencial
        _aguardar(page)
    raise RuntimeError(
        f"O login no gov.br nao terminou em {timeout:.0f}s ou o portal nao expos o token. "
        "Tente de novo com um timeout maior, ou copie o token do devtools e use auth(token)."
    )
