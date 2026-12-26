"""Cliente enxuto do Chrome DevTools Protocol (CDP) sobre WebSocket.

Conecta diretamente à porta de depuração de um Chrome, Chromium ou Edge já
instalado na máquina (aberto por :mod:`juscraper.core.navegador`), sem precisar
do Playwright nem do driver Node. Descobre a aba pelo endpoint HTTP
``/json/list`` (ou abre uma com ``PUT /json/new?about:blank``) e fala JSON-RPC
pelo WebSocket síncrono de ``websockets``.
"""
from __future__ import annotations

import base64
import itertools
import json
import subprocess  # nosec B404  # apenas para anotar o Popen vindo de core.navegador
import tempfile
import time
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import requests
from websockets.exceptions import ConnectionClosed, WebSocketException
from websockets.sync.client import ClientConnection, connect

from .corpo_json import corpo_json
from .navegador import SessaoDoNavegador, abrir_navegador, encerrar_navegador
from .sessao import nova_sessao

# Intervalo entre consultas a ``/json/list`` logo após o navegador publicar a porta.
_INTERVALO_CONSULTA_ALVOS = 0.05
# Prazo padrão de conexão HTTP/WebSocket ao servidor CDP local.
TIMEOUT_CONEXAO_CDP = 15.0
# Prazo padrão de um comando CDP avulso.
TIMEOUT_COMANDO_CDP = 30.0

HandlerEventoCDP = Callable[[dict[str, Any]], None]


class ErroCDP(Exception):
    """Erro do protocolo Chrome DevTools (CDP) ou da comunicação com o navegador."""


class ErroComandoCDP(ErroCDP):
    """O navegador devolveu erro para um comando CDP (campo ``error`` da resposta)."""

    def __init__(self, metodo: str, mensagem: str, codigo: int | None = None) -> None:
        """Registra o método, a mensagem e o código de erro devolvidos pelo navegador."""
        self.metodo = metodo
        self.codigo = codigo
        detalhe = f" ({codigo})" if codigo is not None else ""
        super().__init__(f"Comando CDP {metodo} falhou{detalhe}: {mensagem}")


class ErroNavegacaoCDP(ErroCDP):
    """A navegação falhou no navegador (por exemplo, ``net::ERR_NAME_NOT_RESOLVED`` ou ``net::ERR_ABORTED``)."""

    def __init__(self, erro: str) -> None:
        """Registra o código ``errorText`` devolvido por ``Page.navigate``."""
        self.erro = erro
        super().__init__(f"Navegação falhou no navegador: {erro}")


class TimeoutCDP(ErroCDP):
    """Um comando ou evento CDP não terminou dentro do prazo."""


class JanelaFechadaCDP(ErroCDP):
    """A aba ou a janela do navegador fechou (WebSocket encerrado ou ``Inspector.detached``)."""


