"""Prazo total do pedido HTTP: :class:`juscraper.core.http.SessaoComPrazo` e os gates que a tornam obrigatória.

Regra e limites: ``docs/_dev/falhas.md`` > **Prazo total do pedido**.
"""
from __future__ import annotations

import ast
import threading
import time
from functools import partial

import pytest
import requests
from requests.adapters import BaseAdapter

from juscraper.core.exceptions import PrazoTotalEsgotadoError
from juscraper.core.failures import motivo_falha
from juscraper.core.http import HTTPScraper, RequestPolicy, SessaoComPrazo, prazo_total
from juscraper.core.tls_navegador import TLSNavegadorAdapter
from tests._ast_do_pacote import achados_no_pacote, argumento_nomeado, importa_modulo, nos_da_arvore
from tests._helpers import ConexaoLocal, excecoes_do_pacote, servidor_local

# Leitura de 0,2 s e um byte a cada 0,02 s: nenhuma leitura estoura, e o prazo total é 0,2 + 4 × 0,2 = 1 s.
TIMEOUT = 0.2
INTERVALO_DAS_GOTAS = 0.02
# Sem o prazo total, o pedido ficaria preso enquanto o servidor pinga: 300 gotas, uns 6 s.
GOTAS = 300


class _Probe(HTTPScraper):
    """Subclasse mínima de HTTPScraper, com o pedido de ``_request_with_retry`` exposto ao teste."""

    def pedir(self, url: str) -> requests.Response:
        return self._request_with_retry("GET", url, timeout=TIMEOUT)


def _a_conta_gotas(inicio: bytes, parar: threading.Event):
    """Atendimento que manda ``inicio`` e depois um byte por vez, até ``parar`` ou o fim das gotas."""

    def atender(conexao: ConexaoLocal) -> None:
        conexao.enviar(inicio)
        for _ in range(GOTAS):
            if parar.wait(INTERVALO_DAS_GOTAS):
                return
            conexao.enviar(b"a")

    return atender


