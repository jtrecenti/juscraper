"""Cache local da credencial e ordem de busca da credencial padrao."""
import json
import logging
import sys

import pytest

import juscraper as jus
from juscraper.aggregators._pdpj_sso import cache
from juscraper.aggregators._pdpj_sso.cache import (
    caminho_cache,
    carregar_credencial_cache,
    carregar_credencial_padrao,
    salvar_credencial,
)
from juscraper.aggregators._pdpj_sso.credencial import CredencialPdpj
from juscraper.aggregators._pdpj_sso.renovacao import AuthPdpj
from tests.pdpj_sso._jwt import token


def test_caminho_segue_xdg_config_home(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert caminho_cache() == tmp_path / "juscraper" / "pdpj_token.json"


def test_ida_e_volta_preserva_os_dois_tokens():
    credencial = CredencialPdpj(token(), token(7200))
    salvar_credencial(credencial)
    assert carregar_credencial_cache() == credencial


@pytest.mark.skipif(sys.platform == "win32", reason="permissao POSIX")
def test_arquivo_legivel_so_pelo_dono():
    caminho = salvar_credencial(CredencialPdpj(token()))
    assert caminho.stat().st_mode & 0o777 == 0o600
    assert caminho.parent.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize("conteudo", ["{nao e json", "[]", '{"refresh_token": "x"}'])
def test_cache_corrompido_vira_none(conteudo):
    caminho = caminho_cache()
    caminho.parent.mkdir(parents=True)
    caminho.write_text(conteudo, encoding="utf-8")
    assert carregar_credencial_cache() is None


def test_sem_cache_nem_ambiente_nada_e_carregado():
    assert carregar_credencial_padrao(("PDPJ_JWT",)) is None
    scraper = jus.scraper("pdpj")
    assert scraper.token is None
    assert scraper.session.auth is None


def test_precedencia_token_explicito_vence_ambiente_e_cache(monkeypatch):
    explicito, do_env, do_cache = token(sub="explicito"), token(sub="env"), token(sub="cache")
    monkeypatch.setenv("PDPJ_JWT", do_env)
    salvar_credencial(CredencialPdpj(do_cache))
    assert jus.scraper("jusbr", token=explicito).token == explicito
    assert jus.scraper("pdpj", token=explicito).token == explicito


def test_precedencia_pdpj_jwt_antes_de_jusbr_jwt_antes_do_cache(monkeypatch):
    pdpj, jusbr, cache = token(sub="pdpj"), token(sub="jusbr"), token(sub="cache")
    salvar_credencial(CredencialPdpj(cache))
    assert jus.scraper("jusbr").token == cache
    monkeypatch.setenv("JUSBR_JWT", jusbr)
    assert jus.scraper("jusbr").token == jusbr
    monkeypatch.setenv("PDPJ_JWT", pdpj)
    assert jus.scraper("jusbr").token == pdpj


def test_pdpj_nao_le_jusbr_jwt(monkeypatch):
    monkeypatch.setenv("JUSBR_JWT", token())
    assert jus.scraper("pdpj").token is None


def test_candidato_vencido_e_ignorado_com_aviso_sem_o_token(monkeypatch, caplog):
    vencido = token(-60, sub="segredo-vencido")
    do_cache = token(sub="cache")
    monkeypatch.setenv("PDPJ_JWT", vencido)
    salvar_credencial(CredencialPdpj(do_cache))
    with caplog.at_level(logging.WARNING):
        scraper = jus.scraper("pdpj")
    assert scraper.token == do_cache
    assert "PDPJ_JWT" in caplog.text
    assert vencido not in caplog.text


def test_access_vencido_com_refresh_vigente_e_carregado():
    credencial = CredencialPdpj(token(-60), token(3600))
    salvar_credencial(credencial)
    scraper = jus.scraper("jusbr")
    assert scraper.token == credencial.access_token
    assert isinstance(scraper.session.auth, AuthPdpj)
    assert scraper.session.auth.credencial == credencial


def test_access_vencido_sem_refresh_vigente_nao_e_carregado():
    salvar_credencial(CredencialPdpj(token(-60), token(-10)))
    assert jus.scraper("jusbr").token is None


def test_access_malformado_nao_e_carregado(monkeypatch):
    monkeypatch.setenv("PDPJ_JWT", "nao-e-jwt")
    assert jus.scraper("pdpj").token is None


def test_repr_nao_mostra_os_tokens():
    credencial = CredencialPdpj("ACCESS-SECRETO", "REFRESH-SECRETO")
    assert "SECRETO" not in repr(credencial)


def test_gravacao_que_falha_apaga_o_temporario_e_preserva_o_cache(mocker):
    anterior = CredencialPdpj(token(), token(7200))
    salvar_credencial(anterior)
    mocker.patch("juscraper.aggregators._pdpj_sso.cache.json.dump", side_effect=OSError("disco cheio"))

    with pytest.raises(OSError, match="disco cheio"):
        salvar_credencial(CredencialPdpj(token(60)))

    assert [p.name for p in caminho_cache().parent.iterdir()] == ["pdpj_token.json"]
    assert carregar_credencial_cache() == anterior


@pytest.mark.parametrize("xdg", [None, ""], ids=["sem-xdg", "xdg-vazio"])
def test_caminho_sem_xdg_config_home_usa_o_config_da_casa(monkeypatch, tmp_path, xdg):
    if xdg is None:
        monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_CONFIG_HOME", xdg)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert caminho_cache() == tmp_path / ".config" / "juscraper" / "pdpj_token.json"


def test_primeira_gravacao_cria_as_pastas_que_faltam(monkeypatch, tmp_path):
    """Sem ``~/.config`` (maquina nova), a gravacao cria a arvore inteira."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "nao" / "existe"))
    credencial = CredencialPdpj(token())
    assert salvar_credencial(credencial) == tmp_path / "nao" / "existe" / "juscraper" / "pdpj_token.json"
    assert carregar_credencial_cache() == credencial


def test_gravacao_escreve_num_temporario_oculto_na_pasta_do_cache(mocker):
    """O temporario fica ao lado do destino, para o ``replace`` ser atomico, e nao aparece numa listagem comum."""
    pasta = caminho_cache().parent
    vistos: list[str] = []
    dump_original = cache.json.dump

    def dump(*args, **kwargs):
        vistos.extend(p.name for p in pasta.iterdir())
        dump_original(*args, **kwargs)

    mocker.patch.object(cache.json, "dump", side_effect=dump)
    salvar_credencial(CredencialPdpj(token()))

    assert len(vistos) == 1
    assert vistos[0].startswith(".pdpj_token.")
    assert vistos[0].endswith(".tmp")


@pytest.mark.parametrize(
    "dados",
    [{"access_token": ""}, {"access_token": 123}, {"access_token": None}],
    ids=["vazio", "numero", "nulo"],
)
def test_cache_com_access_token_que_nao_e_texto_vira_none(dados):
    caminho = caminho_cache()
    caminho.parent.mkdir(parents=True)
    caminho.write_text(json.dumps(dados), encoding="utf-8")
    assert carregar_credencial_cache() is None


@pytest.mark.parametrize("refresh", ["", 5, None], ids=["vazio", "numero", "nulo"])
def test_refresh_que_nao_e_texto_vira_none(refresh):
    access = token()
    caminho = caminho_cache()
    caminho.parent.mkdir(parents=True)
    caminho.write_text(json.dumps({"access_token": access, "refresh_token": refresh}), encoding="utf-8")
    assert carregar_credencial_cache() == CredencialPdpj(access, None)


def test_token_do_ambiente_nao_le_nem_grava_o_cache_nas_renovacoes(monkeypatch):
    """So a credencial que veio do cache renova pelo cache."""
    monkeypatch.setenv("PDPJ_JWT", token())
    auth = jus.scraper("pdpj").session.auth
    assert isinstance(auth, AuthPdpj)
    assert auth.ler_cache is None


def test_credencial_do_cache_renova_pelo_cache():
    salvar_credencial(CredencialPdpj(token(), token(7200)))
    auth = jus.scraper("pdpj").session.auth
    assert isinstance(auth, AuthPdpj)
    assert auth.ler_cache is carregar_credencial_cache


def test_variavel_de_ambiente_ausente_nao_gera_aviso(caplog):
    salvar_credencial(CredencialPdpj(token()))
    with caplog.at_level(logging.WARNING):
        assert carregar_credencial_padrao(("PDPJ_JWT",)) is not None
    assert caplog.text == ""
