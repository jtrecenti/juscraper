"""Testa o TMP da suíte e a guarda de ``tests/conftest.py``.

Como em ``tests/test_sem_rede_externa.py``, a sessão ``pytester`` reusa os
hooks e os fixtures reais, re-exportados no conftest gerado.
"""
from __future__ import annotations

import os
import tempfile

import pytest

_CONFTEST = """
from tests.conftest import (  # noqa: F401
    _tmp_da_sessao,
    pytest_configure,
    pytest_sessionfinish,
    pytest_terminal_summary,
    pytest_unconfigure,
    raiz_temporaria,
)
"""

# O que grava no TMP de dentro de um teste ou de um fixture de escopo maior.
_DENTRO_DA_SESSAO = """
import subprocess
import sys
import tempfile

import pytest


@pytest.fixture(scope="module")
def brutos():
    return tempfile.mkdtemp()  # como o ``brutos`` de classe da integração


def test_raspador_sem_download_path(brutos):
    tempfile.mkdtemp()  # como o eSAJ sem ``download_path``


def test_subprocesso():
    subprocess.run([sys.executable, "-c", "import tempfile; tempfile.mkdtemp()"], check=True)
"""

# Código no nível do módulo de teste, que roda na coleta.
_NA_COLETA = """
import tempfile

PASTA = tempfile.mkdtemp(prefix="sobra_")


def test_qualquer():
    pass
"""


def test_teste_fixture_e_subprocesso_gravam_fora_do_tmp_do_sistema(pytester):
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(_DENTRO_DA_SESSAO)
    antes = os.environ["TMPDIR"], tempfile.tempdir

    # ``-p no:asyncio``: ver ``tests/test_anti_bot_marker.py``.
    resultado = pytester.runpytest_inprocess("-p", "no:asyncio")

    resultado.assert_outcomes(passed=2)
    assert resultado.ret == pytest.ExitCode.OK
    assert (os.environ["TMPDIR"], tempfile.tempdir) == antes


def test_pasta_deixada_no_tmp_do_sistema_reprova_a_suite(pytester):
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(_NA_COLETA)

    resultado = pytester.runpytest_inprocess("-p", "no:asyncio")

    # O teste passa; quem reprova é a sessão, pelo que sobrou no TMP.
    resultado.assert_outcomes(passed=1)
    assert resultado.ret == pytest.ExitCode.TESTS_FAILED
    resultado.stdout.fnmatch_lines(["*sobras no TMP do sistema*", "Sobrou em *tmp_do_sistema*", "  sobra_*"])
