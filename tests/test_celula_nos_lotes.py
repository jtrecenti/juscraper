"""A mesma célula da tabela de entrada dá o mesmo texto no rótulo do lote, no código do eSAJ e no do TSE."""
import re
from collections import namedtuple

import pytest

from juscraper.core.failures import EntradaInvalidaError
from juscraper.core.lote import rotulo_da_linha
from juscraper.courts._esaj.acordao import codigo_da_linha
from juscraper.courts.tse.download import normalizar_codigo_decisao
from tests.core.test_celula import CELULAS

Linha = namedtuple("Linha", ["codigo"])


def _codigo_ou_none(ler, *args):
    try:
        return ler(*args)
    except EntradaInvalidaError:
        return None


@pytest.mark.parametrize(("valor", "_vazia", "texto"), CELULAS)
def test_rotulo_e_codigos_do_esaj_e_do_tse_leem_a_celula_do_mesmo_jeito(valor, _vazia, texto):
    esaj = _codigo_ou_none(codigo_da_linha, "codigo", valor, re.compile(r"\d+"), "cjsg")
    tse = _codigo_ou_none(normalizar_codigo_decisao, valor)

    assert rotulo_da_linha(Linha(valor), "codigo") == (texto or "(sem codigo)")
    assert esaj == tse == (texto if texto and texto.isdigit() else None)
