"""Prazo total do pedido HTTP: :class:`juscraper.core.sessao.SessaoComPrazo` e os gates que a tornam obrigatória.

Todo pedido HTTP do pacote sai por uma ``SessaoComPrazo``, com ``timeout``: o ``timeout`` do
``requests`` limita cada leitura do socket, e não o pedido, que o servidor a conta-gotas prende o quanto quiser.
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
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.sessao import SessaoComPrazo, prazo_total
from juscraper.core.tls import TLSNavegadorAdapter
from tests._ast_do_pacote import achados_no_pacote, argumento_nomeado, nos_da_arvore
from tests._helpers import ConexaoLocal, excecoes_do_pacote, resposta_falsa, sem_gc, servidor_local

# Leitura de 0,2 s e um byte a cada 0,02 s: nenhuma leitura estoura. Com uma leitura no prazo total
# (o pacote usa quatro), ele é 0,2 + 1 × 0,2 = 0,4 s.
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
def test_resposta_a_conta_gotas_estoura_o_prazo_total(inicio, pela_sessao, monkeypatch):
    """Bytes abaixo do timeout de leitura, no cabeçalho ou no corpo, não seguram o pedido além do prazo total.

    Vale para ``_request_with_retry`` e para o pedido direto pela sessão do
    raspador (``session.get``, como no TRF6, no ``cjpg`` do eSAJ e no ``cposg``
    do TJSP).
    """
    monkeypatch.setattr("juscraper.core.sessao.LEITURAS_NO_PRAZO_TOTAL", 1)
    parar = threading.Event()
    probe = _Probe()
    with servidor_local(_a_conta_gotas(inicio, parar)) as servidor:
        pedir = partial(probe.session.get, timeout=TIMEOUT) if pela_sessao else probe.pedir
        inicio_do_pedido = time.monotonic()
        try:
            with pytest.raises(PrazoTotalEsgotadoError, match=r"prazo total de 0\.4 s") as erro:
                pedir(servidor.url)
            duracao = time.monotonic() - inicio_do_pedido
        finally:
            parar.set()

    assert duracao < 3
    assert erro.value.request is not None


def test_corpo_que_chega_acima_da_vazao_minima_passa_do_prazo_total(monkeypatch):
    """O download grande que segue chegando não estoura: cada pedaço do corpo estende o prazo.

    Sem leituras no prazo, ele é só a conexão (0,2 s). O primeiro pedaço vem com o cabeçalho e estende o
    prazo em 2 s (64 KB a 32 KB/s); os dois seguintes, a cada 0,13 s depois do ``accept``: o último chega
    depois do prazo sem a extensão. O GC fica parado (``sem_gc``) para o primeiro pedaço chegar no prazo.
    """
    monkeypatch.setattr("juscraper.core.sessao.LEITURAS_NO_PRAZO_TOTAL", 0)
    prazo = 0.2
    pedaco = b"a" * 64 * 1024

    def atender(conexao: ConexaoLocal) -> None:
        conexao.enviar(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % (3 * len(pedaco)) + pedaco)
        for _ in range(2):
            time.sleep(0.13)
            conexao.enviar(pedaco)

    with sem_gc(), servidor_local(atender) as servidor:
        inicio = time.monotonic()
        resposta = SessaoComPrazo().get(servidor.url, timeout=(prazo, 1.0))
        duracao = time.monotonic() - inicio

    assert len(resposta.content) == 3 * len(pedaco)
    assert duracao > prazo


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

    def send(self, request, *_args, **_kwargs):
        self.threads.append(threading.current_thread().name)
        resposta = resposta_falsa(b"{}", url=request.url)
        resposta.request = request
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

    def send(self, request, *_args, **_kwargs):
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
# Gates: todo pedido do pacote tem timeout e lê o corpo dentro do prazo.
# ---------------------------------------------------------------------------

VERBOS_DA_SESSAO = frozenset({"request", "get", "post", "put", "patch", "delete", "head", "options"})
NOMES_DA_SESSAO = frozenset({"session", "sessao", "sess"})


def _pedido_da_sessao_sem_timeout(chamada: ast.Call) -> bool:
    """``<...>session.<verbo>(...)`` ou ``sessao.<verbo>(...)`` sem ``timeout=`` nem ``**kwargs``."""
    funcao = chamada.func
    return (
        isinstance(funcao, ast.Attribute)
        and funcao.attr in VERBOS_DA_SESSAO
        and ast.unparse(funcao.value).rsplit(".", 1)[-1] in NOMES_DA_SESSAO
        and all(kw.arg not in {"timeout", None} for kw in chamada.keywords)
    )


def _pedidos_sem_prazo(arvore: ast.Module) -> list[int]:
    """Linhas com ``stream=True`` ou com pedido direto pela sessão sem ``timeout=``.

    Com ``stream=True``, o corpo seria lido fora do prazo total; sem
    ``timeout``, o pedido não tem prazo nenhum. A sessão criada fora de
    ``nova_sessao`` é do gate ``test_sessao_so_por_nova_sessao``.
    """
    linhas = []
    for no in nos_da_arvore(arvore):
        if not isinstance(no, ast.Call):
            continue
        stream = argumento_nomeado(no, "stream")
        if (isinstance(stream, ast.Constant) and stream.value is True) or _pedido_da_sessao_sem_timeout(no):
            linhas.append(no.lineno)
    return linhas


#: O módulo com um pedido em streaming, e só um -> por que o corpo é lido fora do prazo total.
STREAMING_JUSTIFICADO = {
    "courts/stf/corte_aberta.py": (
        "a tabela de dados abertos passa de 70 MB, pelo mesmo caminho do STJ (utils/cache_de_arquivos.py)"
    ),
    "courts/stj/client.py": (
        "o arquivo de espelhos passa de 100 MB: não cabe na memória nem no prazo total de uma conexão lenta. O prazo "
        "vale por leitura, e o que já veio fica no disco (utils/cache_de_arquivos.py)"
    ),
}


def test_pedidos_do_pacote_com_prazo():
    """O pacote não pede em streaming nem pela sessão sem ``timeout=``: todo pedido tem o prazo total inteiro."""
    reprovados = achados_no_pacote(_pedidos_sem_prazo, pistas=("stream", "session", "sessao", "sess"))
    assert set(STREAMING_JUSTIFICADO) <= set(reprovados), "exceção que já não pede em streaming"
    reprovados = {rel: linhas for rel, linhas in reprovados.items() if len(linhas) > (rel in STREAMING_JUSTIFICADO)}
    assert not reprovados, (
        "Pedido sem o prazo total: passe timeout= e leia o corpo sem stream=True "
        f"(com stream=True o corpo seria lido fora do prazo da SessaoComPrazo): {reprovados}"
    )


def test_o_gate_reconhece_o_pedido_sem_prazo():
    """Metateste: ``stream=True`` e o pedido pela sessão sem ``timeout=`` reprovam; o resto passa."""
    codigo = '''
sessao.get(URL, timeout=30, stream=True)
sessao.get(URL, timeout=30, stream=False)
self.session.get(URL)
sessao.post(URL, data=dados)
self.session.get(URL, timeout=30)
session.request("GET", URL, **kwargs)
self.session.headers.get("User-Agent")
pedir("GET", URL)
'''
    assert _pedidos_sem_prazo(ast.parse(codigo)) == [2, 4, 5]


def test_todo_perfil_http_tem_prazo_total():
    """Todo perfil de ``perfis_http`` declara um ``timeout`` que dá prazo total (sem ``None``)."""
    sem_prazo = {
        f"{classe.__qualname__}.{nome}": politica.timeout
        for classe in excecoes_do_pacote(HTTPScraper)
        for nome, politica in classe.perfis_http.items()
        if prazo_total(politica.timeout) is None
    }
    assert not sem_prazo, f"perfil HTTP sem prazo total: {sem_prazo}"
