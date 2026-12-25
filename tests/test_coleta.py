"""Testa a coleta sem o coletor de lixo (``pytest_collection``, em ``tests/conftest.py``)."""

import pytest

_VAZA_NA_COLETA = """
class Ciclo:
    pass


ciclo = Ciclo()
ciclo.eu, ciclo.arquivo = ciclo, open(__file__)
del ciclo


def test_qualquer():
    pass
"""


def test_o_arquivo_largado_aberto_na_coleta_ainda_reprova(pytester):
    """O que a coleta larga num ciclo só o coletor de lixo acha: congelado sem uma passada, não avisaria nunca."""
    pytester.makeconftest("from tests.conftest import pytest_collection  # noqa: F401")
    pytester.makepyfile(_VAZA_NA_COLETA)

    # ``-p no:asyncio``: ver ``tests/test_anti_bot_marker.py``.
    resultado = pytester.runpytest_inprocess("-p", "no:asyncio", "-W", "error")

    assert resultado.ret != pytest.ExitCode.OK
    assert "ResourceWarning: unclosed file" in resultado.stdout.str() + resultado.stderr.str()
