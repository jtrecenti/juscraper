"""Integração de ``baixar_acordao`` e ``baixar_acordaos`` do TJCE, a partir da primeira página do cjsg."""
from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def cjsg_dano_moral() -> pd.DataFrame:
    return jus.scraper("tjce").cjsg("dano moral", paginas=1)


def test_baixar_acordao(tmp_path, cjsg_dano_moral):
    tjce = jus.scraper("tjce", download_path=str(tmp_path))
    linha = cjsg_dano_moral.iloc[0]

    caminho = tjce.baixar_acordao(linha.cd_acordao, linha.cd_foro)

    assert Path(caminho).read_bytes().startswith(b"%PDF")


def test_baixar_acordaos(tmp_path, cjsg_dano_moral):
    resultado = jus.scraper("tjce").baixar_acordaos(cjsg_dano_moral.head(1), diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")
