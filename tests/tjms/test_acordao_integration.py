"""Integração de ``baixar_acordaos`` do TJMS com linhas de monocrática (#1342).

Rodar com ``uv run pytest tests/tjms/test_acordao_integration.py -m integration``.
"""
from pathlib import Path

import pytest

import juscraper as jus

pytestmark = pytest.mark.integration


def test_baixar_acordaos_de_monocraticas(tmp_path):
    tjms = jus.scraper("tjms")
    cjsg = tjms.cjsg(
        "recurso", paginas=1, tipo_decisao="monocratica",
        data_julgamento_inicio="01/05/2021", data_julgamento_fim="30/06/2021",
    ).head(2)

    resultado = tjms.baixar_acordaos(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None, None]
    assert all(Path(caminho).read_bytes().startswith(b"%PDF") for caminho in resultado["caminho_acordao"])
