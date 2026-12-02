"""Integração do ``listar_processos`` e do ``contar_processos`` contra a API pública do DataJud.

Três requisições, no índice pequeno do TJRR: a primeira página (10 processos)
dos ajuizados em 2020, a contagem do mesmo filtro e a busca pelo número do
primeiro processo, com o índice inferido do CNJ. Rodar com
``uv run pytest tests/datajud -m integration``.

O cluster do DataJud recusa buscas quando a fila enche (HTTP 429 com
``es_rejected_execution_exception``, timeout ou shards rejeitados), às vezes por
mais de 40 minutos. O teste falha nesse caso, sem ``xfail``: falha externa
aparece como falha, e a execução completa do workflow ``Integração`` a registra
na issue ``tribunal-quebrado`` (ver ``CONTRIBUTING.md`` > **Estado-alvo da integração e
definição de pronto**).
"""
import pandas as pd
import pytest

import juscraper as jus
from juscraper.aggregators.datajud.client import DatajudScraper

pytestmark = pytest.mark.integration

FILTRO = {"tribunal": "TJRR", "ano_ajuizamento": 2020}


@pytest.fixture(scope="module")
def scraper() -> DatajudScraper:
    return jus.scraper("datajud")


@pytest.fixture(scope="module")
def processos(scraper: DatajudScraper) -> pd.DataFrame:
    """Primeira página, de 10 processos, dos ajuizados em 2020 no TJRR."""
    return scraper.listar_processos(paginas=1, tamanho_pagina=10, **FILTRO)


def test_primeira_pagina_com_as_colunas_esperadas(processos: pd.DataFrame):
    assert {"numeroProcesso", "classe", "tribunal"} <= set(processos.columns)
    assert len(processos) == 10
    assert (processos["tribunal"] == "TJRR").all()
    # O ajuizamento vem em ISO (``2020-...``) ou compacto (``2020...``).
    assert processos["dataAjuizamento"].astype(str).str.startswith("2020").all()


def test_contagem_do_mesmo_filtro(scraper: DatajudScraper):
    contagem = scraper.contar_processos(**FILTRO)

    assert contagem["tribunal"].tolist() == ["TJRR"]
    assert contagem["error"].isna().all()
    assert contagem["relation"].iloc[0] == "eq"
    assert contagem["count"].iloc[0] >= 10


def test_busca_pelo_numero_infere_o_indice(scraper: DatajudScraper, processos: pd.DataFrame):
    numero = processos["numeroProcesso"].iloc[0]

    df = scraper.listar_processos(numero_processo=numero, paginas=1)

    assert numero in df["numeroProcesso"].tolist()
    assert (df["tribunal"] == "TJRR").all()
