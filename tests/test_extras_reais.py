"""Os extras opcionais de verdade, sem os falsos do resto da suíte.

A suíte offline simula cada extra (``extra_ausente``, ``txtcaptcha_falso``, o
``curl_cffi`` falso dos testes ``tls_real``), então passaria igual com qualquer
versão deles instalada. Estes testes usam o pacote instalado na parte da API
que ``src/`` chama, sem rede: o ``curl_cffi`` conversa com um servidor em
``127.0.0.1``, em HTTP/1.1 e em HTTP/2 sobre TLS (o ``h2`` do extra ``dev``,
com o certificado de ``tests/fixtures/tls/``), o Playwright sobe o driver sem
abrir navegador e o ``txtcaptcha`` recebe a chamada de ``decifrar_captcha``
conferida contra a assinatura de
``decrypt`` (ler a imagem baixaria o modelo).

Sem o extra, o teste pula; com ``JUSCRAPER_EXIGE_EXTRAS=1``, como na perna
``pytest (py3.11, pisos das dependências)`` do ``tests.yml``, a falta reprova.
"""
from __future__ import annotations

import functools
import gzip
import importlib
import inspect
import os
import socket
import ssl
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType

import h2.config
import h2.connection
import h2.events
import pytest
import requests
from h2.errors import ErrorCodes

from juscraper.core.captcha import decifrar_captcha
from juscraper.core.exceptions import NavegadorIndisponivelError
from juscraper.core.http import HTTPScraper, conexao_fechada_pelo_servidor
from juscraper.core.tls import TLSNavegadorAdapter
from juscraper.core.waf import obter_waf_token
from tests._extras_reais import EXIGE_EXTRAS, MODULO_DO_EXTRA
from tests._helpers import ConexaoLocal, cortar_o_corpo, responder_ok, servidor_local


def _extra(nome: str) -> ModuleType:
    if os.environ.get(EXIGE_EXTRAS) == "1":
        return importlib.import_module(MODULO_DO_EXTRA[nome])
    modulo: ModuleType = pytest.importorskip(MODULO_DO_EXTRA[nome], reason=f"extra juscraper[{nome}] não instalado")
    return modulo


# O fim do teste que usa o portal: solta o pedido /lento, que espera por ele (no máximo 1 s).
_PORTAL_FECHADO = threading.Event()


class _Portal(BaseHTTPRequestHandler):
    def do_CONNECT(self) -> None:
        """O portal como proxy que recusa o túnel por falta de credencial."""
        self.send_response(407)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        if self.path.endswith("/lento"):  # pedido direto ou pelo portal como proxy
            _PORTAL_FECHADO.wait(1)
        corpo = (
            b"nao e gzip" if self.path == "/corrompido"
            else gzip.compress(f"cookie={self.headers.get('Cookie')}".encode())
        )
        self.send_response(200)
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Set-Cookie", "sessao=abc; Path=/")
        self.send_header("X-Portal", "1")
        self.send_header("X-Eco", str(self.headers.get("X-Origem")))
        try:
            self.end_headers()
            self.wfile.write(corpo)
        except (BrokenPipeError, ConnectionResetError):
            pass  # o pedido /lento: o cliente desistiu pelo timeout

    def log_message(self, *_args: object) -> None:
        pass


@pytest.fixture
def portal() -> Iterator[str]:
    _PORTAL_FECHADO.clear()
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Portal)
    servidor.daemon_threads = True
    # O ``shutdown`` espera o laço notar o pedido de parada: com o intervalo padrão, 0,5 s por teste.
    threading.Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{servidor.server_address[1]}"
    finally:
        _PORTAL_FECHADO.set()
        servidor.shutdown()
        servidor.server_close()


@pytest.fixture
def sessao_tls(tls_real) -> Iterator[requests.Session]:  # noqa: ARG001 - o adapter monta de verdade
    _extra("tls")
    sessao = requests.Session()
    adapter = TLSNavegadorAdapter(tribunal="TRF3")
    sessao.mount("http://", adapter)
    sessao.mount("https://", adapter)
    try:
        yield sessao
    finally:
        sessao.close()


def test_tls_navegador_com_o_curl_cffi_instalado(portal, sessao_tls):
    # O cabeçalho do pedido chega ao portal, e o corpo em gzip sai descomprimido.
    primeira = sessao_tls.get(f"{portal}/", timeout=(5, 5), headers={"X-Origem": "juscraper"})
    assert (primeira.status_code, primeira.text, primeira.headers["X-Portal"]) == (200, "cookie=None", "1")
    assert primeira.headers["X-Eco"] == "juscraper"
    # O cookie fica na sessão do curl_cffi e volta no pedido seguinte.
    assert sessao_tls.get(f"{portal}/", timeout=(5, 5)).text == "cookie=sessao=abc"


