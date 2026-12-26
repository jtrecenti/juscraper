"""Testes ao vivo do cjsg do STM (precisam de rede).

O WAF do portal recusa pedidos conforme o IP de origem; com o marker
``anti_bot``, esse bloqueio vira ``xfail`` e qualquer outra falha continua
reprovando.
"""
import datetime

import pytest

import juscraper as jus
from juscraper.courts.stm.download import RESULTS_PER_PAGE
from tests.stm._total import total_da_pagina

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]


@pytest.fixture(scope="module")
def stm():
    return jus.scraper("stm")


@pytest.fixture(scope="module")
def desercao(stm):
    """Páginas 1 e 2 de "deserção", cruas: o teste das duas páginas e o total sem filtro dos testes de pessoa."""
    return stm.cjsg_download("deserção", paginas=2)


def test_cjsg_duas_paginas_ao_vivo(stm, desercao):
    df = stm.cjsg_parse(desercao)

    assert len(df) == 2 * RESULTS_PER_PAGE
    assert df["id_documento"].is_unique
    assert df[["processo", "classe", "relator", "data_julgamento"]].notna().all().all()
    # O portal ordena do julgamento mais recente para o mais antigo.
    assert df["data_julgamento"].is_monotonic_decreasing


def test_cjsg_filtros_ao_vivo(stm):
    df = stm.cjsg("deserção", paginas=1, classe="apelacao", buscar_em="inteiro_teor")

    assert len(df) > 0
    assert set(df["classe"]) == {"APELAÇÃO"}


MINISTRO = "ARTUR VIDIGAL DE OLIVEIRA"
"""Ministro dos testes de ``relator``, ``relator_acordao`` e ``revisor`` (auditoria de 17/12/2026, #1127)."""


@pytest.fixture(scope="module")
def total_desercao(desercao) -> int:
    """Total da busca por "deserção" sem filtro, que os testes de filtro cortam."""
    return total_da_pagina(desercao[0])


# Cada filtro de pessoa: o total cai e a página 1 só traz o ministro na coluna do filtro. O ``cjsg_download``
# dá o total (o contador da página) e a página 1 no mesmo pedido.


def test_cjsg_filtro_relator_ao_vivo(stm, total_desercao):
    brutos = stm.cjsg_download("deserção", paginas=1, relator=MINISTRO.lower())

    assert 0 < total_da_pagina(brutos[0]) < total_desercao
    assert set(stm.cjsg_parse(brutos)["relator"]) == {MINISTRO}


def test_cjsg_filtro_relator_acordao_ao_vivo(stm, total_desercao):
    # O menu guarda este nome também com espaço no fim, e o portal aceita um por busca.
    with pytest.warns(UserWarning, match="o portal guarda relator_acordao"):
        brutos = stm.cjsg_download("deserção", paginas=1, relator_acordao=MINISTRO)

    assert 0 < total_da_pagina(brutos[0]) < total_desercao
    assert set(stm.cjsg_parse(brutos)["relator_acordao"]) == {MINISTRO}


def test_cjsg_filtro_revisor_ao_vivo(stm, total_desercao):
    brutos = stm.cjsg_download("deserção", paginas=1, revisor=MINISTRO.title())

    assert 0 < total_da_pagina(brutos[0]) < total_desercao
    assert set(stm.cjsg_parse(brutos)["revisor"]) == {MINISTRO}


def test_cjsg_assunto_com_aspas_ao_vivo(stm):
    """O assunto com aspas, como a faceta o mostra, filtra (cru, a busca voltava vazia)."""
    df = stm.cjsg("lavagem", paginas=1, assunto='"lavagem" ou ocultacao de bens')

    assert len(df) > 0
    assert df["assunto"].str.contains("LAVAGEM", case=False).all()


def test_cjsg_por_numero_ao_vivo(stm):
    df = stm.cjsg("7000612-54.2022.7.00.0000", buscar_em="numero")

    assert "7000612-54.2022.7.00.0000" in set(df["processo"])


def test_cjsg_sem_resultados_ao_vivo(stm):
    df = stm.cjsg("juscraper_probe_zero_hits_xyzqwe")

    assert df.empty


def test_cjsg_intervalo_de_julgamento_ao_vivo(stm):
    """Termo e intervalo juntos: a combinação que só a pesquisa avançada faz."""
    inicio, fim = datetime.date(2024, 1, 1), datetime.date(2024, 12, 31)

    com_data = stm.cjsg("deserção", paginas=range(1, 3), data_julgamento_inicio=inicio, data_julgamento_fim=fim)

    assert len(com_data) > 0
    assert com_data["id_documento"].is_unique
    assert com_data["data_julgamento"].between(inicio, fim).all()
    assert com_data["ementa"].str.contains("deser", case=False).all()


def test_cjsg_intervalo_de_publicacao_ao_vivo(stm):
    inicio, fim = datetime.date(2024, 3, 1), datetime.date(2024, 3, 31)

    df = stm.cjsg("", paginas=1, data_publicacao_inicio=inicio, data_publicacao_fim=fim)

    assert len(df) > 0
    assert df["data_publicacao"].between(inicio, fim).all()


def test_cjsg_intervalo_sem_resultados_ao_vivo(stm):
    df = stm.cjsg("", data_julgamento_inicio="01/01/1800", data_julgamento_fim="31/12/1800")

    assert df.empty
