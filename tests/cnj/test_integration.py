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


def test_atos_ao_vivo():
    """A Resolução 213/2015, das audiências de custódia, pelos filtros e pelo texto."""
    cnj = jus.scraper("cnj")
    atos = cnj.listar_atos("audiência de custódia", tipo="resolução", numero=213, ano=2015)
    assert atos["numero"].tolist() == ["213"]

    ato = cnj.detalhar_atos(atos["id_ato"]).iloc[0]
    assert ato["identificacao"].startswith("Resolução Nº 213")
    assert len(ato["texto_com_riscado"]) > len(ato["texto"]) > 1000


def test_situacao_origem_e_tema_ao_vivo():
    """Os três filtros por código: a lista só traz os atos da opção pedida, e o tema aparece na ficha do ato."""
    cnj = jus.scraper("cnj")
    atos = cnj.listar_atos(
        tipo="Resolução", situacao="revogado", origem="presidência", tema="execução penal e sistema carcerário",
        paginas=1,
    )
    assert len(atos) > 0
    assert set(atos["situacao"]) == {"Revogado"}
    assert set(atos["origem"]) == {"Presidência"}
    assert "Execução Penal" in cnj.detalhar_atos(atos["id_ato"][:1])["temas"].item()