@pytest.mark.parametrize(
    ("inicio", "pela_sessao"),
    [
        pytest.param(b"HTTP/1.1 200 OK\r\nX-Lento: ", False, id="cabecalho-request_with_retry"),
        pytest.param(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n", True, id="corpo-session_get"),
    ],
)
def test_resposta_a_conta_gotas_estoura_o_prazo_total(inicio, pela_sessao):
    """Bytes abaixo do timeout de leitura, no cabeçalho ou no corpo, não seguram o pedido além do prazo total.

    Vale para ``_request_with_retry`` e para o pedido direto pela sessão do
    raspador (``session.get``, como no TRF6, no ``cjpg`` do eSAJ e no ``cposg``
    do TJSP).
    """
    parar = threading.Event()
    probe = _Probe()
    with servidor_local(_a_conta_gotas(inicio, parar)) as servidor:
        pedir = partial(probe.session.get, timeout=TIMEOUT) if pela_sessao else probe.pedir
        inicio_do_pedido = time.monotonic()
        try:
            with pytest.raises(PrazoTotalEsgotadoError, match="prazo total de 1 s") as erro:
                pedir(servidor.url)
            duracao = time.monotonic() - inicio_do_pedido
        finally:
            parar.set()

    assert duracao < 3
    assert erro.value.request is not None


def test_corpo_que_chega_acima_da_vazao_minima_passa_do_prazo_total(monkeypatch):
    """O download grande que segue chegando não estoura: cada pedaço do corpo estende o prazo.

    Sem leituras no prazo, ele é só a conexão (0,3 s), e os pedaços levam 0,6 s.
    """
    monkeypatch.setattr("juscraper.core.http.LEITURAS_NO_PRAZO_TOTAL", 0)
    pedaco = b"a" * 64 * 1024

    def atender(conexao: ConexaoLocal) -> None:
        conexao.enviar(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % (4 * len(pedaco)))
        for _ in range(4):
            time.sleep(0.15)
            conexao.enviar(pedaco)

    with servidor_local(atender) as servidor:
        inicio = time.monotonic()
        resposta = SessaoComPrazo().get(servidor.url, timeout=(0.3, 1.0))
        duracao = time.monotonic() - inicio

    assert len(resposta.content) == 4 * len(pedaco)
    assert duracao > 0.3


def test_prazo_total_e_timeout_para_a_politica_e_o_motivo():
    """Sai como timeout: ``retry_on_timeout`` decide a nova tentativa, e o motivo da linha é ``timeout``."""
    erro = PrazoTotalEsgotadoError("passou do prazo")

    assert motivo_falha(erro) == "timeout"
    assert RequestPolicy(retry_on_timeout=True).retries_network_error(erro) is True
    assert RequestPolicy().retries_network_error(erro) is False


@pytest.mark.parametrize(
    ("timeout", "esperado"),
    [
        (30, 150.0),
        (0.2, 1.0),
        ((10, 120), 490.0),
        ([10, 120], 490.0),
        (None, None),
        ((10, None), None),
        ((None, 30), None),
        ("30", None),
    ],
)
def test_prazo_total_e_a_conexao_mais_quatro_leituras(timeout, esperado):
    assert prazo_total(timeout) == esperado


class _AdapterQueAnotaAThread(BaseAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.threads: list[str] = []

    def send(self, request, **_kwargs):  # type: ignore[override]
        self.threads.append(threading.current_thread().name)
        resposta = requests.Response()
        resposta.status_code = 200
        resposta._content = b"{}"  # noqa: SLF001 - resposta montada à mão no teste
        resposta.request = request
        resposta.url = request.url
        return resposta

    def close(self) -> None:
        pass


class _AdapterDoPedidoInteiro(_AdapterQueAnotaAThread):
    limita_o_pedido_inteiro = True


def test_adapter_roda_numa_thread_so_quando_nao_limita_o_pedido_inteiro():
    """O adapter comum pede numa thread com prazo; o que já limita o pedido inteiro (curl), na de quem chama."""
    sessao = SessaoComPrazo()
    comum, inteiro = _AdapterQueAnotaAThread(), _AdapterDoPedidoInteiro()
    sessao.mount("https://comum.test/", comum)
    sessao.mount("https://inteiro.test/", inteiro)

    sessao.get("https://comum.test/", timeout=5)
    sessao.get("https://inteiro.test/", timeout=5)
    sessao.get("https://comum.test/", timeout=None)

    quem_chama = threading.current_thread().name
    assert comum.threads[0].startswith("juscraper-pedido")
    assert comum.threads[1] == quem_chama  # sem timeout, sem prazo nem thread
    assert inteiro.threads == [quem_chama]
    assert sessao.get_adapter("https://comum.test/") is comum
    assert TLSNavegadorAdapter.limita_o_pedido_inteiro is True


class _AdapterQuePedeEmOutraSessao(_AdapterDoPedidoInteiro):
    """Adapter que, no meio do pedido, faz outro por ``outra`` sessão, como um gancho de renovação de token."""

    def __init__(self, outra: SessaoComPrazo) -> None:
        super().__init__()
        self.outra = outra

    def send(self, request, **_kwargs):  # type: ignore[override]
        self.outra.get("https://outra.test/", timeout=None)
        return super().send(request)


def test_pedido_de_outra_sessao_no_meio_de_um_pedido_tem_o_prazo_dela():
    """O prazo é de cada sessão: o pedido sem ``timeout`` de outra sessão, feito no meio, não herda o de fora."""
    outra = SessaoComPrazo()
    adapter_da_outra = _AdapterQueAnotaAThread()
    outra.mount("https://outra.test/", adapter_da_outra)
    sessao = SessaoComPrazo()
    sessao.mount("https://fora.test/", _AdapterQuePedeEmOutraSessao(outra))

    sessao.get("https://fora.test/", timeout=5)

    assert adapter_da_outra.threads == [threading.current_thread().name]


# ---------------------------------------------------------------------------
# Gates: todo pedido do pacote sai por uma SessaoComPrazo, com timeout.
# ---------------------------------------------------------------------------

CHAMADAS_DO_REQUESTS = frozenset(
    {"Session", "session", "request", "get", "post", "put", "patch", "delete", "head", "options"}
)


MODULOS_DO_REQUESTS = frozenset({"requests", "requests.sessions", "requests.api"})


def _apelidos_do_requests(arvore: ast.Module) -> set[str]:
    """Os nomes pelos quais ``arvore`` chega a ``requests``, ``requests.sessions`` e ``requests.api``."""
    apelidos = {"requests"}
    for no in nos_da_arvore(arvore):
        if not importa_modulo(no, "requests"):
            continue
        if isinstance(no, ast.Import):
            apelidos |= {alias.asname or alias.name for alias in no.names if alias.name in MODULOS_DO_REQUESTS}
        elif no.module == "requests":
            apelidos |= {alias.asname or alias.name for alias in no.names if alias.name in {"sessions", "api"}}
    return apelidos | {f"{apelido}.{sub}" for apelido in apelidos for sub in ("sessions", "api")}


def _pedido_da_sessao_sem_timeout(chamada: ast.Call) -> bool:
    """``<...>session.<verbo>(...)`` ou ``sessao.<verbo>(...)`` sem ``timeout=`` nem ``**kwargs``."""
    funcao = chamada.func
    return (
        isinstance(funcao, ast.Attribute)
        and funcao.attr in CHAMADAS_DO_REQUESTS - {"Session", "session"}
        and ast.unparse(funcao.value).rsplit(".", 1)[-1] in {"session", "sessao", "sess"}
        and all(kw.arg != "timeout" and kw.arg is not None for kw in chamada.keywords)
    )


def _pedidos_fora_da_sessao_com_prazo(arvore: ast.Module) -> list[int]:
    """Linhas com ``requests.Session()``, ``requests.get(...)``, o import deles, ``stream=True`` e pedido sem prazo.

    O pedido de ``requests.<verbo>`` e a sessão de ``requests.Session()`` não
    têm o prazo total; com ``stream=True``, o corpo seria lido fora dele. O
    ``requests`` com outro nome (``import requests as rq``, ``from requests
    import sessions``) também conta. O pedido direto pela sessão
    (``self.session.get(...)``) sem ``timeout=`` ficaria sem prazo nenhum.
    """
    apelidos = _apelidos_do_requests(arvore)
    linhas = []
    for no in nos_da_arvore(arvore):
        if isinstance(no, ast.ImportFrom) and no.level == 0 and no.module in MODULOS_DO_REQUESTS:
            if any(alias.name in CHAMADAS_DO_REQUESTS for alias in no.names):
                linhas.append(no.lineno)
        elif isinstance(no, ast.Call):
            funcao = no.func
            do_requests = (
                isinstance(funcao, ast.Attribute)
                and funcao.attr in CHAMADAS_DO_REQUESTS
                and ast.unparse(funcao.value) in apelidos
            )
            stream = argumento_nomeado(no, "stream")
            stream_ligado = isinstance(stream, ast.Constant) and stream.value is True
            if do_requests or stream_ligado or _pedido_da_sessao_sem_timeout(no):
                linhas.append(no.lineno)
    return linhas


def test_pedidos_do_pacote_so_pela_sessao_com_prazo():
    """O pacote não cria ``requests.Session`` nem pede por ``requests.<verbo>``: a sessão é ``SessaoComPrazo``."""
    reprovados = achados_no_pacote(_pedidos_fora_da_sessao_com_prazo)
    assert not reprovados, (
        "Pedido fora de SessaoComPrazo (juscraper.core.http), sem prazo total; "
        f"crie a sessão com SessaoComPrazo() (docs/_dev/falhas.md > Prazo total do pedido): {reprovados}"
    )


def test_o_gate_reconhece_o_pedido_fora_da_sessao_com_prazo():
    """Metateste: sessão e verbo do ``requests`` (também por apelido), import, ``stream=True``, pedido sem timeout."""
    codigo = '''
import requests
from requests import Session
from requests import RequestException
sessao = requests.Session()
requests.post(URL, timeout=30)
sessao.get(URL, timeout=30, stream=True)
sessao.get(URL, timeout=30, stream=False)
SessaoComPrazo().get(URL, timeout=30)
except_ = requests.Timeout
import requests as rq
from requests import sessions
rq.Session()
sessions.Session()
requests.sessions.Session()
rq.api.request("GET", URL)
self.session.get(URL)
sessao.post(URL, data=dados)
self.session.get(URL, timeout=30)
session.request("GET", URL, **kwargs)
self.session.headers.get("User-Agent")
'''
    assert _pedidos_fora_da_sessao_com_prazo(ast.parse(codigo)) == [3, 5, 6, 7, 13, 14, 15, 16, 17, 18]


def test_todo_perfil_http_tem_prazo_total():
    """Todo perfil de ``perfis_http`` declara um ``timeout`` que dá prazo total (sem ``None``)."""
    sem_prazo = {
        f"{classe.__qualname__}.{nome}": politica.timeout
        for classe in excecoes_do_pacote(HTTPScraper)
        for nome, politica in classe.perfis_http.items()
        if prazo_total(politica.timeout) is None
    }
    assert not sem_prazo, f"perfil HTTP sem prazo total: {sem_prazo}"
