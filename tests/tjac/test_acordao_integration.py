"""Integração de ``baixar_acordao_por_processo`` e ``baixar_acordaos_por_processo`` do TJAC.

O processo é o dos samples de ``test_acordao_contract.py``: 0700021-98.2018.8.01.0001,
com o acórdão da apelação (julgada em 13/04/2026) e o dos embargos (27/10/2026),
que a pasta tipa como "Embargos de Declaração". O ``esaj.tjac.jus.br`` não
responde a IP de datacenter: rodar de IP residencial, com
``uv run pytest tests/tjac/test_acordao_integration.py -m integration``.
"""
from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjac.client import TJACScraper

pytestmark = pytest.mark.integration

CNJ = "0700021-98.2018.8.01.0001"


@pytest.fixture(scope="module")
def tjac() -> TJACScraper:
    return jus.scraper("tjac")


def test_baixar_acordao_por_processo(tjac: TJACScraper, tmp_path):
    caminho = tjac.baixar_acordao_por_processo(CNJ, "13/04/2026", diretorio=str(tmp_path))

    assert Path(caminho).read_bytes().startswith(b"%PDF")


def test_baixar_acordaos_por_processo(tjac: TJACScraper, tmp_path):
    cjsg = pd.DataFrame({"processo": [CNJ], "data_julgamento": ["27/10/2026"]})

    resultado = tjac.baixar_acordaos_por_processo(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")