class PaginaCDP:
    """Conexão síncrona por CDP com uma aba do navegador (target ``/devtools/page/...``).

    Envia comandos (:meth:`enviar`), navega (:meth:`navegar`), observa eventos
    (:meth:`on` e :meth:`aguardar`), acompanha a URL atual (:attr:`url`), lê
    corpos de resposta (:meth:`corpo_da_resposta`) e detecta o fechamento da
    aba ou da janela (:attr:`fechada`).
    """

    def __init__(self, conexao: ClientConnection, url_inicial: str = "") -> None:
        """Envolve uma conexão WebSocket já aberta com a aba."""
        self._ws = conexao
        self._proximo_id = itertools.count(1)
        self._handlers: dict[str, list[HandlerEventoCDP]] = defaultdict(list)
        self._fila_eventos: deque[tuple[str, dict[str, Any]]] = deque()
        self._fechada = False
        self._url = url_inicial
        self._frame_principal: str | None = None

    @classmethod
    @contextmanager
    def conectar(cls, ws_url: str, *, timeout: float = TIMEOUT_CONEXAO_CDP, url_inicial: str = "") -> Iterator[Self]:
        """Abre a conexão WebSocket com ``ws_url`` (sem proxy e sem teto de tamanho de quadro)."""
        with ExitStack() as pilha:
            try:
                conexao = pilha.enter_context(
                    connect(
                        ws_url,
                        max_size=None,
                        open_timeout=timeout,
                        close_timeout=2,
                        proxy=None,
                    )
                )
            except (WebSocketException, OSError) as exc:
                raise ErroCDP(f"Não foi possível conectar ao WebSocket CDP: {exc}") from exc
            pagina = cls(conexao, url_inicial=url_inicial)
            pilha.callback(pagina.fechar)
            yield pagina

    @property
    def url(self) -> str:
        """Última URL conhecida do quadro principal da aba."""
        return self._url

    @property
    def fechada(self) -> bool:
        """``True`` depois que a aba desconectou, fechou ou teve :meth:`fechar` chamado."""
        return self._fechada

    def on(self, metodo: str, handler: HandlerEventoCDP) -> None:
        """Registra ``handler`` para receber os parâmetros de cada evento CDP ``metodo``."""
        self._handlers[metodo].append(handler)

    def enviar(
        self,
        metodo: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float = TIMEOUT_COMANDO_CDP,
    ) -> dict[str, Any]:
        """Envia o comando CDP ``metodo`` e devolve o objeto ``result``.

        Eventos recebidos enquanto a resposta não chega ficam na fila interna
        para :meth:`despachar_eventos`, sem perder nenhum evento nem reentrar
        nos handlers.
        """
        if self._fechada:
            raise JanelaFechadaCDP("A aba já foi fechada.")
        cmd_id = next(self._proximo_id)
        payload: dict[str, Any] = {"id": cmd_id, "method": metodo}
        if params:
            payload["params"] = params
        try:
            self._ws.send(json.dumps(payload))
        except (ConnectionClosed, OSError) as exc:
            self._fechada = True
            raise JanelaFechadaCDP("A conexão CDP com a aba foi encerrada.") from exc

        prazo = time.monotonic() + timeout
        while time.monotonic() < prazo:
            msg = self._ler_mensagem(prazo)
            if msg is None:
                break
            if "id" in msg:
                if msg["id"] == cmd_id:
                    return _extrair_resultado(metodo, msg)
                continue
            self._registrar_evento(msg)
            if self._fechada:
                raise JanelaFechadaCDP("A aba foi desconectada durante o comando CDP.")
        raise TimeoutCDP(f"O comando CDP {metodo} não respondeu em {timeout:.1f}s.")

    def navegar(self, url: str, *, timeout: float = TIMEOUT_COMANDO_CDP) -> None:
        """Navega a aba para ``url`` e espera ``Page.domContentEventFired`` até ``timeout`` segundos."""
        prazo = time.monotonic() + timeout
        eventos_antes = len(self._fila_eventos)
        resultado = self.enviar("Page.navigate", {"url": url}, timeout=timeout)
        erro = resultado.get("errorText")
        if isinstance(erro, str) and erro:
            raise ErroNavegacaoCDP(erro)
        frame_id = resultado.get("frameId")
        if isinstance(frame_id, str) and self._frame_principal is None:
            self._frame_principal = frame_id
        # Navegação no mesmo documento (por exemplo, mudança só no fragmento) não emite loaderId nem DOMContentLoaded.
        if "loaderId" not in resultado:
            self._url = url
            return
        if any(metodo == "Page.domContentEventFired" for metodo, _ in list(self._fila_eventos)[eventos_antes:]):
            return
        self._esperar_dom_content_loaded(prazo, timeout)

    def corpo_da_resposta(self, request_id: str, *, timeout: float = 10.0) -> bytes:
        """Lê o corpo da resposta de ``request_id`` via ``Network.getResponseBody``."""
        dados = self.enviar("Network.getResponseBody", {"requestId": request_id}, timeout=timeout)
        corpo = dados.get("body", "")
        if not isinstance(corpo, str):
            return b""
        if dados.get("base64Encoded"):
            return base64.b64decode(corpo)
        return corpo.encode("utf-8")

    def despachar_eventos(self) -> None:
        """Entrega todos os eventos acumulados na fila aos handlers registrados em :meth:`on`."""
        while self._fila_eventos:
            metodo, params = self._fila_eventos.popleft()
            for handler in list(self._handlers.get(metodo, ())):
                handler(params)

    def aguardar(self, segundos: float) -> None:
        """Aguarda eventos CDP por até ``segundos`` e despacha os que chegarem.

        Volta assim que pelo menos um evento chega (drenando também os demais já
        prontos no buffer) ou quando ``segundos`` se esgota. Se a aba ou a
        janela fechar, levanta :class:`JanelaFechadaCDP`.
        """
        if self._fechada:
            raise JanelaFechadaCDP("A aba já foi fechada.")
        if not self._fila_eventos:
            prazo = time.monotonic() + max(segundos, 0.0)
            while time.monotonic() < prazo and not self._fila_eventos:
                msg = self._ler_mensagem(prazo)
                if msg is None:
                    break
                self._registrar_evento(msg)
                if self._fechada:
                    raise JanelaFechadaCDP("A aba foi desconectada.")
            if self._fila_eventos and not self._fechada:
                self._drenar_imediatas()
        self.despachar_eventos()

    def fechar(self) -> None:
        """Fecha a conexão WebSocket com a aba."""
        self._fechada = True
        with suppress(ConnectionClosed, OSError):
            self._ws.close()

    def __enter__(self) -> Self:
        """Devolve a própria página."""
        return self

    def __exit__(
        self, tipo: type[BaseException] | None, erro: BaseException | None, rastro: TracebackType | None
    ) -> None:
        """Fecha a conexão WebSocket."""
        self.fechar()

    def _esperar_dom_content_loaded(self, prazo: float, timeout: float) -> None:
        while time.monotonic() < prazo:
            msg = self._ler_mensagem(prazo)
            if msg is None:
                break
            metodo = self._registrar_evento(msg)
            if self._fechada:
                raise JanelaFechadaCDP("A aba fechou durante a navegação.")
            if metodo == "Page.domContentEventFired":
                return
        raise TimeoutCDP(f"A navegação não chegou a domcontentloaded em {timeout:.1f}s.")

    def _drenar_imediatas(self) -> None:
        while not self._fechada:
            msg = self._ler_mensagem_sem_espera()
            if msg is None:
                return
            self._registrar_evento(msg)

    def _ler_mensagem(self, prazo: float) -> dict[str, Any] | None:
        restante = prazo - time.monotonic()
        if restante <= 0:
            return None
        return self._receber_json(restante)

    def _ler_mensagem_sem_espera(self) -> dict[str, Any] | None:
        return self._receber_json(0)

    def _receber_json(self, timeout: float) -> dict[str, Any] | None:
        try:
            bruto = self._ws.recv(timeout=timeout)
        except TimeoutError:
            return None
        except (ConnectionClosed, OSError) as exc:
            self._fechada = True
            raise JanelaFechadaCDP("A conexão CDP com a aba foi encerrada.") from exc
        try:
            dados = json.loads(bruto)
        except ValueError:
            return {}
        return dados if isinstance(dados, dict) else {}

    def _registrar_evento(self, msg: dict[str, Any]) -> str | None:
        metodo = msg.get("method")
        if not isinstance(metodo, str):
            return None
        params_brutos = msg.get("params")
        params: dict[str, Any] = params_brutos if isinstance(params_brutos, dict) else {}
        self._atualizar_estado(metodo, params)
        self._fila_eventos.append((metodo, params))
        return metodo

    def _atualizar_estado(self, metodo: str, params: dict[str, Any]) -> None:
        if metodo == "Inspector.detached":
            self._fechada = True
            return
        if metodo == "Page.frameNavigated":
            self._atualizar_frame_navegado(params)
            return
        if metodo == "Page.navigatedWithinDocument":
            self._atualizar_navegacao_interna(params)

    def _atualizar_frame_navegado(self, params: dict[str, Any]) -> None:
        frame = params.get("frame")
        if not isinstance(frame, dict) or "parentId" in frame:
            return
        if isinstance(frame.get("id"), str):
            self._frame_principal = frame["id"]
        if isinstance(frame.get("url"), str):
            self._url = frame["url"]

    def _atualizar_navegacao_interna(self, params: dict[str, Any]) -> None:
        url = params.get("url")
        if not isinstance(url, str):
            return
        if self._frame_principal is None or params.get("frameId") == self._frame_principal:
            self._url = url


