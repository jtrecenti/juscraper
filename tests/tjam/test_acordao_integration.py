"""Integração de ``baixar_acordao_por_processo`` e ``baixar_acordaos_por_processo`` do TJAM.

O processo é o do sample ``apelacao`` de ``test_acordao_contract.py``:
0696361-10.2021.8.04.0001, julgado em 26/05/2025, pela consulta de 2º grau em
``cposgcr/``. Rodar com
``uv run pytest tests/tjam/test_acordao_integration.py -m integration``.
"""
from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjam.client import TJAMScraper

pytestmark = pytest.mark.integration

APELACAO = "0696361-10.2021.8.04.0001"
JULGAMENTO = "26/05/2025"


@pytest.fixture(scope="module")
def tjam() -> TJAMScraper:
    return jus.scraper("tjam")


def test_baixar_acordao_por_processo(tjam: TJAMScraper, tmp_path):
    caminho = tjam.baixar_acordao_por_processo(APELACAO, JULGAMENTO, diretorio=str(tmp_path))

    assert Path(caminho).read_bytes().startswith(b"%PDF")


def test_baixar_acordaos_por_processo(tjam: TJAMScraper, tmp_path):
    cjsg = pd.DataFrame({"processo": [APELACAO], "data_julgamento": [JULGAMENTO]})

    resultado = tjam.baixar_acordaos_por_processo(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")
