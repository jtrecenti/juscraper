"""``sair()``: revoga no SSO a sessão do refresh token e apaga o cache."""
from urllib.parse import parse_qs

import pytest
import requests
import responses

import juscraper as jus
from juscraper.aggregators._pdpj_sso.cache import caminho_cache, salvar_credencial
from juscraper.aggregators._pdpj_sso.credencial import CredencialPdpj
from juscraper.aggregators._pdpj_sso.renovacao import (
    CLIENT_ID,
    URL_EMISSAO,
    URL_LOGOUT,
    RenovacaoPdpjError,
    SsoPdpjIndisponivelError,
)
from tests.pdpj_sso._jwt import token

_OFFLINE = CredencialPdpj(token(28800, sub="offline"), token(None, sub="offline", typ="Offline"))


@pytest.fixture(params=["jusbr", "pdpj"])
def nome(request):
    return request.param


def _corpos(chamadas):
    return [{chave: valores[0] for chave, valores in parse_qs(c.request.body).items()} for c in chamadas]


def test_sair_revoga_o_refresh_apaga_o_cache_e_tira_o_token(nome):
    salvar_credencial(_OFFLINE)
    scraper = jus.scraper(nome)
    with responses.RequestsMock() as mocked:
        logout = mocked.post(URL_LOGOUT, status=204)

        assert scraper.sair() is True

    assert _corpos(logout.calls) == [{"client_id": CLIENT_ID, "refresh_token": _OFFLINE.refresh_token}]
    assert not caminho_cache().exists()
    assert scraper.token is None
    assert "Authorization" not in scraper.session.headers
    assert scraper.session.auth is None
    with pytest.raises(RuntimeError, match="auth_govbr"):
        scraper.cpopg("0000000-00.0000.0.00.0000")
    # A instância seguinte não acha credencial.
    assert jus.scraper(nome).token is None


def test_sair_revoga_o_refresh_da_instancia_e_o_do_cache_quando_diferem(nome):
    salvar_credencial(_OFFLINE)
    scraper = jus.scraper(nome)
    outro = CredencialPdpj(token(28800, sub="outro"), token(None, sub="outro", typ="Offline"))
    salvar_credencial(outro)
    with responses.RequestsMock() as mocked:
        logout = mocked.post(URL_LOGOUT, status=204)

        assert scraper.sair() is True

    assert [corpo["refresh_token"] for corpo in _corpos(logout.calls)] == [_OFFLINE.refresh_token, outro.refresh_token]


def test_refresh_ja_recusado_pelo_sso_ainda_apaga_o_cache(nome):
    salvar_credencial(_OFFLINE)
    scraper = jus.scraper(nome)
    with responses.RequestsMock() as mocked:
        mocked.post(URL_LOGOUT, status=400, json={"error": "invalid_grant"})

        assert scraper.sair() is False

    assert not caminho_cache().exists()
    assert scraper.token is None


@pytest.mark.parametrize("falha", [503, requests.ConnectionError("recusada")], ids=["http-503", "rede"])
def test_sso_fora_do_ar_levanta_e_mantem_o_cache_para_tentar_de_novo(nome, falha):
    salvar_credencial(_OFFLINE)
    scraper = jus.scraper(nome)
    with responses.RequestsMock() as mocked:
        if isinstance(falha, int):
            mocked.post(URL_LOGOUT, status=falha)
        else:
            mocked.post(URL_LOGOUT, body=falha)

        with pytest.raises(SsoPdpjIndisponivelError, match="encerrar a sessao"):
            scraper.sair()

    assert caminho_cache().exists()
    assert scraper.token == _OFFLINE.access_token


def test_sem_refresh_nao_pede_ao_sso(nome):
    scraper = jus.scraper(nome)
    scraper.auth(token(sub="copiado-do-devtools"))
    with responses.RequestsMock() as mocked:
        assert scraper.sair() is False

        assert not mocked.calls
    assert scraper.token is None


def test_depois_de_sair_a_renovacao_e_recusada():
    """Medido entre 22 e 24/12/2026: depois do logout, a renovação com o mesmo refresh dá 400 ``invalid_grant``."""
    salvar_credencial(CredencialPdpj(token(10, sub="quase-vencido"), _OFFLINE.refresh_token))
    outra = jus.scraper("pdpj")
    with responses.RequestsMock() as mocked:
        mocked.post(URL_LOGOUT, status=204)
        mocked.post(URL_EMISSAO, status=400, json={"error": "invalid_grant"})
        jus.scraper("jusbr").sair()

        with pytest.raises(RenovacaoPdpjError):
            outra.session.get("https://portaldeservicos.pdpj.jus.br/api/v2/processos/")
