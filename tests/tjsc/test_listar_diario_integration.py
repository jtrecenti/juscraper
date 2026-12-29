"""Integração do ``listar_diario`` do TJSC, em edições antigas, que não mudam mais."""
from datetime import date

import pytest

import juscraper as jus


@pytest.fixture(scope="module")
def tjsc():
    return jus.scraper("tjsc")


@pytest.mark.integration
def test_edicao_e_caderno_vem_inteiros(tjsc):
    """As 30 páginas do caderno das turmas da edição 3074 (04/06/2019), em dois pedidos."""
    caderno = "Caderno Jurisdicional das Turmas de Recursos e de Uniformização"
    df = tjsc.listar_diario(edicao=3074, caderno=caderno)

    assert df["pagina"].tolist() == list(range(1, 31))
    assert set(df["caderno"]) == {caderno}
    assert set(df["data_disponibilizacao"]) == {date(2019, 6, 4)}


@pytest.mark.integration
def test_termo_e_periodo_filtram(tjsc):
    df = tjsc.listar_diario(
        '"voo cancelado"', paginas=1, data_disponibilizacao_inicio="01/01/2015",
        data_disponibilizacao_fim="31/12/2016",
    )

    assert len(df) > 0
    assert df["data_disponibilizacao"].between(date(2015, 1, 1), date(2016, 12, 31)).all()
    # A busca não vê acento: as páginas antigas trazem "vôo".
    assert df["texto"].str.contains(r"v[oô]o\s+cancelado", case=False).all()
