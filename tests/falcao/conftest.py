"""Fixtures comuns aos contratos do Falcao."""
import tempfile

import pytest

import juscraper as jus


@pytest.fixture
def falcao():
    """Raspador do Falcao sem log e sem espera entre requisições."""
    return jus.scraper("falcao", verbose=0, sleep_time=0)


@pytest.fixture
def temporarios(tmp_path, monkeypatch):
    """Aponta o diretório temporário do sistema para uma pasta do teste.

    ``listar_decisoes`` preserva ali as páginas de uma coleta que falhou; com
    a pasta isolada, o teste enxerga o que sobrou e o que foi limpo.
    """
    pasta = tmp_path / "temporarios"
    pasta.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(pasta))
    return pasta