def _extrair_resultado(metodo: str, msg: dict[str, Any]) -> dict[str, Any]:
    if "error" in msg:
        erro = msg["error"]
        if isinstance(erro, dict):
            codigo = erro.get("code")
            raise ErroComandoCDP(metodo, str(erro.get("message", erro)), codigo if isinstance(codigo, int) else None)
        raise ErroComandoCDP(metodo, str(erro))
    resultado = msg.get("result")
    return resultado if isinstance(resultado, dict) else {}


def _conferir_processo(processo: subprocess.Popen[bytes], sessao: SessaoDoNavegador) -> None:
    if sessao.cancelar.is_set():
        raise RuntimeError("Abertura do navegador cancelada.")
    if processo.poll() is not None:
        raise RuntimeError(f"O navegador fechou antes de abrir a conexao CDP (codigo {processo.returncode}).")


def _extrair_ws_e_url(alvo: object) -> tuple[str, str] | None:
    if not isinstance(alvo, dict):
        return None
    ws_url = alvo.get("webSocketDebuggerUrl")
    if not isinstance(ws_url, str) or not ws_url:
        return None
    url = alvo.get("url")
    return ws_url, url if isinstance(url, str) else ""


def _primeiro_alvo_de_pagina(alvos: list[Any]) -> tuple[str, str] | None:
    for alvo in alvos:
        if isinstance(alvo, dict) and alvo.get("type") == "page":
            encontrado = _extrair_ws_e_url(alvo)
            if encontrado is not None:
                return encontrado
    return None


