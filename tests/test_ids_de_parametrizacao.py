"""A guarda dos ids de parametrização em ``tests/conftest.py`` (``pytest_make_parametrize_id``).

Caso: o ``gzip.compress`` num ``parametrize`` de ``tests/core/test_compressao.py``
pôs a hora da coleta no id; dois workers do xdist coletaram em segundos
diferentes e a suíte inteira caiu com "Different tests were collected" (CI do
#1163). Limite: a guarda não vê id de texto ou número tirado da hora ou do
acaso (``date.today()``, ``random``); ver ``docs/_dev/testes.md`` >
**Ids de parametrização estáveis**.
"""
from __future__ import annotations

import gzip
import zlib

import pytest

from tests.conftest import pytest_make_parametrize_id

BINARIOS = [gzip.compress(b"x", mtime=0), zlib.compress(b"x"), b"\x00\x01", b"\xff"]
TEXTOS = [b"", b"2972172", "<html>Acórdão</html>\n\t".encode()]


@pytest.mark.parametrize("valor", BINARIOS, ids=["gzip", "zlib", "controle", "fora-do-utf8"])
def test_bytes_binarios_sem_id_explicito_reprovam_a_coleta(valor):
    with pytest.raises(ValueError, match=r"'corpo' tiraria o id do teste de bytes binários .* ids="):
        pytest_make_parametrize_id(valor, "corpo")


@pytest.mark.parametrize("valor", [*TEXTOS, "\x00", 1.5, None])
def test_bytes_de_texto_e_outros_valores_ficam_com_o_id_do_pytest(valor):
    assert pytest_make_parametrize_id(valor, "corpo") is None
