"""Token offline do SSO do PJe: o pedido com ``prompt=none``, a troca do código e o ``manter_login=True``."""
import base64
import hashlib
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
import requests
import responses

import juscraper as jus
from juscraper.aggregators._pdpj_sso.cache import carregar_credencial_cache, salvar_credencial
from juscraper.aggregators._pdpj_sso.credencial import CredencialPdpj
from juscraper.aggregators._pdpj_sso.offline import (
    ESCOPO_OFFLINE,
    REDIRECT_URI,
    URL_AUTORIZACAO,
    TokenOfflineError,
    pedir_token_offline,
)
from juscraper.aggregators._pdpj_sso.renovacao import CLIENT_ID, URL_EMISSAO
from tests.pdpj_sso._jwt import token

_LOGIN = "juscraper.aggregators._pdpj_sso.mixin.obter_credencial_govbr"
_API = "https://portaldeservicos.pdpj.jus.br/api/v2/processos/"
_COOKIES = [
    {"name": "KEYCLOAK_IDENTITY", "value": "identidade", "domain": "sso.cloud.pje.jus.br", "path": "/auth/realms/pje/"},
    {"name": "KEYCLOAK_SESSION", "value": "sessao", "domain": "sso.cloud.pje.jus.br", "path": "/auth/realms/pje/"},
]
# Como o SSO os emitiu nas medições de 22 a 24/12/2026: access de 8 h e refresh ``typ=Offline`` sem ``exp``.
_ACCESS_OFFLINE = token(28800, sub="offline", typ="Bearer")
_REFRESH_OFFLINE = token(None, sub="offline", typ="Offline")
_DO_PORTAL = CredencialPdpj(token(300, sub="portal"), token(1800, sub="portal", typ="Refresh"))


class _Sso:
    """O SSO falso: responde ao pedido de autorização e guarda o que recebeu."""

    def __init__(self, mocked, *, erro=None, estado=None, codigo="codigo-1", status=302):
        self.pedidos: list[dict[str, str]] = []
        self.cookies: list[str] = []
        self._erro, self._estado, self._codigo, self._status = erro, estado, codigo, status
        mocked.add_callback(responses.GET, URL_AUTORIZACAO, callback=self._autorizar)

    def _autorizar(self, request):
        params = {chave: valores[0] for chave, valores in parse_qs(urlparse(request.url).query).items()}
        self.pedidos.append(params)
        self.cookies.append(request.headers.get("Cookie", ""))
        if self._status != 302:
            return self._status, {}, "<html>pagina de login</html>"
        volta = {"state": self._estado or params["state"], "session_state": "s"}
        volta |= {"error": self._erro} if self._erro else {"code": self._codigo} if self._codigo else {}
        return 302, {"Location": f"{REDIRECT_URI}?{urlencode(volta)}"}, ""


def _troca(mocked, *, status=200, corpo=None):
    corpo = corpo if corpo is not None else {
        "access_token": _ACCESS_OFFLINE, "refresh_token": _REFRESH_OFFLINE,
        "expires_in": 28800, "refresh_expires_in": 0, "scope": "openid offline_access profile email",
    }
    return mocked.post(URL_EMISSAO, status=status, json=corpo)


