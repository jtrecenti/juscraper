"""Construtor dos raspadores da família ``_trf``: ``politica=``, argumentos recusados e sigla."""

from __future__ import annotations

import pytest
import responses

import juscraper as jus
from tests._helpers import timeout_enviado
from tests.trf5.test_cpopg_contract import _buscas


@responses.activate
def test_politica_do_cpopg_chega_a_cada_requisicao() -> None:
    """O ``timeout`` de ``politica={"cpopg": ...}`` vale para o formulário, a busca e o detalhe."""
    _buscas("one_result")

    df = jus.scraper("trf5", sleep_time=0, politica={"cpopg": {"timeout": 7}}).cpopg("00584573120254058000")

    assert df.iloc[0]["motivo_falha"] is None
    assert [timeout_enviado(c.request) for c in responses.calls] == [7] * 3


def test_argumento_desconhecido_no_construtor_levanta() -> None:
    """Nome que o construtor não conhece levanta ``TypeError``, em vez de ser ignorado."""
    with pytest.raises(TypeError, match="timeout"):
        jus.scraper("trf5", timeout=5)


def test_tribunal_name_e_a_sigla_do_tribunal() -> None:
    assert jus.scraper("trf5").tribunal_name == "TRF5"
