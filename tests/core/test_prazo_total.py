"""Prazo total do pedido HTTP: :class:`juscraper.core.http.SessaoComPrazo` e os gates que a tornam obrigatória.

Regra e limites: ``docs/_dev/falhas.md`` > **Prazo total do pedido**. O
``timeout`` do ``requests`` vale por leitura do socket; o servidor que manda a
resposta a conta-gotas, abaixo dele, prendia o pedido o quanto quisesse (o
``cjsg`` do TJRO, com ``timeout=30``, ficou 5 min 48 s preso em 18/12/2026).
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
from tests._ast_do_pacote import achados_no_pacote, argumento_nomeado, nos_da_arvore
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
    assert isinstance(erro.value, requests.Timeout)
    assert erro.value.request is not None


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


def test_politica_sem_timeout_declarado_injeta_60_segundos():
    """A chamada sem perfil e sem ``timeout=`` também tem prazo: o default da política é 60 s."""
    assert RequestPolicy().timeout == 60.0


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


# ---------------------------------------------------------------------------
# Gates: todo pedido do pacote sai por uma SessaoComPrazo, com timeout.
# ---------------------------------------------------------------------------

CHAMADAS_DO_REQUESTS = frozenset(
    {"Session", "session", "request", "get", "post", "put", "patch", "delete", "head", "options"}
)


def _pedidos_fora_da_sessao_com_prazo(arvore: ast.Module) -> list[int]:
    """Linhas com ``requests.Session()``, ``requests.get(...)`` e afins, o import deles ou ``stream=True``.

    O pedido de ``requests.<verbo>`` e a sessão de ``requests.Session()`` não
    têm o prazo total; com ``stream=True``, o corpo seria lido fora dele.
    """
    linhas = []
    for no in nos_da_arvore(arvore):
        if isinstance(no, ast.ImportFrom) and no.module in {"requests", "requests.sessions", "requests.api"}:
            if any(alias.name in CHAMADAS_DO_REQUESTS for alias in no.names):
                linhas.append(no.lineno)
        elif isinstance(no, ast.Call):
            funcao = no.func
            do_requests = (
                isinstance(funcao, ast.Attribute)
                and funcao.attr in CHAMADAS_DO_REQUESTS
                and isinstance(funcao.value, ast.Name)
                and funcao.value.id == "requests"
            )
            stream = argumento_nomeado(no, "stream")
            if do_requests or (isinstance(stream, ast.Constant) and stream.value is True):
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
    """Metateste: a sessão e o verbo do ``requests``, o import deles e ``stream=True`` reprovam."""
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
'''
    assert _pedidos_fora_da_sessao_com_prazo(ast.parse(codigo)) == [3, 5, 6, 7]


def test_todo_perfil_http_tem_prazo_total():
    """Todo perfil de ``perfis_http`` declara um ``timeout`` que dá prazo total (sem ``None``)."""
    sem_prazo = {
        f"{classe.__qualname__}.{nome}": politica.timeout
        for classe in excecoes_do_pacote(HTTPScraper)
        for nome, politica in classe.perfis_http.items()
        if prazo_total(politica.timeout) is None
    }
    assert not sem_prazo, f"perfil HTTP sem prazo total: {sem_prazo}"
