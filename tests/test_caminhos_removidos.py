"""O que saiu depois da 0.7.0 falha ao importar (Política de deprecação, passo 4).

Os módulos de reexportação e a divisão antiga de ``params`` saíram sem
deprecação; ``DesafioF5Error`` no TRF6, depois da deprecação da 0.7.0.
"""
import importlib

import pytest

from juscraper.common.datas import OpcoesDoIntervalo, iter_date_windows
from juscraper.schemas import SearchBase
from juscraper.utils.params import apply_input_pipeline_search


@pytest.mark.parametrize(
    "modulo",
    [
        "juscraper.courts.tjsp.cjsg_parse",
        "juscraper.courts.tjsp.cjpg_download",
        "juscraper.courts.tjsp.cjpg_parse",
        "juscraper.courts.tjsp.cpopg_download",
        "juscraper.courts.tjsp.cpopg_parse",
        "juscraper.courts.tjsp.cposg_download",
        "juscraper.courts.tjsp.cposg_parse",
        "juscraper.courts.tjsp.vinculos_cposg",
        "juscraper.courts.tjsp.padrao",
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
        ("juscraper.courts.tjsp.schemas", "InputCPOSGTJSP"),
        ("juscraper.courts.tjsp.schemas", "OutputCPOSGTJSP"),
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
    with pytest.raises(TypeError, match="max_dias"):
        next(iter_date_windows("01/01/2024", "31/12/2026", max_anos=1, max_dias=366))  # type: ignore[call-arg]  # o parâmetro removido


def test_teto_em_dias_removido_do_pipeline():
    """O teto em dias saiu também do pipeline e da conferência do intervalo: ``max_dias=`` levanta ``TypeError``.

    No pipeline, o nome desconhecido segue para o schema como filtro, que o recusa pelo ``extra="forbid"``.
    """
    with pytest.raises(TypeError, match="max_dias"):
        apply_input_pipeline_search(SearchBase, "X.cjsg()", pesquisa="x", paginas=None, kwargs={}, max_dias=366)
    with pytest.raises(TypeError, match="max_dias"):
        OpcoesDoIntervalo(max_dias=366)  # type: ignore[call-arg]  # o parâmetro removido