def _conectar(endereco: tuple[str, int]) -> socket.socket | None:
    """O socket conectado a ``endereco``, ou ``None`` se o SYN ficar sem resposta por 0,3 s."""
    try:
        return socket.create_connection(endereco, timeout=0.3)
    except TimeoutError:
        return None


@pytest.fixture
def porta_muda() -> Iterator[str]:
    """URL de uma porta de ``127.0.0.1`` em que a conexão não se abre nem é recusada.

    No macOS, o socket em ``bind()`` sem ``listen()`` deixa o SYN sem resposta;
    no Linux, que recusa nesse caso, o socket em ``listen()`` com a fila de
    aceite cheia descarta o SYN. Endereço não roteável sairia da máquina.
    """
    servidor = socket.socket()
    servidor.bind(("127.0.0.1", 0))
    endereco = servidor.getsockname()
    na_fila: list[socket.socket] = []
    try:
        try:
            muda = _conectar(endereco) is None
        except ConnectionRefusedError:
            servidor.listen(0)
            muda = False
            for _ in range(16):
                cliente = _conectar(endereco)
                if cliente is None:
                    muda = True
                    break
                na_fila.append(cliente)
        assert muda, "nenhum jeito de deixar uma conexão local sem resposta neste sistema"
        yield f"http://127.0.0.1:{endereco[1]}/"
    finally:
        for cliente in na_fila:
            cliente.close()
        servidor.close()


def test_tls_navegador_traduz_os_erros_do_curl_cffi_instalado(portal, porta_muda, sessao_tls):
    # Cada falha sai na exceção que o adapter padrão do requests levantaria, e não numa subclasse.
    curto, folgado = (0.2, 0.2), (5, 5)  # prazo curto só onde o timeout é o esperado
    casos = [
        (porta_muda, {}, curto, requests.ConnectTimeout),
        (f"{portal}/lento", {}, curto, requests.ReadTimeout),
        # Porta privilegiada, que nenhum teste ocupa: a conexão é recusada.
        ("http://127.0.0.1:1/", {}, folgado, requests.ConnectionError),
        (f"{portal}/", {"http": "http://127.0.0.1:1"}, folgado, requests.exceptions.ProxyError),
        (f"{portal}/", {"http": porta_muda.rstrip("/")}, curto, requests.exceptions.ProxyError),
        # O portal como proxy recusa o túnel com 407.
        ("https://portal.invalid/", {"https": portal}, folgado, requests.exceptions.ProxyError),
        # O proxy que conecta e não responde é leitura, como no requests.
        ("http://portal.invalid/lento", {"http": portal}, curto, requests.ReadTimeout),
        (f"{portal}/corrompido", {}, folgado, requests.exceptions.ContentDecodingError),
    ]
    for url, proxies, prazo, esperada in casos:
        with pytest.raises(requests.RequestException) as info:
            sessao_tls.get(url, timeout=prazo, proxies=proxies)
        assert type(info.value) is esperada, url


def test_tls_navegador_usa_o_proxy_do_ambiente_so_quando_o_requests_usaria(portal, sessao_tls, monkeypatch):
    for variavel in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(variavel, raising=False)
        monkeypatch.delenv(variavel.upper(), raising=False)
    # A libcurl lê ``http_proxy`` e ``ALL_PROXY`` (não ``HTTP_PROXY``) e ``no_proxy`` por conta própria.
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.setenv("ALL_PROXY", "http://127.0.0.1:1")
    sessao_tls.trust_env = False
    assert sessao_tls.get(f"{portal}/", timeout=(5, 5)).status_code == 200
    # Com trust_env, o requests passa o proxy do ambiente, e o pedido sai por ele.
    sessao_tls.trust_env = True
    with pytest.raises(requests.exceptions.ProxyError):
        sessao_tls.get(f"{portal}/", timeout=(5, 5))
    # O no_proxy do ambiente pula o proxy do ambiente, mas não o que o pedido escolheu.
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    assert sessao_tls.get(f"{portal}/", timeout=(5, 5)).status_code == 200
    with pytest.raises(requests.exceptions.ProxyError):
        sessao_tls.get(f"{portal}/", timeout=(5, 5), proxies={"http": "http://127.0.0.1:1"})


class _Raspador(HTTPScraper):
    """``HTTPScraper`` mínimo, no perfil padrão, sem ``retry_on_connection_error``."""

    def baixar(self, url: str) -> requests.Response:
        return self._request_with_retry("GET", url, timeout=(5, 5))


@pytest.mark.parametrize("fechar", [ConexaoLocal.fechar, ConexaoLocal.resetar], ids=["sem-resposta", "reset"])
def test_tls_navegador_conexao_fechada_pelo_servidor_repete_o_get_uma_vez(fechar, sessao_tls):
    raspador = _Raspador()
    raspador.session = sessao_tls
    with servidor_local(fechar, responder_ok) as servidor:
        assert raspador.baixar(servidor.url).json() == {}


