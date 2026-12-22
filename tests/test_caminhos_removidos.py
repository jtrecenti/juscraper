"""O que saiu depois da 0.7.0 falha ao importar (Política de deprecação, passo 4).

Os módulos de reexportação e a divisão antiga de ``params`` saíram sem
deprecação; ``DesafioF5Error`` no TRF6, depois da deprecação da 0.7.0.
"""
import importlib

import pytest


@pytest.mark.parametrize(
    "modulo",
    [
        "juscraper.courts.tjsp.cjsg_parse",
        "juscraper.courts.tjsp.cjpg_download",
        "juscraper.courts.tjsp.cjpg_parse",
        "juscraper.courts.tjsp.cpopg_download",
        "juscraper.courts.tjsp.cpopg_parse",
        "juscraper.courts.tjce.cjsg_download",
    ],
)
def test_modulo_removido(modulo):
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(modulo)


@pytest.mark.parametrize(
    ("modulo", "nome"),
    [
        ("juscraper.utils.params", "run_chunked_search"),
        ("juscraper.utils.params", "OpcoesDaDivisao"),
        ("juscraper.courts.trf6.download", "DesafioF5Error"),
        ("juscraper.courts.tjsp.schemas", "OutputCPOPGTJSP"),
        ("juscraper.courts.tjsp.cposg_download", "cposg_download_html"),
    ],
)
def test_nome_removido(modulo, nome):
    assert not hasattr(importlib.import_module(modulo), nome)
