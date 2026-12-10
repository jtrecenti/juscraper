"""Testes ao vivo da busca de processos do STM (precisam de rede).

O WAF do portal recusa pedidos conforme o IP de origem; com o marker
``anti_bot``, esse bloqueio vira ``xfail`` e qualquer outra falha continua
reprovando.
"""
import pytest

import juscraper as jus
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
