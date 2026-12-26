"""Adapter de TLS de navegador do TRF3 (``curl_cffi``), com um ``curl_cffi`` falso.

O ``curl_cffi`` é extra opcional e não está no ambiente do CI: os testes
injetam um módulo falso em ``sys.modules``. Nos testes offline, o
``tests/conftest.py`` não monta o adapter; os testes que o querem montado
pedem ``tls_real``, também pelo ``curl_falso``.
"""
from __future__ import annotations

import sys
import types
from http.client import RemoteDisconnected

import pytest
import requests
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import ExtraAusenteError
from juscraper.core.failures import notas_do_erro
from juscraper.core.http import conexao_fechada_pelo_servidor
from juscraper.core.sessao import nova_sessao
from juscraper.core.tls import TLSNavegadorAdapter
from juscraper.courts.trf3.cjsg_download import INDEX_URL, NOTA_SEM_TLS, SEARCH_URL
from juscraper.courts.trf3.client import BASE_URL_1G, BASE_URL_2G
from tests._extra_ausente import DEPENDENCIA_QUEBRADA, simular_extra_quebrado
from tests.trf3._cjsg_mock import TAMANHO_DOS_SAMPLES, add_search, corpo_busca, sample

URL_BUSCA = f"{BASE_URL_2G}/v1/processos?page=0&numeroProcesso=5021122-65.2018.4.03.6100"


# Hierarquia do ``curl_cffi.requests.exceptions`` (0.7.3 a 0.17) usada pelo adapter. O
# ``curl_cffi`` não levanta ``ConnectTimeout`` nem ``ReadTimeout``: o código 28 do curl sai
# ``Timeout``, e a fase fica no ``primary_ip`` da resposta parcial presa ao erro; o
# ``status_code`` dela é ``0`` antes de chegarem os cabeçalhos.
class _CurlErro(OSError):
    def __init__(self, msg: str, *, conectou: bool = False, code: int = 0, status: int = 0) -> None:
        super().__init__(msg)
        self.code = code
        self.response = types.SimpleNamespace(primary_ip="127.0.0.1" if conectou else "", status_code=status)


class _CurlTimeout(_CurlErro):
    pass


class _CurlConexao(_CurlErro):
    pass


class _CurlSSL(_CurlConexao):
    pass


class _CurlProxy(_CurlErro):
    pass


class _CurlHTTPError(_CurlErro):
    """No ``curl_cffi``, erro de transporte HTTP (stream HTTP/2 reiniciado), não status."""


class _CurlIncompleta(_CurlHTTPError):
    pass


class _CurlChunked(_CurlErro):
    pass


class _CurlURLInvalida(_CurlErro):
    pass


class _CabecalhosCurl:
    """Os ``Headers`` do ``curl_cffi``: ``items()`` junta repetidos com vírgula, ``multi_items()`` não."""

    def __init__(self, pares: list[tuple[str, str]]) -> None:
        self.pares = pares

    def multi_items(self) -> list[tuple[str, str]]:
        return list(self.pares)


class _RespostaCurl:
    status_code = 200
    content = '{"status": "ok", "result": []}'.encode()
    reason = "OK"

    def __init__(self) -> None:
        # Content-Length do corpo comprimido, menor que o corpo já descomprimido.
        self.headers = _CabecalhosCurl([
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Encoding", "gzip"),
            ("Content-Length", "7"),
            ("Set-Cookie", "bm_sz=1; Path=/"),
            ("Set-Cookie", "_abck=2; Path=/"),
        ])


class _CurlFalso:
    """O módulo ``curl_cffi.requests`` falso; guarda as sessões criadas e o erro a levantar."""

    def __init__(self) -> None:
        self.sessoes: list[_SessaoCurl] = []
        self.erro: Exception | None = None
        self.exceptions = types.SimpleNamespace(
            RequestException=_CurlErro,
            Timeout=_CurlTimeout,
            ConnectionError=_CurlConexao,
            SSLError=_CurlSSL,
            ProxyError=_CurlProxy,
            HTTPError=_CurlHTTPError,
            IncompleteRead=_CurlIncompleta,
            ChunkedEncodingError=_CurlChunked,
        )
        self.Session = self._nova_sessao

    def _nova_sessao(self, impersonate: str) -> _SessaoCurl:
        self.sessoes.append(_SessaoCurl(self, impersonate))
        return self.sessoes[-1]


