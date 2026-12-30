"""Integração de ``baixar_acordaos_por_processo`` do TJAM.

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
from tests._baixar_um import baixar_um

pytestmark = pytest.mark.integration

APELACAO = "0696361-10.2021.8.04.0001"
JULGAMENTO = "26/05/2025"


@pytest.fixture(scope="module")
def tjam() -> TJAMScraper:
    return jus.scraper("tjam")


def test_baixar_acordao_por_processo(tjam: TJAMScraper, tmp_path):
    caminho = baixar_um(tjam.baixar_acordaos_por_processo, str(tmp_path), processo=APELACAO, data_julgamento=JULGAMENTO)

    assert Path(caminho).read_bytes().startswith(b"%PDF")


def test_baixar_acordaos_por_processo(tjam: TJAMScraper, tmp_path):
    cjsg = pd.DataFrame({"processo": [APELACAO], "data_julgamento": [JULGAMENTO]})

    resultado = tjam.baixar_acordaos_por_processo(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")


def test_linha_de_monocratica_nao_recebe_o_acordao_posterior(tjam: TJAMScraper, tmp_path):
    """Processo com monocrática e acórdão posterior (#1341), o do sample ``monocratica_e_acordao``."""
    cjsg = pd.DataFrame(
        {
            "processo": ["4002717-65.2019.8.04.0000"],
            "data_julgamento": ["17/03/2020"],
            "data_publicacao": ["29/03/2022"],
            "tipo_decisao": ["monocratica"],
        }
    )

    resultado = tjam.baixar_acordaos_por_processo(cjsg, diretorio=str(tmp_path))
    with pytest.warns(UserWarning, match="sem_acordao"):
        sem_o_tipo = tjam.baixar_acordaos_por_processo(cjsg[["processo", "data_julgamento"]], diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).parent.name == "monocraticas"
    assert sem_o_tipo["caminho_acordao"].tolist() == [None]
