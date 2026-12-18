"""Live integration tests for STF (need network; Playwright only if the WAF challenges)."""
import pandas as pd
import pytest

import juscraper as jus

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def stf():
    return jus.scraper("stf")


def test_contar_decisoes_ao_vivo(stf):
    df = stf.contar_decisoes("pejotização", classe="Rcl")
    assert df.iloc[0]["faceta"] == "total"
    assert df.iloc[0]["n"] > 0


def test_listar_decisoes_ao_vivo(stf):
    df = stf.listar_decisoes("pejotização", classe="Rcl", paginas=1, tamanho_pagina=5)
    assert len(df) == 5
    assert set(df["classe"]) == {"Rcl"}
    assert df["decisao_texto"].notna().all()


def _total(contagem: pd.DataFrame) -> int:
    """O ``n`` da linha ``faceta="total"`` do ``contar_decisoes``."""
    return int(contagem.loc[contagem["faceta"] == "total", "n"].iloc[0])


@pytest.fixture(scope="module")
def contagem_acordaos(stf):
    """Contagem dos acórdãos de "pejotização": 18 na auditoria de 17/12/2026 (#1127), contra 625 decisões."""
    return stf.contar_decisoes("pejotização", base="acordaos")


def test_filtro_base_ao_vivo(contagem_acordaos):
    """A faceta ``base`` conta as duas bases sem o filtro; o total é o dos acórdãos, menor que o das decisões.

    A página 1 da base é conferida em :func:`test_filtro_buscar_em_ao_vivo`.
    """
    base = contagem_acordaos[contagem_acordaos["faceta"] == "base"].set_index("valor")["n"]

    assert 0 < _total(contagem_acordaos) == base["acordaos"] < base["decisoes"]


def test_filtro_buscar_em_ao_vivo(stf, contagem_acordaos):
    """O inteiro teor soma o campo à busca: o total sobe (18 para 107 em 17/12/2026).

    A tabela não traz o inteiro teor, e a conferência é só pelo total; a página 1 confere a ``base``.
    """
    n = _total(stf.contar_decisoes("pejotização", base="acordaos", buscar_em="inteiro_teor"))
    df = stf.listar_decisoes("pejotização", base="acordaos", buscar_em="inteiro_teor", paginas=1, tamanho_pagina=5)

    assert n > _total(contagem_acordaos)
    assert len(df) == 5
    assert set(df["base"]) == {"acordaos"}
