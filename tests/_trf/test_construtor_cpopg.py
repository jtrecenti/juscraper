"""Construtor dos raspadores da família ``_trf``: ``politica=``, argumentos recusados, sigla e teto de renovações."""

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
    assert len(responses.calls) == 3
    assert [timeout_enviado(c.request) for c in responses.calls] == [7] * 3


def test_argumento_desconhecido_no_construtor_levanta() -> None:
    """Nome que o construtor não conhece levanta ``TypeError``, em vez de ser ignorado."""
    with pytest.raises(TypeError, match="timeout"):
        jus.scraper("trf5", timeout=5)


def test_tribunal_name_e_a_sigla_do_tribunal() -> None:
    assert jus.scraper("trf5").tribunal_name == "TRF5"


@pytest.mark.parametrize(("valor", "erro"), [(0, ValueError), ("2", TypeError)])
def test_teto_de_renovacoes_invalido_cita_o_parametro(valor: object, erro: type[Exception]) -> None:
    """O erro do teto inválido começa pelo nome do parâmetro, como o usuário o escreveu."""
    with pytest.raises(erro, match=r"^max_renovacoes_falhas_seguidas deve ser None ou um inteiro"):
        jus.scraper("trf5", max_renovacoes_falhas_seguidas=valor)
