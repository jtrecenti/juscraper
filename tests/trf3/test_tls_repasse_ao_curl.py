"""O que o adapter de TLS de navegador repassa ao ``curl_cffi`` e o reuso depois de fechado.

Pela docstring de ``TLSNavegadorAdapter.send``, ``timeout``, ``verify`` e
``proxies`` seguem para o ``curl_cffi``; o corpo do ``POST`` (o formulário do
``cjsg``) também. O ``curl_cffi`` falso daqui só guarda as chamadas.
"""

from __future__ import annotations

import sys
import types

import pytest
import requests

from juscraper.courts.trf3._tls import TLSNavegadorAdapter
from juscraper.courts.trf3.cjsg_download import SEARCH_URL

URL = "https://pje1g-consultapublica.trf3.jus.br/v1/processos?page=0"


class _Cabecalhos:
    def multi_items(self) -> list[tuple[str, str]]:
        return [("Content-Type", "text/html; charset=utf-8")]


class _Resposta:
    status_code = 200
    reason = "OK"
    content = b"<html></html>"
    headers = _Cabecalhos()


class _Sessao:
    def __init__(self) -> None:
        self.chamadas: list[tuple[str, str, dict]] = []
        self.fechada = False

    def request(self, method: str, url: str, **kwargs: object) -> _Resposta:
        self.chamadas.append((method, url, kwargs))
        return _Resposta()

    def close(self) -> None:
        self.fechada = True


@pytest.fixture
def sessoes(monkeypatch) -> list[_Sessao]:
    """Instala um ``curl_cffi.requests`` falso e devolve as sessões que ele criar."""
    criadas: list[_Sessao] = []

    def nova_sessao(impersonate: str) -> _Sessao:
        assert impersonate == "chrome"
        criadas.append(_Sessao())
        return criadas[-1]

    monkeypatch.setitem(sys.modules, "curl_cffi.requests", types.SimpleNamespace(Session=nova_sessao))
    return criadas


def _sessao(url: str) -> requests.Session:
    session = requests.Session()
    session.trust_env = False  # sem os proxies das variáveis de ambiente de quem roda o teste
    session.mount(url, TLSNavegadorAdapter())
    return session


def test_post_leva_o_corpo_do_formulario(sessoes: list[_Sessao]) -> None:
    """O formulário do ``POST`` do ``cjsg`` chega ao ``curl_cffi`` como corpo da requisição."""
    _sessao(SEARCH_URL).post(SEARCH_URL, data={"txtPesquisaLivre": "medicamento", "tema": "3"})

    [(method, url, kwargs)] = sessoes[0].chamadas
    assert (method, url) == ("POST", SEARCH_URL)
    assert kwargs["data"] == "txtPesquisaLivre=medicamento&tema=3"


def test_proxies_da_sessao_seguem_para_o_curl(sessoes: list[_Sessao]) -> None:
    """``proxies`` da sessão ``requests`` vão ao ``curl_cffi``; sem eles, nenhum proxy."""
    session = _sessao(URL)
    session.get(URL, proxies={"https": "http://proxy.local:3128"})
    session.get(URL)

    com_proxy, sem_proxy = (kwargs["proxies"] for _, _, kwargs in sessoes[0].chamadas)
    assert com_proxy == {"https": "http://proxy.local:3128"}
    assert sem_proxy is None


@pytest.mark.usefixtures("sessoes")
def test_status_e_reason_do_curl_chegam_ao_erro_http(monkeypatch) -> None:
    """O texto do status (``reason``) chega à resposta ``requests`` e à mensagem do ``raise_for_status``."""
    monkeypatch.setattr(_Resposta, "status_code", 404)
    monkeypatch.setattr(_Resposta, "reason", "Not Found")
    resp = _sessao(URL).get(URL)

    assert (resp.status_code, resp.reason) == (404, "Not Found")
    with pytest.raises(requests.HTTPError, match=r"^404 Client Error: Not Found for url: "):
        resp.raise_for_status()


def test_adapter_fechado_abre_outra_sessao_curl_na_requisicao_seguinte(sessoes: list[_Sessao]) -> None:
    """Depois de ``close``, a próxima requisição cria uma sessão nova em vez de usar a fechada."""
    session = _sessao(URL)
    session.get(URL)
    session.close()
    resp = session.get(URL)

    assert resp.status_code == 200
    assert [s.fechada for s in sessoes] == [True, False]
    assert len(sessoes[1].chamadas) == 1