class _SessaoCurl:
    def __init__(self, modulo: _CurlFalso, impersonate: str) -> None:
        self.modulo = modulo
        self.impersonate = impersonate
        self.chamadas: list[tuple[str, str, dict]] = []
        self.curl_options: dict[int, object] = {}
        self.noproxy: list[object] = []  # o CURLOPT_NOPROXY (10177) de cada pedido
        self.fechada = False

    def request(self, method: str, url: str, **kwargs):
        self.chamadas.append((method, url, kwargs))
        self.noproxy.append(self.curl_options.get(10177))
        if self.modulo.erro is not None:
            raise self.modulo.erro
        return _RespostaCurl()

    def close(self) -> None:
        self.fechada = True


@pytest.fixture
def curl_falso(monkeypatch, tls_real):  # noqa: ARG001 - com o curl falso, o adapter monta
    """Instala um ``curl_cffi.requests`` falso; com ele, o adapter monta (``tls_real``)."""
    modulo = _CurlFalso()
    monkeypatch.setitem(sys.modules, "curl_cffi.requests", modulo)
    return modulo


def _sessao_com_adapter(prefixo: str = f"{BASE_URL_2G}/") -> requests.Session:
    session = nova_sessao()  # a do pacote, com o gancho que confere a compressão
    session.trust_env = False  # sem os proxies das variáveis de ambiente de quem roda o teste
    session.mount(prefixo, TLSNavegadorAdapter())
    session.headers.update({"Connection": "keep-alive", "Accept-Encoding": "gzip", "x-pagina-origem": "origem"})
    return session


@pytest.mark.usefixtures("tls_real")
def test_scraper_monta_adapter_so_na_consulta_processual():
    sessao = jus.scraper("trf3").session
    assert isinstance(sessao.get_adapter(f"{BASE_URL_1G}/v1/processos"), TLSNavegadorAdapter)
    assert isinstance(sessao.get_adapter(URL_BUSCA), TLSNavegadorAdapter)
    assert not isinstance(sessao.get_adapter("https://web.trf3.jus.br/jurisprudencia"), TLSNavegadorAdapter)


def test_envia_pelo_curl_com_tls_do_chrome_e_converte_resposta(curl_falso):
    resp = _sessao_com_adapter().get(URL_BUSCA, timeout=(10.0, 20.0))

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "result": []}
    assert resp.encoding == "utf-8"
    assert resp.url == URL_BUSCA
    assert "Content-Encoding" not in resp.headers
    assert "Content-Length" not in resp.headers
    [sessao] = curl_falso.sessoes
    assert sessao.impersonate == "chrome"
    [(method, url, kwargs)] = sessao.chamadas
    assert (method, url) == ("GET", URL_BUSCA)
    assert kwargs["timeout"] == (10.0, 20.0)
    assert kwargs["allow_redirects"] is False
    assert kwargs["headers"]["x-pagina-origem"] == "origem"
    assert not {"connection", "accept-encoding"} & {k.lower() for k in kwargs["headers"]}
    assert kwargs["verify"] is True


@pytest.mark.usefixtures("sem_brotli")
def test_resposta_do_curl_em_br_passa_pelo_gancho_da_sessao(curl_falso, monkeypatch):
    """O ``curl_cffi`` descomprime o ``br`` sozinho, e o adapter tira o ``Content-Encoding``: o gancho não a recusa."""
    original = _RespostaCurl.__init__

    def em_br(self: _RespostaCurl) -> None:
        original(self)
        self.headers.pares[1] = ("Content-Encoding", "br")

    monkeypatch.setattr(_RespostaCurl, "__init__", em_br)

    resp = _sessao_com_adapter().get(URL_BUSCA)

    assert resp.json() == {"status": "ok", "result": []}
    assert len(curl_falso.sessoes[0].chamadas) == 1


@pytest.mark.usefixtures("curl_falso")
def test_set_cookie_repetido_chega_separado():
    resp = _sessao_com_adapter().get(URL_BUSCA)

    assert resp.raw.headers.getlist("Set-Cookie") == ["bm_sz=1; Path=/", "_abck=2; Path=/"]


def test_caminho_de_ca_segue_para_o_curl(curl_falso):
    session = _sessao_com_adapter()
    session.verify = "/caminho/ca.pem"
    session.get(URL_BUSCA)

    [sessao] = curl_falso.sessoes
    assert sessao.chamadas[0][2]["verify"] == "/caminho/ca.pem"


def test_post_leva_o_corpo_do_formulario(curl_falso):
    """O formulário do ``POST`` do ``cjsg`` chega ao ``curl_cffi`` como corpo da requisição."""
    _sessao_com_adapter(SEARCH_URL).post(SEARCH_URL, data={"txtPesquisaLivre": "medicamento", "tema": "3"})

    [(method, url, kwargs)] = curl_falso.sessoes[0].chamadas
    assert (method, url) == ("POST", SEARCH_URL)
    assert kwargs["data"] == "txtPesquisaLivre=medicamento&tema=3"


