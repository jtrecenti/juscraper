"""A guarda dos ids de parametrização em ``tests/conftest.py``.

Regra: ``docs/_dev/testes.md`` > **Ids de parametrização estáveis**.
"""
from __future__ import annotations

import gzip

import pytest

from tests.conftest import pytest_make_parametrize_id

BINARIOS = [gzip.compress(b"x", mtime=0), b"\x00\x01"]
TEXTOS = [b"", b"2972172", "<html>Acórdão</html>\n\t".encode()]


@pytest.mark.parametrize("valor", BINARIOS, ids=["gzip", "controle"])
def test_bytes_binarios_sem_id_explicito_reprovam_a_coleta(valor):
    with pytest.raises(ValueError, match=r"'corpo' tiraria o id do teste de bytes binários .* ids="):
        pytest_make_parametrize_id(valor, "corpo")


@pytest.mark.parametrize("valor", [*TEXTOS, "\x00"])
def test_bytes_de_texto_e_outros_valores_ficam_com_o_id_do_pytest(valor):
    assert pytest_make_parametrize_id(valor, "corpo") is None
