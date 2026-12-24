"""``-k <tribunal>`` em ``tests/test_release_date_filter.py`` seleciona só os casos do tribunal.

Coleta offline (``--collect-only``): nenhum teste de release roda aqui. Antes,
``-k stm`` selecionava a matriz inteira, porque "stm" casa com o atributo
``pytestmark`` que ``@pytest.mark.parametrize`` grava na função de teste.
"""
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
ARQUIVO = "tests/test_release_date_filter.py"
TESTES = ("test_filtro_data_unica", "test_paginacao_com_data_unica", "test_fim_da_janela_sem_dia_seguinte")


def _coletados(pytester, monkeypatch, *selecao: str) -> list[str]:
    """Coleta a matriz com o filtro real do pytest, sem iniciar outro interpretador."""
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    resultado = pytester.runpytest_inprocess(
        str(RAIZ / ARQUIVO), "-o", "addopts=", "-m", "release", *selecao,
        "--collect-only", "-q", "-p", "no:asyncio", "-p", "no:cacheprovider",
    )
    assert resultado.ret == 0
    return [linha.split("::")[-1] for linha in resultado.outlines if "::" in linha]


@pytest.mark.parametrize("tribunal", ["stm", "tjsp", "tjrs"])
def test_k_seleciona_so_os_casos_do_tribunal(pytester, monkeypatch, tribunal):
    casos = _coletados(pytester, monkeypatch, "-k", tribunal)
    assert sorted(casos) == sorted(f"{teste}[{tribunal}]" for teste in TESTES)


def test_sem_k_a_matriz_inteira_continua_coletada(pytester, monkeypatch):
    casos = _coletados(pytester, monkeypatch)
    tribunais = {caso.split("[")[1].rstrip("]") for caso in casos}

    assert {"stm", "tjsp", "tjrs"} < tribunais
    assert len(casos) == len(TESTES) * len(tribunais)
