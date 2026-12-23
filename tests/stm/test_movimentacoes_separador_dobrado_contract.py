"""O trecho vazio entre dois separadores do modal de movimentações do STM é pulado, sem cortar as seguintes."""
from __future__ import annotations

import pytest
import responses

import juscraper as jus
from tests._helpers import load_sample, trocar
from tests.stm._movimentacoes_contract import COM_DOCUMENTO
from tests.stm._movimentacoes_contract import _add as _add_movimentacoes

pytestmark = pytest.mark.usefixtures("pausas")

_PRIMEIRO_SEPARADOR = "<span class='tab'>CAIXA Nº 252 DES.</span><hr/>"


@responses.activate
def test_separador_dobrado_nao_corta_as_movimentacoes_seguintes():
    original = load_sample("stm", "movimentacoes/com_documento.html")
    _add_movimentacoes(COM_DOCUMENTO, "com_documento.html")
    _add_movimentacoes(COM_DOCUMENTO, body=trocar(original, _PRIMEIRO_SEPARADOR, _PRIMEIRO_SEPARADOR + "<hr/>"))
    stm = jus.scraper("stm", sleep_time=0)

    esperado = stm.movimentacoes(COM_DOCUMENTO)
    dobrado = stm.movimentacoes(COM_DOCUMENTO)

    assert len(esperado) == 47
    assert dobrado.equals(esperado)
