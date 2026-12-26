"""Testa as saídas guardadas entre testes (``tests/_saidas_guardadas.py``) e a pasta que o ``conftest`` cria."""

from pathlib import Path

import pandas as pd
import pytest

from tests._saidas_guardadas import VARIAVEL_DAS_SAIDAS, VARIAVEL_DO_MUTMUT, saida_guardada
from tests.schemas._output_columns import resultados_lidos

_CONFTEST = "from tests.conftest import pytest_configure, pytest_unconfigure  # noqa: F401"
_LE_DUAS_VEZES = """
from tests._saidas_guardadas import saida_guardada


def test_le():
    chamadas = []
    for _ in range(2):
        saida_guardada("a", lambda: chamadas.append(1))
    assert len(chamadas) == {calculos}
"""


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setenv(VARIAVEL_DAS_SAIDAS, str(tmp_path))
    return tmp_path


@pytest.mark.usefixtures("pasta")
def test_calcula_uma_vez_e_cada_chamada_recebe_a_propria_copia():
    chamadas = []

    def calcular():
        chamadas.append(1)
        return {"a.json": pd.DataFrame({"processo": ["1", None]}, dtype=object)}

    primeira = saida_guardada("tjxx.cjsg", calcular)
    primeira["a.json"].loc[0, "processo"] = "alterado"
    segunda = saida_guardada("tjxx.cjsg", calcular)

    assert len(chamadas) == 1
    assert segunda["a.json"]["processo"].tolist() == ["1", None]


@pytest.mark.usefixtures("pasta")
def test_cada_nome_tem_a_sua_saida():
    assert [saida_guardada(nome, nome.upper) for nome in ("a", "b", "a")] == ["A", "B", "A"]


def test_o_erro_sobe_em_toda_chamada_e_nao_fica_guardado(pasta):
    def quebrado():
        raise ValueError("parser quebrado")

    for _ in range(2):
        with pytest.raises(ValueError, match="parser quebrado"):
            saida_guardada("tjxx.cjsg", quebrado)

    assert list(pasta.iterdir()) == []


@pytest.mark.usefixtures("pasta")
@pytest.mark.parametrize("operacao", ["read_bytes", "replace"])
def test_o_arquivo_em_uso_por_outro_worker_no_windows_nao_reprova(monkeypatch, operacao):
    def em_uso(*_args):
        raise PermissionError(13, "em uso")

    monkeypatch.setattr(Path, operacao, em_uso)

    assert [saida_guardada("tjxx.cjsg", lambda: "saída") for _ in range(2)] == ["saída", "saída"]


@pytest.mark.usefixtures("pasta")
def test_a_entrada_trocada_nao_vem_da_saida_guardada():
    """A saída guardada é a do sample como está: com ela, o teste que troca a entrada passaria sem conferir nada."""
    trocadas = []

    def trocar(entrada):
        trocadas.append(entrada)
        return entrada

    lidos = resultados_lidos("tjdft", "cjsg")
    resultados_lidos("tjdft", "cjsg", trocar=trocar)

    assert len(trocadas) == len(lidos) > 0


@pytest.mark.parametrize(("mutacao", "calculos"), [(None, 1), ("", 2), ("stats", 2)])
def test_a_sessao_guarda_as_saidas_menos_na_mutacao(pytester, monkeypatch, mutacao, calculos):
    monkeypatch.delenv(VARIAVEL_DAS_SAIDAS, raising=False)
    monkeypatch.delenv(VARIAVEL_DO_MUTMUT, raising=False)
    if mutacao is not None:
        monkeypatch.setenv(VARIAVEL_DO_MUTMUT, mutacao)
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(_LE_DUAS_VEZES.format(calculos=calculos))

    # ``-p no:asyncio``: ver ``tests/test_anti_bot_marker.py``.
    pytester.runpytest_inprocess("-p", "no:asyncio").assert_outcomes(passed=1)