def _desafio(verificador: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()


def test_pedido_silencioso_com_a_sessao_viva_devolve_o_refresh_offline():
    with responses.RequestsMock() as mocked:
        sso = _Sso(mocked)
        troca = _troca(mocked)

        assert pedir_token_offline(_COOKIES) == CredencialPdpj(_ACCESS_OFFLINE, _REFRESH_OFFLINE)

    (pedido,) = sso.pedidos
    assert {chave: pedido[chave] for chave in ("client_id", "redirect_uri", "response_type", "response_mode")} == {
        "client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI, "response_type": "code", "response_mode": "query",
    }
    assert pedido["scope"] == ESCOPO_OFFLINE
    assert pedido["prompt"] == "none"
    assert pedido["code_challenge_method"] == "S256"
    assert pedido["state"]
    assert pedido["nonce"]
    assert "KEYCLOAK_IDENTITY=identidade" in sso.cookies[0]
    assert "KEYCLOAK_SESSION=sessao" in sso.cookies[0]
    corpo = parse_qs(troca.calls[0].request.body)
    assert {chave: valores[0] for chave, valores in corpo.items() if chave != "code_verifier"} == {
        "grant_type": "authorization_code", "code": "codigo-1", "redirect_uri": REDIRECT_URI, "client_id": CLIENT_ID,
    }
    # O PKCE fecha: o verificador da troca e o do desafio do pedido.
    assert _desafio(corpo["code_verifier"][0]) == pedido["code_challenge"]


def test_sessao_do_sso_encerrada_responde_login_required_sem_troca():
    with responses.RequestsMock() as mocked:
        _Sso(mocked, erro="login_required")

        with pytest.raises(TokenOfflineError, match=r"ja nao estava ativa \(login_required\)"):
            pedir_token_offline(_COOKIES)

        assert [c.request.method for c in mocked.calls] == ["GET"]


def test_outro_erro_do_sso_sai_com_o_codigo_do_erro():
    with responses.RequestsMock() as mocked:
        _Sso(mocked, erro="invalid_scope")

        with pytest.raises(TokenOfflineError, match=r"recusou o pedido \(invalid_scope\)"):
            pedir_token_offline(_COOKIES)


def test_troca_do_codigo_recusada_diz_o_status_e_o_erro():
    with responses.RequestsMock() as mocked:
        _Sso(mocked)
        _troca(mocked, status=400, corpo={"error": "invalid_grant", "error_description": "Code not valid"})

        with pytest.raises(TokenOfflineError, match=r"recusou a troca do codigo \(HTTP 400, invalid_grant\)"):
            pedir_token_offline(_COOKIES)


def test_refresh_que_nao_e_offline_e_recusado():
    """Sem o escopo concedido, o refresh seria o comum, que morre com a sessão do SSO."""
    with responses.RequestsMock() as mocked:
        _Sso(mocked)
        _troca(mocked, corpo={"access_token": _ACCESS_OFFLINE, "refresh_token": token(1800, typ="Refresh")})

        with pytest.raises(TokenOfflineError, match=r"nao concedeu o acesso offline \(refresh do tipo Refresh\)"):
            pedir_token_offline(_COOKIES)


@pytest.mark.parametrize(
    "corpo",
    [{"access_token": _ACCESS_OFFLINE}, {"refresh_token": _REFRESH_OFFLINE}, ["lista"]],
    ids=["sem-refresh", "sem-access", "nao-objeto"],
)
def test_troca_sem_os_dois_tokens_e_recusada(corpo):
    with responses.RequestsMock() as mocked:
        _Sso(mocked)
        _troca(mocked, corpo=corpo)

        with pytest.raises(TokenOfflineError, match="sem devolver access e refresh"):
            pedir_token_offline(_COOKIES)


def test_resposta_a_outro_pedido_e_recusada_sem_troca():
    with responses.RequestsMock() as mocked:
        _Sso(mocked, estado="de-outro-pedido")

        with pytest.raises(TokenOfflineError, match="state diferente"):
            pedir_token_offline(_COOKIES)

        assert [c.request.method for c in mocked.calls] == ["GET"]


def test_redirecionamento_sem_codigo_e_recusado():
    with responses.RequestsMock() as mocked:
        _Sso(mocked, codigo=None)

        with pytest.raises(TokenOfflineError, match="sem o codigo"):
            pedir_token_offline(_COOKIES)


def test_sso_que_mostra_a_tela_de_login_em_vez_de_redirecionar():
    with responses.RequestsMock() as mocked:
        _Sso(mocked, status=200)

        with pytest.raises(TokenOfflineError, match="HTTP 200 sem redirecionar"):
            pedir_token_offline(_COOKIES)


def test_sso_fora_do_ar():
    with responses.RequestsMock() as mocked:
        mocked.get(URL_AUTORIZACAO, body=requests.ConnectionError("recusada"))

        with pytest.raises(TokenOfflineError, match=r"nao respondeu \(ConnectionError\)"):
            pedir_token_offline(_COOKIES)


# --- auth_govbr(manter_login=True) ---------------------------------------------------------


@pytest.fixture(params=["jusbr", "pdpj"])
def scraper(request):
    return jus.scraper(request.param)


def _login_com_cookies(mocker, cookies=_COOKIES, credencial=_DO_PORTAL):
    """O login do navegador trocado por um que entrega ``credencial`` e copia ``cookies`` na lista pedida."""

    def login(*, cookies_do_sso, **_timeout_e_navegador):
        if cookies_do_sso is not None:
            cookies_do_sso.extend(cookies)
        return credencial

    return mocker.patch(_LOGIN, side_effect=login)


def test_manter_login_instala_e_grava_a_credencial_offline(mocker, scraper):
    _login_com_cookies(mocker)
    with responses.RequestsMock() as mocked:
        _Sso(mocked)
        _troca(mocked)

        assert scraper.auth_govbr(manter_login=True) is True

    offline = CredencialPdpj(_ACCESS_OFFLINE, _REFRESH_OFFLINE)
    assert scraper.token == _ACCESS_OFFLINE
    assert scraper.session.auth.credencial == offline
    assert carregar_credencial_cache() == offline


@pytest.mark.parametrize(
    ("configurar", "motivo"),
    [
        (lambda mocked: _Sso(mocked, erro="login_required"), "login_required"),
        (lambda mocked: (_Sso(mocked), _troca(mocked, status=400, corpo={"error": "invalid_grant"})), "invalid_grant"),
    ],
    ids=["login-required", "troca-recusada"],
)
def test_manter_login_que_falha_avisa_e_segue_com_o_token_do_portal(mocker, scraper, configurar, motivo):
    _login_com_cookies(mocker)
    with responses.RequestsMock() as mocked:
        configurar(mocked)

        with pytest.warns(UserWarning, match=rf"O token offline do PDPJ nao veio: .*{motivo}.*segue com o token"):
            assert scraper.auth_govbr(manter_login=True) is True

    assert scraper.token == _DO_PORTAL.access_token
    assert scraper.session.auth.credencial == _DO_PORTAL
    assert carregar_credencial_cache() == _DO_PORTAL


def test_manter_login_sem_cookies_avisa_sem_pedir_ao_sso(mocker, scraper):
    _login_com_cookies(mocker, cookies=[])
    with responses.RequestsMock() as mocked:
        with pytest.warns(UserWarning, match="fechou antes de os cookies do SSO serem lidos"):
            scraper.auth_govbr(manter_login=True)

        assert not mocked.calls
    assert scraper.token == _DO_PORTAL.access_token


def test_sem_manter_login_nao_copia_cookies_nem_pede_ao_sso(mocker, scraper):
    login = _login_com_cookies(mocker)
    with responses.RequestsMock() as mocked:
        scraper.auth_govbr()

        assert not mocked.calls
    login.assert_called_once_with(timeout=300.0, navegador=None, cookies_do_sso=None)
    assert carregar_credencial_cache() == _DO_PORTAL


def test_manter_login_pede_a_lista_de_cookies_ao_login(mocker, scraper):
    login = _login_com_cookies(mocker)
    with responses.RequestsMock() as mocked:
        _Sso(mocked)
        _troca(mocked)
        scraper.auth_govbr(manter_login=True)

    assert login.call_args.kwargs["cookies_do_sso"] == _COOKIES


# --- O refresh offline no cache ------------------------------------------------------------


def test_renovacao_do_offline_grava_o_refresh_rotacionado_no_cache(mocker):
    """Medido entre 22 e 24/12/2026: cada renovação devolve outro refresh offline, que substitui o anterior."""
    # Access a 10 s do fim, dentro da margem de renovação.
    inicial = CredencialPdpj(token(10, sub="offline-1", typ="Bearer"), token(None, sub="offline-1", typ="Offline"))
    _login_com_cookies(mocker)
    mocker.patch("juscraper.aggregators._pdpj_sso.mixin.pedir_token_offline", return_value=inicial)
    scraper = jus.scraper("pdpj")
    scraper.auth_govbr(manter_login=True)
    rotacionado = CredencialPdpj(
        token(28800, sub="offline-2", typ="Bearer"), token(None, sub="offline-2", typ="Offline")
    )
    with responses.RequestsMock() as mocked:
        renovacao = mocked.post(
            URL_EMISSAO,
            json={"access_token": rotacionado.access_token, "refresh_token": rotacionado.refresh_token},
        )
        mocked.get(_API, status=200)

        scraper.session.get(_API)

    assert parse_qs(renovacao.calls[0].request.body)["refresh_token"] == [inicial.refresh_token]
    assert carregar_credencial_cache() == rotacionado
    assert jus.scraper("jusbr").token == rotacionado.access_token


def test_refresh_offline_sem_exp_no_cache_serve_com_o_access_vencido():
    """O offline não tem ``exp``: a instância nova o carrega e renova, mesmo com o access de 8 h vencido."""
    vencido = CredencialPdpj(token(-3600, typ="Bearer"), _REFRESH_OFFLINE)
    salvar_credencial(vencido)
    scraper = jus.scraper("pdpj")
    assert scraper.token == vencido.access_token
    with responses.RequestsMock() as mocked:
        mocked.post(URL_EMISSAO, json={"access_token": _ACCESS_OFFLINE, "refresh_token": _REFRESH_OFFLINE})
        mocked.get(_API, status=200)

        scraper.session.get(_API)

    assert scraper.token == _ACCESS_OFFLINE
    assert carregar_credencial_cache() == CredencialPdpj(_ACCESS_OFFLINE, _REFRESH_OFFLINE)