def test_tls_navegador_reset_no_meio_do_corpo_e_corpo_incompleto(sessao_tls):
    # Como no urllib3: os cabeçalhos chegaram, então não é a conexão fechada antes da resposta.
    with servidor_local(cortar_o_corpo) as servidor, pytest.raises(requests.RequestException) as info:
        sessao_tls.get(servidor.url, timeout=(5, 5))
    assert type(info.value) is requests.exceptions.ChunkedEncodingError


# HTTP/2, como o ``curl_cffi`` negocia com os portais HTTPS reais (TRF1, TRF3).
# O certificado autoassinado vale para ``127.0.0.1`` até 2126 e serve também de CA.
CERTIFICADO = Path(__file__).parent / "fixtures" / "tls" / "loopback.pem"


@functools.cache
def _contexto_tls() -> ssl.SSLContext:
    """Contexto TLS do servidor de teste, que só oferece HTTP/2 no ALPN."""
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.load_cert_chain(CERTIFICADO, CERTIFICADO.with_suffix(".key"))
    contexto.set_alpn_protocols(["h2"])
    return contexto


class _ConexaoH2:
    """A conexão de ``servidor_local`` falando HTTP/2, já com o pedido do cliente lido.

    O cliente que falasse HTTP/1.1 faria o ``h2`` levantar, e o teste reprovaria.
    """

    def __init__(self, conexao: ConexaoLocal) -> None:
        self.local = conexao
        self.h2 = h2.connection.H2Connection(h2.config.H2Configuration(client_side=False))
        self.h2.initiate_connection()
        self.stream = 0
        dados = conexao.pedido
        while not self.stream:
            if not dados:
                raise ConnectionError("o cliente fechou antes de pedir")
            for evento in self.h2.receive_data(dados):
                if isinstance(evento, h2.events.RequestReceived):
                    self.stream = evento.stream_id
            if not self.stream:
                dados = conexao.receber()
        self.enviar()

    def enviar(self) -> None:
        self.local.enviar(self.h2.data_to_send())


AtendimentoH2 = Callable[[_ConexaoH2], None]


def _h2(*acoes: AtendimentoH2) -> Callable[[ConexaoLocal], None]:
    """Atendimento de ``servidor_local`` que faz ``acoes``, na ordem, sobre a conexão HTTP/2."""

    def atender(conexao: ConexaoLocal) -> None:
        conexao_h2 = _ConexaoH2(conexao)
        for acao in acoes:
            acao(conexao_h2)

    return atender


def _responder(conexao: _ConexaoH2) -> None:
    conexao.h2.send_headers(conexao.stream, [(":status", "200"), ("content-length", "2")])
    conexao.h2.send_data(conexao.stream, b"{}", end_stream=True)
    conexao.enviar()
    conexao.local.esperar_o_cliente_fechar()


def _parte_do_corpo(conexao: _ConexaoH2) -> None:
    """Os cabeçalhos e 10 dos 1000 bytes anunciados do corpo."""
    conexao.h2.send_headers(conexao.stream, [(":status", "200"), ("content-length", "1000")])
    conexao.h2.send_data(conexao.stream, b"0123456789")
    conexao.enviar()
    time.sleep(0.1)


def _resetar(conexao: _ConexaoH2) -> None:
    conexao.local.resetar()


def _fechar_o_tls(conexao: _ConexaoH2) -> None:
    """Fecha com o ``close_notify`` do TLS: antes da resposta, o curl dá 16; no corpo, 18 (``IncompleteRead``)."""
    conexao.local.fechar_o_tls()
    conexao.local.esperar_o_cliente_fechar()


def _goaway(conexao: _ConexaoH2) -> None:
    """GOAWAY sem erro que deixa o pedido sem processar (``last_stream_id=0``)."""
    conexao.h2.close_connection(error_code=ErrorCodes.NO_ERROR, last_stream_id=0)
    conexao.enviar()
    conexao.local.esperar_o_cliente_fechar()


def _rst_stream(codigo: ErrorCodes) -> AtendimentoH2:
    def reiniciar(conexao: _ConexaoH2) -> None:
        conexao.h2.reset_stream(conexao.stream, error_code=codigo)
        conexao.enviar()
        conexao.local.esperar_o_cliente_fechar()

    return reiniciar


@pytest.fixture
def sessao_tls_h2(sessao_tls: requests.Session) -> requests.Session:
    """A sessão com o TLS de navegador, que confia no certificado de ``127.0.0.1``."""
    sessao_tls.verify = str(CERTIFICADO)
    return sessao_tls


