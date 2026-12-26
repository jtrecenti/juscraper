"""Testa a coleta de ``tests/conftest.py``: sem o coletor de lixo e, a frio, com a importação em fatias."""

import sys

import pytest

from tests.conftest import _importar_a_fatia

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


_MODULOS = {
    "test_a_bom": "",
    "test_b_quebrado": "1 / 0",
    "test_c_avisa": "import warnings; warnings.warn('velho', DeprecationWarning)",
    "test_d_pula": "import pytest; pytest.skip('sem extra', allow_module_level=True)",
    "test_e_bom": "",
    "test_f_reprova": "import pytest; pytest.fail('sample que o parser não lê')",
    "test_g_sai": "raise SystemExit",
}


@pytest.fixture
def raiz(tmp_path, monkeypatch):
    raiz = tmp_path / "suite_a_frio"
    raiz.mkdir()
    (raiz / "__init__.py").touch()
    for nome, codigo in _MODULOS.items():
        (raiz / f"{nome}.py").write_text(codigo, encoding="utf-8")
    monkeypatch.syspath_prepend(tmp_path)
    yield raiz
    _tirar_os_importados()
    sys.modules.pop("suite_a_frio", None)


def _tirar_os_importados() -> list[str]:
    nomes = sorted(nome for nome in sys.modules if nome.startswith("suite_a_frio."))
    for nome in nomes:
        del sys.modules[nome]
    return [nome.partition(".")[2] for nome in nomes]


def test_o_que_falha_avisa_ou_pula_fica_para_a_coleta_relatar(raiz):
    _importar_a_fatia(raiz, 0, 1)

    assert _tirar_os_importados() == ["test_a_bom", "test_e_bom"]


def test_as_fatias_repartem_os_arquivos_sem_repetir(raiz):
    por_worker = []
    for posicao in range(2):
        _importar_a_fatia(raiz, posicao, 2)
        por_worker.append(_tirar_os_importados())

    assert por_worker == [["test_a_bom"], ["test_e_bom"]]
