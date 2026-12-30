"""Integração de ``baixar_acordaos_por_processo`` do TJAC.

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
from tests._baixar_um import baixar_um

pytestmark = pytest.mark.integration

CNJ = "0700021-98.2018.8.01.0001"


@pytest.fixture(scope="module")
def tjac() -> TJACScraper:
    return jus.scraper("tjac")


def test_baixar_acordao_por_processo(tjac: TJACScraper, tmp_path):
    caminho = baixar_um(tjac.baixar_acordaos_por_processo, str(tmp_path), processo=CNJ, data_julgamento="13/04/2026")

    assert Path(caminho).read_bytes().startswith(b"%PDF")


def test_baixar_acordaos_por_processo(tjac: TJACScraper, tmp_path):
    cjsg = pd.DataFrame({"processo": [CNJ], "data_julgamento": ["27/10/2026"]})

    resultado = tjac.baixar_acordaos_por_processo(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")


def test_linha_de_monocratica_nao_recebe_o_acordao_posterior(tjac: TJACScraper, tmp_path):
    """Processo com monocrática e acórdão posterior (#1341), o do sample ``monocratica_e_acordao``."""
    cjsg = pd.DataFrame(
        {
            "processo": ["1000687-53.2023.8.01.0000"],
            "data_julgamento": ["30/06/2023"],
            "data_publicacao": ["30/06/2023"],
            "tipo_decisao": ["monocratica"],
        }
    )

    resultado = tjac.baixar_acordaos_por_processo(cjsg, diretorio=str(tmp_path))
    with pytest.warns(UserWarning, match="sem_acordao"):
        sem_o_tipo = tjac.baixar_acordaos_por_processo(cjsg[["processo", "data_julgamento"]], diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).parent.name == "monocraticas"
    assert sem_o_tipo["caminho_acordao"].tolist() == [None]
