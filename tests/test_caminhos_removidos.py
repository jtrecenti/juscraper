"""O que saiu depois da 0.7.0 falha ao importar (Política de deprecação, passo 4).

Os módulos de reexportação e a divisão antiga de ``params`` saíram sem
deprecação; ``DesafioF5Error`` no TRF6, depois da deprecação da 0.7.0.
"""
import importlib
import inspect

import pytest

from juscraper.utils.params import iter_date_windows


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
        ("juscraper.courts._esaj.parse", "cjsg_n_pags"),
        ("juscraper.utils.params", "OPEN_ENDED_DATE_FLOOR"),
        ("juscraper.courts.tjrj.client", "CompetenciaAceita"),
        ("juscraper.courts.tjrj.client", "OrigemAceita"),
        ("juscraper.courts.tse.download", "PESQUISA_URL"),
    ],
)
def test_nome_removido(modulo, nome):
    assert not hasattr(importlib.import_module(modulo), nome)


def test_parametro_removido():
    """``iter_date_windows`` sem o modo de janelas de N dias: ``max_dias=`` levanta ``TypeError``."""
    assert "max_dias" not in inspect.signature(iter_date_windows).parameters