def test_tls_navegador_em_http2_reset_antes_da_resposta_repete_o_get_uma_vez(sessao_tls_h2):
    # O reset TCP antes dos cabeçalhos sai 56 também em HTTP/2 e leva a causa do urllib3.
    raspador = _Raspador()
    raspador.session = sessao_tls_h2
    with servidor_local(_h2(_resetar), _h2(_responder), tls=_contexto_tls()) as servidor:
        assert raspador.baixar(servidor.url).json() == {}


@pytest.mark.parametrize(
    "recusar", [_goaway, _rst_stream(ErrorCodes.REFUSED_STREAM)], ids=["goaway", "rst-stream-refused"]
)
def test_tls_navegador_em_http2_o_curl_repete_sozinho_o_pedido_que_o_servidor_nao_processou(
    recusar, sessao_tls_h2
):
    # O GOAWAY sem erro e o REFUSED_STREAM dizem que o pedido não foi processado: o curl abre outra conexão.
    with servidor_local(_h2(recusar), _h2(_responder), tls=_contexto_tls()) as servidor:
        assert sessao_tls_h2.get(servidor.url, timeout=(5, 5)).json() == {}


@pytest.mark.parametrize(
    "fechar", [_fechar_o_tls, _rst_stream(ErrorCodes.INTERNAL_ERROR)], ids=["close-notify", "rst-stream-internal"]
)
def test_tls_navegador_em_http2_fechamento_sem_codigo_proprio_fica_sem_repeticao(fechar, sessao_tls_h2):
    # Limite conhecido: o 16 e o 92 antes dos cabeçalhos
    # também cobrem outros erros de HTTP/2, e só a mensagem os separaria.
    with servidor_local(_h2(fechar), tls=_contexto_tls()) as servidor, pytest.raises(requests.RequestException) as info:
        sessao_tls_h2.get(servidor.url, timeout=(5, 5))
    assert type(info.value) is requests.ConnectionError
    assert not conexao_fechada_pelo_servidor(info.value)


@pytest.mark.parametrize(
    "cortar",
    [_rst_stream(ErrorCodes.INTERNAL_ERROR), _resetar, _fechar_o_tls],
    ids=["rst-stream", "reset", "close-notify"],
)
def test_tls_navegador_em_http2_corte_depois_dos_cabecalhos_e_corpo_incompleto(cortar, sessao_tls_h2):
    atendimento = _h2(_parte_do_corpo, cortar)
    with servidor_local(atendimento, tls=_contexto_tls()) as servidor, pytest.raises(requests.RequestException) as info:
        sessao_tls_h2.get(servidor.url, timeout=(5, 5))
    assert type(info.value) is requests.exceptions.ChunkedEncodingError


def _parametros(funcao: Callable[..., object]) -> set[str]:
    return set(inspect.signature(funcao).parameters)


def test_playwright_instalado_tem_o_que_o_waf_usa():
    api = _extra("navegador")
    # core/waf.py; o navegador só existe na execução real.
    assert {"headless", "channel"} <= _parametros(api.BrowserType.launch)
    assert {"user_agent", "locale"} <= _parametros(api.Browser.new_context)
    assert {"wait_until", "timeout"} <= _parametros(api.Page.goto)
    for classe, membros in {
        api.Browser: ["close"],
        api.BrowserContext: ["cookies", "new_page"],
        api.Page: ["wait_for_timeout"],
    }.items():
        assert [m for m in membros if not hasattr(classe, m)] == [], classe
    assert issubclass(api.TimeoutError, api.Error)
    # O driver sobe sem navegador: confere que o pacote roda nesta plataforma.
    with api.sync_playwright() as pw:
        assert pw.chromium.name == "chromium"


def test_playwright_instalado_sem_o_chromium_diz_como_instalar(monkeypatch, tmp_path):
    """A mensagem do Playwright de verdade é a que ``core/waf.py`` reconhece; nenhuma página é aberta."""
    _extra("navegador")
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    with pytest.raises(NavegadorIndisponivelError, match="`playwright install chromium`"):
        obter_waf_token("https://exemplo.invalid/", tribunal="STF")


def test_txtcaptcha_instalado_aceita_o_que_decifrar_captcha_passa(monkeypatch):
    txtcaptcha = _extra("captcha")
    assinatura = inspect.signature(txtcaptcha.decrypt)

    def decrypt(*args: object, **kwargs: object) -> list[str]:
        assinatura.bind(*args, **kwargs)  # ler a imagem de verdade baixaria o modelo
        return ["12345"]

    monkeypatch.setattr(txtcaptcha, "decrypt", decrypt)
    # As opções do TJMG.
    assert decifrar_captcha(b"png", tribunal="TJMG", mask="[0-9]", length=5) == "12345"