def test_proxies_da_sessao_seguem_para_o_curl(curl_falso):
    """O proxy que o ``requests`` escolhe em ``proxies`` vai ao ``curl_cffi``; sem ele, nenhum, nem o do ambiente."""
    session = _sessao_com_adapter()
    session.get(URL_BUSCA, proxies={"https": "http://proxy.local:3128"})
    session.get(URL_BUSCA)
    # Proxy de outro esquema: o requests não o usa neste pedido.
    session.get(URL_BUSCA, proxies={"http": "http://proxy.local:3128"})

    sessao_curl = curl_falso.sessoes[0]
    com_proxy, sem_proxy, outro_esquema = (kwargs["proxies"] for _, _, kwargs in sessao_curl.chamadas)
    assert com_proxy == {"all": "http://proxy.local:3128"}
    assert (sem_proxy, outro_esquema) == (None, None)
    # O no_proxy do ambiente não pula o proxy escolhido, e sem proxy escolhido o do ambiente fica de fora.
    assert sessao_curl.noproxy == ["", "*", "*"]


@pytest.mark.usefixtures("curl_falso")
def test_status_e_reason_do_curl_chegam_ao_erro_http(monkeypatch):
    """O texto do status (``reason``) chega à resposta ``requests`` e à mensagem do ``raise_for_status``."""
    monkeypatch.setattr(_RespostaCurl, "status_code", 404)
    monkeypatch.setattr(_RespostaCurl, "reason", "Not Found")
    resp = _sessao_com_adapter().get(URL_BUSCA)

    assert (resp.status_code, resp.reason) == (404, "Not Found")
    with pytest.raises(requests.HTTPError, match=r"^404 Client Error: Not Found for url: "):
        resp.raise_for_status()


def test_reusa_a_sessao_curl_fecha_com_a_sessao_requests_e_reabre_depois(curl_falso):
    """A sessão ``curl_cffi`` serve as requisições até ``close``; a seguinte abre outra em vez de usar a fechada."""
    session = _sessao_com_adapter()
    session.get(URL_BUSCA)
    session.get(URL_BUSCA)
    session.close()
    resp = session.get(URL_BUSCA)

    assert resp.status_code == 200
    assert [s.fechada for s in curl_falso.sessoes] == [True, False]
    assert [len(s.chamadas) for s in curl_falso.sessoes] == [2, 1]
    assert [s.impersonate for s in curl_falso.sessoes] == ["chrome", "chrome"]


PROXY = {"https": "http://127.0.0.1:3128"}


@pytest.mark.parametrize(
    ("erro", "proxies", "esperada"),
    [
        (_CurlTimeout("connection timed out"), None, requests.ConnectTimeout),
        (_CurlTimeout("operation timed out", conectou=True), None, requests.ReadTimeout),
        (_CurlTimeout("connection timed out"), PROXY, requests.exceptions.ProxyError),
        (_CurlTimeout("proxy CONNECT aborted due to timeout", conectou=True), PROXY, requests.ReadTimeout),
        (_CurlConexao("connection refused"), None, requests.ConnectionError),
        (_CurlConexao("connection refused"), PROXY, requests.exceptions.ProxyError),
        (_CurlConexao("CONNECT tunnel failed, response 407", conectou=True, code=7), PROXY,
         requests.exceptions.ProxyError),
        (_CurlConexao("empty reply from server", conectou=True, code=52), PROXY, requests.ConnectionError),
        (_CurlConexao("Recv failure: Connection reset by peer", conectou=True, code=56, status=200), None,
         requests.exceptions.ChunkedEncodingError),
        (_CurlProxy("Proxy CONNECT aborted", conectou=True, code=56, status=200), PROXY,
         requests.exceptions.ProxyError),
        (_CurlConexao("connection refused"), {"https": "socks5://127.0.0.1:1080"}, requests.ConnectionError),
        (_CurlProxy("could not resolve proxy"), PROXY, requests.exceptions.ProxyError),
        (_CurlSSL("TLS connect error", conectou=True), None, requests.exceptions.SSLError),
        (_CurlIncompleta("97 bytes missing", conectou=True), None, requests.exceptions.ChunkedEncodingError),
        (_CurlChunked("chunked", conectou=True), None, requests.exceptions.ChunkedEncodingError),
        (_CurlHTTPError("HTTP/2 stream 3 reset by server", conectou=True, code=92), None, requests.ConnectionError),
        (_CurlHTTPError("HTTP/2 stream 1 reset by server", conectou=True, code=92, status=200), None,
         requests.exceptions.ChunkedEncodingError),
        (_CurlHTTPError("Error in the HTTP2 framing layer", conectou=True, code=16), None, requests.ConnectionError),
        (_CurlHTTPError("unrecognized content encoding", conectou=True, code=61), None,
         requests.exceptions.ContentDecodingError),
        (_CurlErro("código do curl sem classe própria"), None, requests.ConnectionError),
    ],
)
def test_erros_de_transporte_do_curl_viram_os_do_adapter_padrao_do_requests(curl_falso, erro, proxies, esperada):
    curl_falso.erro = erro
    session = _sessao_com_adapter()

    with pytest.raises(requests.RequestException) as info:
        session.get(URL_BUSCA, proxies=proxies)

    assert type(info.value) is esperada
    assert info.value.__cause__ is erro


