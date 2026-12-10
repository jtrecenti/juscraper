"""Fixtures comuns aos contratos do Falcao."""
import tempfile

import pytest

import juscraper as jus
from juscraper.aggregators.falcao import _checkpoint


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


@pytest.fixture
def pasta_antiga(monkeypatch):
    """Leva toda pasta de ``retomada`` ao código da pasta antiga, também a vazia.

    A coleta nova grava no formato comum, e só a pasta gravada até a 0.6.0
    segue pelo código antigo (``_checkpoint.py``), até a 0.8.0. Os contratos
    da pasta antiga a começam vazia, como a 0.6.0 fazia.
    """
    monkeypatch.setattr(_checkpoint, "pasta_antiga", lambda _pasta: True)
