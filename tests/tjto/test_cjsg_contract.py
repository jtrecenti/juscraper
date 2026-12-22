"""Offline contract tests for TJTO cjsg.

The TJTO Solr search has no pre-request flow: the public ``cjsg`` POSTs
directly to ``consulta.php``. Pagination is offset-based: ``start=0`` for
page 1, ``start=20`` for page 2, etc.
"""
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from tests._helpers import corpo_enviado
from tests.tjto._cjsg_contract import _add_post


@responses.activate
def test_cjsg_uses_instancia_2(mocker):
    """The cjsg shortcut must always send ``tip_criterio_inst='2'``."""
    mocker.patch("time.sleep")
    _add_post("dano moral", start=0, sample_path="cjsg/results_normal_page_01.html")

    jus.scraper("tjto").cjsg("dano moral", paginas=1)

    body = corpo_enviado(responses.calls[0].request)
    assert "tip_criterio_inst=2" in body


# --- Conferência de cada resposta (docs/_dev/contagem-e-conferencia.md > Conferência de cada resposta) ---


@pytest.mark.parametrize(
    ("pagina_2", "mensagem"),
    [
        # "Nenhum documento encontrado" dentro do total de 3.513 páginas.
        ("cjsg/no_results.html", "deveria trazer documentos"),
        # O portal ignorou ``start`` e devolveu a página 1.
        ("cjsg/results_normal_page_01.html", "repete os itens da página 1"),
    ],
)
@responses.activate
def test_cjsg_pagina_2_reprovada_guarda_a_pagina_1(mocker, pagina_2, mensagem):
    """A página 2 que não passa na conferência é uma falha como a HTTP: a 1 fica no parcial.

    Antes, a vazia entrava como página sem linhas, e a repetida como página nova.
    """
    mocker.patch("time.sleep")
    _add_post("dano moral", start=0, sample_path="cjsg/results_normal_page_01.html")
    _add_post("dano moral", start=20, sample_path=pagina_2)

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjto").cjsg("dano moral", paginas=range(1, 3))

    causa = info.value.__cause__
    assert isinstance(causa, PaginaInesperadaError)
    assert mensagem in str(causa)
    assert causa.pagina == 2
    assert len(info.value.resultado) == 20


@responses.activate
def test_cjsg_resposta_que_nao_e_a_lista_levanta(mocker):
    """Uma página de manutenção no lugar da lista levanta, em vez de virar busca vazia."""
    mocker.patch("time.sleep")
    _add_post("dano moral", start=0, sample_path="", corpo="<html><body><h1>Manutenção</h1></body></html>")

    with pytest.raises(PaginaInesperadaError, match="não é a lista de resultados") as info:
        jus.scraper("tjto").cjsg("dano moral", paginas=1)

    assert info.value.pagina == 1
