"""``PDPJ_REFRESH``: o refresh offline numa variável de ambiente, para a máquina sem o cache."""
from urllib.parse import parse_qs

import pytest
import requests
import responses

import juscraper as jus
from juscraper.aggregators._pdpj_sso.cache import caminho_cache, carregar_credencial_cache, salvar_credencial
from juscraper.aggregators._pdpj_sso.credencial import CredencialPdpj
from juscraper.aggregators._pdpj_sso.renovacao import CLIENT_ID, URL_EMISSAO, URL_LOGOUT, AuthPdpj
from tests.pdpj_sso._jwt import token

_API = "https://portaldeservicos.pdpj.jus.br/api/v2/processos/"
_DO_AMBIENTE = token(None, sub="ambiente", typ="Offline")
_RENOVADO = CredencialPdpj(token(28800, sub="ambiente"), token(None, sub="ambiente-2", typ="Offline"))
_DO_CACHE = CredencialPdpj(token(28800, sub="cache"), token(None, sub="cache", typ="Offline"))


@pytest.fixture(params=["jusbr", "pdpj"])
def nome(request):
    return request.param


def _emissao(mocked, status=200, **kwargs):
    if status != 200:
        return mocked.post(URL_EMISSAO, status=status, json={"error": "invalid_grant"}, **kwargs)
    corpo = {"access_token": _RENOVADO.access_token, "refresh_token": _RENOVADO.refresh_token}
    return mocked.post(URL_EMISSAO, json=corpo, **kwargs)


def _corpos(chamadas):
    return [{chave: valores[0] for chave, valores in parse_qs(c.request.body).items()} for c in chamadas]


def test_troca_o_refresh_do_ambiente_e_instala_sem_gravar_o_cache(nome, monkeypatch):
    monkeypatch.setenv("PDPJ_REFRESH", f"  {_DO_AMBIENTE}\n")
    with responses.RequestsMock() as mocked:
        emissao = _emissao(mocked)

        scraper = jus.scraper(nome)

    assert _corpos(emissao.calls) == [
        {"grant_type": "refresh_token", "refresh_token": _DO_AMBIENTE, "client_id": CLIENT_ID}
    ]
    assert scraper.token == _RENOVADO.access_token
    assert scraper.session.headers["Authorization"] == f"Bearer {_RENOVADO.access_token}"
    assert isinstance(scraper.session.auth, AuthPdpj)
    assert scraper.session.auth.credencial.refresh_token == _RENOVADO.refresh_token
    # A variavel e a fonte: nada vai para o disco, nem a rotacao.
    assert scraper.session.auth.ler_cache is None
    assert not caminho_cache().exists()


def test_o_ambiente_vale_antes_do_cache(nome, monkeypatch):
    salvar_credencial(_DO_CACHE)
    monkeypatch.setenv("PDPJ_REFRESH", _DO_AMBIENTE)
    with responses.RequestsMock() as mocked:
        _emissao(mocked)

        scraper = jus.scraper(nome)

    assert scraper.token == _RENOVADO.access_token
    assert carregar_credencial_cache() == _DO_CACHE


def test_o_jwt_do_ambiente_vale_antes_e_dispensa_o_pedido(nome, monkeypatch):
    acesso = token(3600, sub="jwt")
    monkeypatch.setenv("PDPJ_JWT", acesso)
    monkeypatch.setenv("PDPJ_REFRESH", _DO_AMBIENTE)
    with responses.RequestsMock() as mocked:
        scraper = jus.scraper(nome)

        assert len(mocked.calls) == 0
    assert scraper.token == acesso


@pytest.mark.parametrize(
    "falha", [400, 503, requests.ConnectionError("recusada")], ids=["recusado", "http-503", "rede"]
)
def test_refresh_que_nao_serve_avisa_sem_o_token_e_segue_para_o_cache(nome, monkeypatch, falha):
    salvar_credencial(_DO_CACHE)
    monkeypatch.setenv("PDPJ_REFRESH", _DO_AMBIENTE)
    with responses.RequestsMock() as mocked:
        if isinstance(falha, int):
            _emissao(mocked, status=falha)
        else:
            mocked.post(URL_EMISSAO, body=falha)

        with pytest.warns(UserWarning, match="PDPJ_REFRESH nao serviu") as avisos:
            scraper = jus.scraper(nome)

    assert all(_DO_AMBIENTE not in str(aviso.message) for aviso in avisos)
    assert scraper.token == _DO_CACHE.access_token


def test_refresh_recusado_sem_cache_deixa_sem_token(nome, monkeypatch):
    monkeypatch.setenv("PDPJ_REFRESH", _DO_AMBIENTE)
    with responses.RequestsMock() as mocked:
        _emissao(mocked, status=400)

        with pytest.warns(UserWarning, match="PDPJ_REFRESH"):
            scraper = jus.scraper(nome)

    assert scraper.token is None


def test_vazio_e_o_mesmo_que_ausente(nome, monkeypatch):
    monkeypatch.setenv("PDPJ_REFRESH", "   ")
    with responses.RequestsMock() as mocked:
        scraper = jus.scraper(nome)

        assert len(mocked.calls) == 0
    assert scraper.token is None


def test_renovacao_seguinte_fica_na_memoria(nome, monkeypatch):
    monkeypatch.setenv("PDPJ_REFRESH", _DO_AMBIENTE)
    vencido = CredencialPdpj(token(-60, sub="ambiente"), _RENOVADO.refresh_token)
    rotacionado = CredencialPdpj(token(28800, sub="ambiente-3"), token(None, sub="ambiente-3", typ="Offline"))
    with responses.RequestsMock() as mocked:
        mocked.post(URL_EMISSAO, json={"access_token": vencido.access_token, "refresh_token": vencido.refresh_token})
        scraper = jus.scraper(nome)
        mocked.post(
            URL_EMISSAO, json={"access_token": rotacionado.access_token, "refresh_token": rotacionado.refresh_token}
        )
        mocked.get(_API, status=200)

        scraper.session.get(_API)

    assert scraper.token == rotacionado.access_token
    assert scraper.session.auth.credencial.refresh_token == rotacionado.refresh_token
    assert not caminho_cache().exists()


def test_sair_revoga_a_sessao_do_refresh_do_ambiente(nome, monkeypatch):
    monkeypatch.setenv("PDPJ_REFRESH", _DO_AMBIENTE)
    with responses.RequestsMock() as mocked:
        _emissao(mocked)
        scraper = jus.scraper(nome)
        logout = mocked.post(URL_LOGOUT, status=204)

        assert scraper.sair() is True

    assert [corpo["refresh_token"] for corpo in _corpos(logout.calls)] == [_RENOVADO.refresh_token]
    assert scraper.token is None