def _criar_alvo_de_pagina(http: requests.Session, base: str, timeout: float) -> tuple[str, str] | None:
    try:
        resp = http.put(f"{base}/json/new?about:blank", timeout=max(timeout, 0.1))
    except (requests.ConnectionError, requests.Timeout):
        return None
    if not resp.ok:
        return None
    return _extrair_ws_e_url(corpo_json(resp))


def _consultar_alvo_de_pagina(http: requests.Session, base: str, timeout: float) -> tuple[str, str] | None:
    try:
        resp = http.get(f"{base}/json/list", timeout=max(timeout, 0.1))
    except (requests.ConnectionError, requests.Timeout):
        return None
    if not resp.ok:
        return None
    alvos = corpo_json(resp)
    if not isinstance(alvos, list):
        return None
    encontrado = _primeiro_alvo_de_pagina(alvos)
    if encontrado is not None:
        return encontrado
    return _criar_alvo_de_pagina(http, base, timeout)


def _descobrir_pagina(
    porta: int,
    processo: subprocess.Popen[bytes],
    sessao: SessaoDoNavegador,
    *,
    timeout: float,
) -> tuple[str, str]:
    base = f"http://127.0.0.1:{porta}"
    prazo = time.monotonic() + timeout
    with nova_sessao() as http:
        # Loopback local: variáveis de proxy do ambiente não devem interceptar o CDP.
        http.trust_env = False
        while time.monotonic() < prazo:
            _conferir_processo(processo, sessao)
            alvo = _consultar_alvo_de_pagina(http, base, min(prazo - time.monotonic(), 5.0))
            if alvo is not None:
                return alvo
            sessao.cancelar.wait(_INTERVALO_CONSULTA_ALVOS)
    raise RuntimeError(f"O navegador nao respondeu no endpoint CDP em {timeout:.0f}s.")


@contextmanager
def pagina_cdp(
    executavel: str,
    *,
    prefixo: str,
    sessao: SessaoDoNavegador,
    timeout_conexao: float = TIMEOUT_CONEXAO_CDP,
) -> Iterator[PaginaCDP]:
    """Abre o navegador num perfil temporário e entrega a primeira aba ligada por CDP direto.

    Na saída, fecha o WebSocket, encerra o navegador e apaga o perfil, nessa ordem.

    Args:
        executavel: Caminho devolvido por :func:`~juscraper.core.navegador.localizar_navegador`.
        prefixo: Prefixo da pasta do perfil temporário.
        sessao: Recebe o processo, para o cancelamento de quem chama fechá-lo.
        timeout_conexao: Prazo em segundos para descobrir a aba e abrir o WebSocket.
    """
    # ``ignore_cleanup_errors``: no Windows, processos filhos do navegador podem
    # segurar arquivos do perfil por um instante, e o erro da limpeza trocaria o
    # resultado já obtido por uma exceção.
    with tempfile.TemporaryDirectory(prefix=prefixo, ignore_cleanup_errors=True) as diretorio:
        processo, porta = abrir_navegador(executavel, Path(diretorio), sessao)
        try:
            ws_url, url_inicial = _descobrir_pagina(porta, processo, sessao, timeout=timeout_conexao)
            with PaginaCDP.conectar(ws_url, timeout=timeout_conexao, url_inicial=url_inicial) as pagina:
                yield pagina
        finally:
            encerrar_navegador(processo)
