"""Live integration tests for STF (need network; Playwright only if the WAF challenges)."""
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


def _total(contagem) -> int:
    """O ``n`` da linha ``faceta="total"`` do ``contar_decisoes``."""
    return int(contagem.loc[contagem["faceta"] == "total", "n"].iloc[0])


@pytest.fixture(scope="module")
def acordaos_pejotizacao(stf) -> int:
    """Acórdãos de "pejotização": 18 na auditoria de 17/12/2026 (#1127), contra 625 decisões."""
    return _total(stf.contar_decisoes("pejotização", base="acordaos"))


def test_filtro_base_ao_vivo(stf, acordaos_pejotizacao):
    """A ``base`` escolhe o índice: o total muda e a página 1 só traz acórdãos (coluna ``base``)."""
    decisoes = _total(stf.contar_decisoes("pejotização", base="decisoes"))
    df = stf.listar_decisoes("pejotização", base="acordaos", paginas=1, tamanho_pagina=5)

    assert 0 < acordaos_pejotizacao < decisoes
    assert len(df) == 5
    assert set(df["base"]) == {"acordaos"}


def test_filtro_buscar_em_ao_vivo(stf, acordaos_pejotizacao):
    """O inteiro teor soma o campo à busca: o total sobe (18 para 107 em 17/12/2026).

    A tabela não traz o inteiro teor, e a conferência é só pelo total; a página 1 confere a base.
    """
    n = _total(stf.contar_decisoes("pejotização", base="acordaos", buscar_em="inteiro_teor"))
    df = stf.listar_decisoes("pejotização", base="acordaos", buscar_em="inteiro_teor", paginas=1, tamanho_pagina=5)

    assert n > acordaos_pejotizacao
    assert len(df) == 5
    assert set(df["base"]) == {"acordaos"}
