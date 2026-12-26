"""Testa a importação em fatias da coleta (``_importar_a_fatia``, em ``tests/conftest.py``)."""

import sys

import pytest

from tests.conftest import _importar_a_fatia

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