@pytest.mark.parametrize(
    ("erro", "causa"),
    [
        (_CurlConexao("Empty reply from server", conectou=True, code=52), RemoteDisconnected),
        (_CurlConexao("Send failure: Broken pipe", conectou=True, code=55), BrokenPipeError),
        (_CurlConexao("Recv failure: Connection reset by peer", conectou=True, code=56), ConnectionResetError),
    ],
)
def test_conexao_fechada_antes_da_resposta_leva_a_causa_do_urllib3(curl_falso, erro, causa):
    curl_falso.erro = erro

    with pytest.raises(requests.ConnectionError) as info:
        _sessao_com_adapter().get(URL_BUSCA)

    assert type(info.value) is requests.ConnectionError
    assert type(info.value.args[0]) is causa
    assert str(info.value) == str(erro)
    assert conexao_fechada_pelo_servidor(info.value)


@pytest.mark.parametrize(
    "erro",
    [
        _CurlConexao("connection refused", code=7),
        # HTTP/2: o 16 e o 92 antes dos cabeçalhos também cobrem outros erros do protocolo.
        _CurlHTTPError("Error in the HTTP2 framing layer", conectou=True, code=16),
        _CurlHTTPError("HTTP/2 stream 1 reset by server", conectou=True, code=92),
    ],
)
def test_outra_queda_de_conexao_nao_e_a_conexao_fechada_pelo_servidor(curl_falso, erro):
    curl_falso.erro = erro

    with pytest.raises(requests.ConnectionError) as info:
        _sessao_com_adapter().get(URL_BUSCA)

    assert not conexao_fechada_pelo_servidor(info.value)


def test_erro_de_configuracao_do_curl_sobe_como_veio(curl_falso):
    curl_falso.erro = _CurlURLInvalida("URL inválida")

    with pytest.raises(_CurlURLInvalida):
        _sessao_com_adapter().get(URL_BUSCA)


@pytest.mark.usefixtures("tls_real")
def test_sem_o_extra_cposg_levanta_extra_ausente_com_a_instalacao(extra_ausente):
    extra_ausente("curl_cffi.requests")

    with pytest.raises(ExtraAusenteError, match=r"^TRF3: .*`curl_cffi`.*juscraper\[tls\]"):
        jus.scraper("trf3").cposg("5021122-65.2018.4.03.6100")


@pytest.mark.usefixtures("tls_real")
def test_cjsg_usa_o_tls_do_chrome_com_o_extra_e_fecha_a_sessao(curl_falso):
    """Com o extra, a busca sai pelo ``curl_cffi``; a sessão do ``curl_cffi`` fecha ao fim da busca.

    O ``curl_cffi`` falso responde JSON a tudo, então a busca para na checagem
    da lista de resultados; o que importa é por onde a requisição saiu.
    """
    with pytest.raises(RuntimeError, match="não é a lista de resultados"):
        jus.scraper("trf3", sleep_time=0).cjsg("medicamento", paginas=1, turmas_recursais=False)

    [sessao] = curl_falso.sessoes
    assert sessao.impersonate == "chrome"
    assert [(metodo, url) for metodo, url, _ in sessao.chamadas[:2]] == [
        ("GET", INDEX_URL.format(indice=0)),
        ("POST", SEARCH_URL),
    ]
    assert sessao.fechada


