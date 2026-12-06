"""Testes ao vivo das movimentações dos processos físicos do STM (precisam de rede).

O WAF do portal recusa pedidos conforme o IP de origem; com o marker
``anti_bot``, esse bloqueio vira ``xfail`` e qualquer outra falha continua
reprovando.
"""
import pytest

import juscraper as jus

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]


def test_movimentacoes_dos_processos_da_busca_ao_vivo():
    """Os ids que ``listar_processos`` traz nos físicos levam às movimentações, com a data e o link do documento."""
    stm = jus.scraper("stm")
    processos = stm.listar_processos("0000104-29.2015.7.11.0111")
    ids = processos["id_processo"].dropna().tolist()
    assert ids

    df = stm.movimentacoes(ids)

    assert set(df["id_processo"]) == set(ids)
    assert df["motivo_falha"].isna().all()
    assert not df["vazio"].any()
    assert df["data"].notna().all()
    assert df["url_documento"].str.startswith("http://www2.stm.jus.br/upload/", na=True).all()
    assert df["url_documento"].notna().any()
