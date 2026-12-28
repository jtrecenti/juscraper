"""Testes ao vivo do raspador do CNJ."""
import pytest

import juscraper as jus

pytestmark = pytest.mark.integration


def test_justica_em_numeros_ao_vivo(tmp_path):
    """As somas dos tribunais dão o total que o próprio CNJ publica."""
    cnj = jus.scraper("cnj", cache_path=tmp_path)
    tabela = cnj.listar_justica_em_numeros(ramo="Estadual", indicadores="mag", totais=True)

    totais = tabela[tabela["tribunal"] == "TJ"].set_index("ano")["mag"]
    dos_tribunais = tabela[tabela["tribunal"] != "TJ"].groupby("ano")["mag"].sum()
    assert dos_tribunais.to_dict() == totais.to_dict()
    assert len(cnj.listar_indicadores()) > 1000