@pytest.mark.usefixtures("tls_real")
@responses.activate(registry=OrderedRegistry)
def test_cjsg_sem_o_extra_segue_com_requests(extra_ausente):
    """Sem o extra, o ``cjsg`` não levanta ``ExtraAusenteError``: a busca sai pelo ``requests``."""
    extra_ausente("curl_cffi.requests")
    add_search(corpo_busca(txtPesquisaLivre="medicamento"), "no_results.html")

    df = jus.scraper("trf3", sleep_time=0).cjsg(
        "medicamento", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES, turmas_recursais=False
    )

    assert df.empty
    assert len(responses.calls) == 3


@pytest.mark.usefixtures("tls_real")
@responses.activate(registry=OrderedRegistry)
def test_cjsg_com_o_extra_quebrado_avisa_e_segue_com_requests(monkeypatch):
    """O ``curl_cffi`` instalado que não carrega não derruba o ``cjsg``: aviso do erro, e a busca via ``requests``."""
    simular_extra_quebrado(monkeypatch, "curl_cffi")
    add_search(corpo_busca(txtPesquisaLivre="medicamento"), "no_results.html")

    with pytest.warns(UserWarning, match=rf"curl_cffi está instalado, mas não carrega .*{DEPENDENCIA_QUEBRADA}"):
        df = jus.scraper("trf3", sleep_time=0).cjsg(
            "medicamento", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES, turmas_recursais=False
        )

    assert df.empty
    assert len(responses.calls) == 3


@pytest.mark.usefixtures("tls_real")
@responses.activate
def test_cjsg_sem_o_extra_timeout_no_primeiro_pedido_manda_instalar_o_extra(extra_ausente, mocker):
    """Sem o extra, o timeout do primeiro pedido sobe com o tipo de sempre e uma nota com ``juscraper[tls]``.

    Em 09/12/2026, de IP residencial, o Akamai deixava sem resposta todo pedido
    do ``requests``, e o ``ReadTimeout`` das 4 tentativas não dizia o que fazer.
    """
    mocker.patch("time.sleep")
    extra_ausente("curl_cffi.requests")
    responses.get(INDEX_URL.format(indice=0), body=requests.ReadTimeout("read timed out"))

    with pytest.raises(requests.ReadTimeout) as info:
        jus.scraper("trf3", sleep_time=0).cjsg("medicamento", paginas=1, turmas_recursais=False)

    assert info.value.__notes__ == [NOTA_SEM_TLS]
    assert "pip install 'juscraper[tls]'" in NOTA_SEM_TLS
    assert len(responses.calls) == 4


@pytest.mark.usefixtures("tls_real")
@responses.activate
def test_cjsg_sem_o_extra_timeout_no_post_da_busca_tambem_traz_a_nota(extra_ausente, mocker):
    """A aba abre, e o ``POST`` da pesquisa fica sem resposta: o timeout também manda instalar o extra."""
    mocker.patch("time.sleep")
    extra_ausente("curl_cffi.requests")
    responses.get(INDEX_URL.format(indice=0), body=sample("index_acordaos.html"), content_type="text/html")
    responses.post(SEARCH_URL, body=requests.ReadTimeout("read timed out"))

    with pytest.raises(requests.ReadTimeout) as info:
        jus.scraper("trf3", sleep_time=0).cjsg("medicamento", paginas=1, turmas_recursais=False)

    assert info.value.__notes__ == [NOTA_SEM_TLS]
    assert [chamada.request.method for chamada in responses.calls] == ["GET"] + ["POST"] * 4


@pytest.mark.usefixtures("tls_real")
@responses.activate
def test_cjsg_sem_o_extra_queda_de_conexao_sobe_sem_a_nota(extra_ausente, mocker):
    """Queda de conexão (DNS, proxy, rede fora) não é o sintoma do Akamai: o erro sobe sem a nota."""
    mocker.patch("time.sleep")
    extra_ausente("curl_cffi.requests")
    responses.get(INDEX_URL.format(indice=0), body=requests.ConnectionError("Name or service not known"))

    with pytest.raises(requests.ConnectionError) as info:
        jus.scraper("trf3", sleep_time=0).cjsg("medicamento", paginas=1, turmas_recursais=False)

    assert not notas_do_erro(info.value)


@pytest.mark.usefixtures("tls_real")
def test_cjsg_com_o_extra_timeout_sobe_sem_a_nota(curl_falso, mocker):
    """Com o TLS de navegador montado, a nota não se aplica: o timeout sobe como veio."""
    mocker.patch("time.sleep")
    curl_falso.erro = _CurlTimeout("operation timed out", conectou=True)

    with pytest.raises(requests.ReadTimeout) as info:
        jus.scraper("trf3", sleep_time=0).cjsg("medicamento", paginas=1, turmas_recursais=False)

    assert not notas_do_erro(info.value)
