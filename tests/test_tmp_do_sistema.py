"""Testa a guarda do TMP do sistema de ``tests/conftest.py``.

Como em ``tests/test_sem_rede_externa.py``, a sessão ``pytester`` reusa os
hooks e o fixture reais, re-exportados no conftest gerado.
"""
from __future__ import annotations

import os
import tempfile

import pytest

_CONFTEST = """
from tests.conftest import (  # noqa: F401
    _pasta_das_raizes,
    pytest_configure,
    pytest_sessionfinish,
    pytest_terminal_summary,
    pytest_unconfigure,
    raiz_temporaria,
)
"""

_RASPADOR_SEM_DOWNLOAD_PATH = """
import tempfile


def test_tempfile_do_teste():
    tempfile.mkdtemp()  # como o eSAJ sem ``download_path``: cai na ``raiz_temporaria``
"""

_SUBPROCESSO = """
import subprocess
import sys


def test_subprocesso_deixa_pasta_no_tmp():
    subprocess.run([sys.executable, "-c", "import tempfile; tempfile.mkdtemp(prefix='sobra_')"], check=True)
"""


def test_pasta_deixada_no_tmp_do_sistema_reprova_a_suite(pytester):
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(test_raspador=_RASPADOR_SEM_DOWNLOAD_PATH, test_subprocesso=_SUBPROCESSO)

    # ``-p no:asyncio``: ver ``tests/test_anti_bot_marker.py``.
    resultado = pytester.runpytest_inprocess("-p", "no:asyncio")

    # Os testes passam; quem reprova é a sessão, pelo que sobrou no TMP.
    resultado.assert_outcomes(passed=2)
    assert resultado.ret == pytest.ExitCode.TESTS_FAILED
    resultado.stdout.fnmatch_lines(["*sobras no TMP do sistema*", "Sobrou em *tmp_do_sistema*", "  sobra_*"])


def test_tempfile_do_teste_nao_reprova_e_o_tmp_volta_ao_fim(pytester):
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(test_raspador=_RASPADOR_SEM_DOWNLOAD_PATH)
    antes = os.environ["TMPDIR"], tempfile.tempdir

    resultado = pytester.runpytest_inprocess("-p", "no:asyncio")

    resultado.assert_outcomes(passed=1)
    assert resultado.ret == pytest.ExitCode.OK
    assert (os.environ["TMPDIR"], tempfile.tempdir) == antes
