"""Testes ao vivo da busca de processos do STM (precisam de rede).

O WAF do portal recusa pedidos conforme o IP de origem; com o marker
``anti_bot``, esse bloqueio vira ``xfail`` e qualquer outra falha continua
reprovando.
"""
import pytest

import juscraper as jus
from juscraper.courts.stm.download import total_de_documentos
from juscraper.courts.stm.listar_processos_download import PROCESSOS_POR_PAGINA

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]


@pytest.fixture(scope="module")
def stm():
    return jus.scraper("stm")


def test_listar_processos_por_numero_ao_vivo(stm):
    """O mesmo número em três classes: três linhas, com a capa, as partes e os feitos relacionados."""
    df = stm.listar_processos("0000002-80.2014.7.10.0010")

    assert len(df) == 3
    assert (df["processo"] == "0000002-80.2014.7.10.0010").all()
    assert {"APELAÇÃO", "DESERÇÃO DE PRAÇA"} <= set(df["classe"])
    assert df["partes"].map(len).gt(0).all()


def test_listar_processos_filtros_e_pagina_cheia_ao_vivo(stm):
    """Um órgão em papel com mais de uma página: a primeira vem cheia, com o identificador das movimentações."""
    df = stm.listar_processos(orgao="1ª AUDITORIA(AER) DA 1ª CJM", meio="FÍSICO", paginas=1)

    assert len(df) == PROCESSOS_POR_PAGINA
    assert (df["meio"] == "FÍSICO").all()
    assert not df.duplicated(["processo", "classe", "orgao"]).any()
    assert df["id_processo"].notna().any()


def test_listar_processos_eletronicos_ao_vivo(stm):
    df = stm.listar_processos(orgao="CARTÓRIO DO JUÍZO DAS GARANTIAS NA AUDITORIA DA 4ª CJM", meio="ELETRÔNICO")

    assert len(df) > 0
    assert df["url_processo"].str.contains("eproc1g.stm.jus.br").all()
    assert df["data_autuacao"].notna().all()


def _total(brutos: list[str]) -> int:
    """O contador da página 1 baixada."""
    total = total_de_documentos(brutos[0])
    assert total is not None
    return total


# Filtros da coluna "Filtrar por", com os valores da auditoria de 17/12/2026 (#1127): o total cai e a página 1
# traz só o valor na coluna. O ``listar_processos_download`` dá o total (o contador) e a página 1 no mesmo pedido.


@pytest.fixture(scope="module")
def total_do_portal(stm) -> int:
    """Total da aba de processos sem termo nem filtro: o portal inteiro (159.701 em 17/12/2026)."""
    return _total(stm.listar_processos_download("", paginas=1))


def test_listar_processos_filtro_cjm_ao_vivo(stm, total_do_portal):
    """A tabela não tem a coluna da circunscrição: a conferência é pelo total e pelo órgão, que leva a CJM."""
    brutos = stm.listar_processos_download("", paginas=1, cjm="10ª CIRCUNSCRIÇÃO JUDICIÁRIA MILITAR - CE")

    assert 0 < _total(brutos) < total_do_portal
    assert stm.listar_processos_parse(brutos)["orgao"].str.contains("10ª CJM").all()


def test_listar_processos_filtro_conselho_ao_vivo(stm, total_do_portal):
    brutos = stm.listar_processos_download("", paginas=1, conselho="CONSELHO DE JUSTIÇA U - EXÉRCITO")

    assert 0 < _total(brutos) < total_do_portal
    assert set(stm.listar_processos_parse(brutos)["conselho"]) == {"CONSELHO DE JUSTIÇA U - EXÉRCITO"}


def test_listar_processos_filtro_classe_ao_vivo(stm, total_do_portal):
    brutos = stm.listar_processos_download("", paginas=1, classe="ACORDO DE NÃO PERSECUÇÃO PENAL")

    assert 0 < _total(brutos) < total_do_portal
    assert set(stm.listar_processos_parse(brutos)["classe"]) == {"ACORDO DE NÃO PERSECUÇÃO PENAL"}


def test_listar_processos_filtro_assunto_ao_vivo(stm, total_do_portal):
    """A coluna ``assunto`` é a lista dos assuntos do processo, cada um com o caminho na tabela de assuntos."""
    brutos = stm.listar_processos_download("", paginas=1, assunto="CRIMES CONTRA O PATRIMÔNIO")

    assert 0 < _total(brutos) < total_do_portal
    assuntos = stm.listar_processos_parse(brutos)["assunto"]
    assert all(any("CRIMES CONTRA O PATRIMÔNIO" in assunto for assunto in lista) for lista in assuntos)


def test_listar_processos_filtro_situacao_ao_vivo(stm, total_do_portal):
    brutos = stm.listar_processos_download("", paginas=1, situacao="AGUARDANDO BAIXA")

    assert 0 < _total(brutos) < total_do_portal
    assert set(stm.listar_processos_parse(brutos)["situacao"]) == {"AGUARDANDO BAIXA"}
