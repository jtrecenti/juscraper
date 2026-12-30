"""Integração de ``baixar_acordaos_por_processo`` do TJAL.

Os processos são os dos samples de ``test_acordao_contract.py``: a apelação
0724125-83.2025.8.02.0001 e os embargos de declaração 0741201-23.2025.8.02.0001,
julgados em 23/09/2026, pela consulta de 2º grau em ``cposg5/``. Rodar com
``uv run pytest tests/tjal/test_acordao_integration.py -m integration``.
"""
from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjal.client import TJALScraper
from tests._baixar_um import baixar_um

pytestmark = pytest.mark.integration

APELACAO = "0724125-83.2025.8.02.0001"
EMBARGOS = "0741201-23.2025.8.02.0001"
JULGAMENTO = "23/09/2026"


@pytest.fixture(scope="module")
def tjal() -> TJALScraper:
    return jus.scraper("tjal")


def test_baixar_acordao_por_processo(tjal: TJALScraper, tmp_path):
    caminho = baixar_um(tjal.baixar_acordaos_por_processo, str(tmp_path), processo=APELACAO, data_julgamento=JULGAMENTO)

    assert Path(caminho).read_bytes().startswith(b"%PDF")


def test_baixar_acordaos_por_processo(tjal: TJALScraper, tmp_path):
    cjsg = pd.DataFrame({"processo": [EMBARGOS], "data_julgamento": [JULGAMENTO]})

    resultado = tjal.baixar_acordaos_por_processo(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")


def test_linha_de_monocratica_nao_recebe_o_acordao_posterior(tjal: TJALScraper, tmp_path):
    """Processo com monocrática e acórdão posterior (#1341), o do sample ``monocratica_e_acordao``."""
    cjsg = pd.DataFrame(
        {
            "processo": ["0812322-80.2026.8.02.0000"],
            "data_julgamento": ["29/09/2026"],
            "data_publicacao": ["29/09/2026"],
            "tipo_decisao": ["monocratica"],
        }
    )

    resultado = tjal.baixar_acordaos_por_processo(cjsg, diretorio=str(tmp_path))
    with pytest.warns(UserWarning, match="sem_acordao"):
        sem_o_tipo = tjal.baixar_acordaos_por_processo(cjsg[["processo", "data_julgamento"]], diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).parent.name == "monocraticas"
    assert sem_o_tipo["caminho_acordao"].tolist() == [None]
