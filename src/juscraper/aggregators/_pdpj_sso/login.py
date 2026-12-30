"""Login no gov.br no Chrome da máquina, para capturar o token do PDPJ.

A pessoa faz o login na janela e o código só observa o tráfego por CDP direto:
a resposta do endpoint de token do SSO (access e refresh) e, como reserva, o
``Authorization`` das chamadas a ``*.pdpj.jus.br`` (só access). O navegador
abre como processo comum e o cliente CDP (:mod:`juscraper.core.cdp`) se liga à
porta de depuração sem precisar do Playwright, porque o captcha do gov.br
recusa navegador marcado como automatizado.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, NoReturn
from urllib.parse import urlparse

import jwt

from ...core.cdp import ErroCDP, JanelaFechadaCDP, PaginaCDP, TimeoutCDP, pagina_cdp
from ...core.navegador import SessaoDoNavegador, localizar_navegador
from ...core.thread_interrompivel import rodar_em_thread_interrompivel
from .credencial import CredencialPdpj, ler_exp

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
# Teto de cada navegacao do portal, em segundos.
TIMEOUT_NAVEGACAO = 30.0
# Intervalo entre conferências do laço de espera quando nenhum evento chega.
_PASSO_ESPERA = 0.5
_JANELA_FECHADA = "A janela do navegador foi fechada antes de o login terminar."


def obter_credencial_govbr(timeout: float = 300.0, navegador: str | None = None) -> CredencialPdpj:
    """Abre o portal de serviços do PDPJ, espera o login e devolve a credencial.

    Args:
        timeout: Segundos para a pessoa concluir o login.
        navegador: Executável do Chrome, Chromium ou Edge; ``None`` procura um instalado.

    Returns:
        Access token e, quando o SSO o entrega ao navegador, refresh token.

    Raises:
        NavegadorIndisponivelError: Quando não há navegador instalado, ou o informado não existe.
        RuntimeError: Quando a janela é fechada ou o prazo acaba sem token.
    """
    # Roda em thread interrompível para o Ctrl-C encerrar o navegador e devolver o
    # controle na hora, mesmo durante a abertura ou uma navegação lenta.
    sessao = SessaoDoNavegador()
    return rodar_em_thread_interrompivel(
        lambda: _obter_credencial(timeout, navegador, sessao),
        nome="govbr",
        ao_interromper=sessao.cancelar_e_fechar,
    )


def _obter_credencial(timeout: float, navegador: str | None, sessao: SessaoDoNavegador) -> CredencialPdpj:
    executavel = localizar_navegador(navegador, uso="o login pelo gov.br", parametro="auth_govbr(navegador=...)")
    with pagina_cdp(executavel, prefixo="juscraper-govbr-", sessao=sessao) as pagina:
        try:
            pagina.enviar("Page.enable")
            pagina.enviar("Network.enable")
        except JanelaFechadaCDP as exc:
            _levantar_fechamento(sessao.cancelar, exc)
        captura = _Captura(pagina)
        pagina.on("Network.requestWillBeSent", captura.ao_requisitar)
        pagina.on("Network.requestWillBeSentExtraInfo", captura.ao_enviar_cabecalhos_extras)
        pagina.on("Network.responseReceived", captura.ao_responder)
        pagina.on("Network.loadingFinished", captura.ao_terminar_carregamento)
        pagina.on("Network.loadingFailed", captura.ao_falhar_carregamento)
        inicio = time.monotonic()
        _navegar(pagina, _timeout_de_navegacao(inicio + timeout, inicio), TimeoutCDP, sessao.cancelar)
        return _esperar_credencial(pagina, captura, timeout, sessao.cancelar)


class _Captura:
    """Guarda o que os eventos ``Network.*`` do CDP veem.

    Os handlers só enfileiram ids de resposta prontos; o corpo é lido via
    ``Network.getResponseBody`` em :meth:`processar`, chamado pelo laço de espera.
    """

    def __init__(self, pagina: PaginaCDP) -> None:
        """Cria a captura vazia ligada a ``pagina`` para leitura de corpos de resposta."""
        self._pagina = pagina
        self.bearer: str | None = None
        self.credencial: CredencialPdpj | None = None
        self._posts_em_curso: set[str] = set()
        self._reqs_pdpj: set[str] = set()
        self._respostas_aguardando_corpo: set[str] = set()
        self._respostas_prontas: list[str] = []

    def ao_requisitar(self, params: dict[str, Any]) -> None:
        request_id = params.get("requestId")
        request = params.get("request")
        if not isinstance(request_id, str) or not isinstance(request, dict):
            return
        metodo = str(request.get("method", "")).upper()
        if metodo == "POST":
            self._posts_em_curso.add(request_id)
        else:
            self._posts_em_curso.discard(request_id)
        url = str(request.get("url", ""))
        host = urlparse(url).hostname or ""
        if host.endswith(_SUFIXO_PDPJ):
            self._reqs_pdpj.add(request_id)
            headers = request.get("headers")
            if isinstance(headers, Mapping):
                self._extrair_bearer(headers)
        else:
            self._reqs_pdpj.discard(request_id)

    def ao_enviar_cabecalhos_extras(self, params: dict[str, Any]) -> None:
        request_id = params.get("requestId")
        if not isinstance(request_id, str) or request_id not in self._reqs_pdpj:
            return
        headers = params.get("headers")
        if isinstance(headers, Mapping):
            self._extrair_bearer(headers)

    def ao_responder(self, params: dict[str, Any]) -> None:
        request_id = params.get("requestId")
        response = params.get("response")
        if not isinstance(request_id, str) or not isinstance(response, dict):
            return
        if request_id not in self._posts_em_curso:
            return
        url = str(response.get("url", ""))
        status = response.get("status")
        if urlparse(url).path.endswith(_CAMINHO_EMISSAO) and isinstance(status, int) and 200 <= status < 300:
            self._respostas_aguardando_corpo.add(request_id)

    def ao_terminar_carregamento(self, params: dict[str, Any]) -> None:
        request_id = self._encerrar_requisicao(params)
        if request_id is not None and request_id in self._respostas_aguardando_corpo:
            self._respostas_aguardando_corpo.discard(request_id)
            self._respostas_prontas.append(request_id)

    def ao_falhar_carregamento(self, params: dict[str, Any]) -> None:
        request_id = self._encerrar_requisicao(params)
        if request_id is not None:
            self._respostas_aguardando_corpo.discard(request_id)

    def _encerrar_requisicao(self, params: dict[str, Any]) -> str | None:
        request_id = params.get("requestId")
        if not isinstance(request_id, str):
            return None
        self._posts_em_curso.discard(request_id)
        self._reqs_pdpj.discard(request_id)
        return request_id

    def processar(self) -> None:
        while self._respostas_prontas:
            request_id = self._respostas_prontas.pop(0)
            dados = _corpo_json(self._pagina, request_id)
            access = dados.get("access_token")
            if isinstance(access, str) and access:
                refresh = dados.get("refresh_token")
                self.credencial = CredencialPdpj(access, refresh if isinstance(refresh, str) and refresh else None)

    def resultado(self) -> CredencialPdpj | None:
        if self.credencial is not None:
            return self.credencial
        return CredencialPdpj(self.bearer) if self.bearer is not None else None

    def _extrair_bearer(self, headers: Mapping[str, Any]) -> None:
        if self.bearer is not None:
            return
        valor = _cabecalho_authorization(headers)
        if not valor.lower().startswith("bearer "):
            return
        candidato = valor[7:].strip()
        # O front pode mandar ``Bearer undefined`` antes do login; so JWT conta.
        try:
            ler_exp(candidato)
        except jwt.InvalidTokenError:
            return
        self.bearer = candidato


def _cabecalho_authorization(headers: Mapping[str, Any]) -> str:
    for nome, valor in headers.items():
        if isinstance(nome, str) and nome.lower() == "authorization" and isinstance(valor, str):
            return valor
    return ""


def _corpo_json(pagina: PaginaCDP, request_id: str) -> dict[str, Any]:
    """Corpo JSON de uma resposta; corpo indisponível no navegador, ilegível ou não objeto vira ``{}``."""
    try:
        bruto = pagina.corpo_da_resposta(request_id)
    except JanelaFechadaCDP:
        raise
    except ErroCDP:
        return {}
    try:
        dados = json.loads(bruto)
    except ValueError:
        return {}
    return dados if isinstance(dados, dict) else {}


def _navegar(
    pagina: PaginaCDP,
    timeout: float,
    tolerado: type[ErroCDP],
    cancelar: threading.Event | None = None,
) -> None:
    """Abre a consulta do portal, tolerando só os erros da classe ``tolerado``.

    Na abertura, ``tolerado`` é :class:`TimeoutCDP`, para que falha de rede suba
    na hora; no reload, é :class:`ErroCDP`, porque um clique da pessoa aborta a
    navegação sem que o login tenha falhado.
    """
    try:
        pagina.navegar(PORTAL_CONSULTA, timeout=timeout)
    except JanelaFechadaCDP as exc:
        _levantar_fechamento(cancelar, exc)
    except tolerado as exc:
        # So a classe: uma mensagem de erro do navegador pode trazer a URL de
        # destino, que depois do SSO leva o ``code`` de autorizacao no fragmento.
        logger.debug("Navegacao da consulta nao terminou (%s); seguindo a espera.", type(exc).__name__)


def _timeout_de_navegacao(prazo: float, agora: float) -> float:
    """Timeout de uma navegação, em segundos: no máximo 30 s, e nunca além do prazo do login."""
    return max(min(prazo - agora, TIMEOUT_NAVEGACAO), 1.0)


@dataclass
class _Espera:
    """Estado do laço de :func:`_esperar_credencial` entre um passo e o seguinte."""

    pagina: PaginaCDP
    captura: _Captura
    prazo: float
    cancelar: threading.Event | None = None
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
        if urlparse(self.pagina.url).hostname != _HOST_PORTAL:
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
            _navegar(self.pagina, _timeout_de_navegacao(self.prazo, agora), ErroCDP, self.cancelar)


def _conferir_janela(pagina: PaginaCDP, cancelar: threading.Event | None) -> None:
    if cancelar is not None and cancelar.is_set():
        raise RuntimeError("Login no gov.br cancelado.")
    if pagina.fechada:
        raise RuntimeError(_JANELA_FECHADA)


def _levantar_fechamento(cancelar: threading.Event | None, exc: BaseException) -> NoReturn:
    if cancelar is not None and cancelar.is_set():
        raise RuntimeError("Login no gov.br cancelado.") from exc
    raise RuntimeError(_JANELA_FECHADA) from exc


def _aguardar(pagina: PaginaCDP, cancelar: threading.Event | None = None) -> None:
    try:
        pagina.aguardar(_PASSO_ESPERA)
    except JanelaFechadaCDP as exc:
        _levantar_fechamento(cancelar, exc)


def _esperar_credencial(
    pagina: PaginaCDP,
    captura: _Captura,
    timeout: float,
    cancelar: threading.Event | None,
) -> CredencialPdpj:
    espera = _Espera(pagina, captura, time.monotonic() + timeout, cancelar)
    while time.monotonic() < espera.prazo:
        _conferir_janela(pagina, cancelar)
        pagina.despachar_eventos()
        try:
            captura.processar()
        except JanelaFechadaCDP as exc:
            _levantar_fechamento(cancelar, exc)
        credencial = espera.credencial_pronta(time.monotonic())
        if credencial is not None:
            return credencial
        _aguardar(pagina, cancelar)
    raise RuntimeError(
        f"O login no gov.br nao terminou em {timeout:.0f}s ou o portal nao expos o token. "
        "Tente de novo com um timeout maior, ou copie o token do devtools e use auth(token)."
    )
