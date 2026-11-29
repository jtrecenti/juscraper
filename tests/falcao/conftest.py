"""Fixtures comuns aos contratos do Falcao."""
import tempfile

import pytest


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
