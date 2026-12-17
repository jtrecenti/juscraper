"""Offline contract tests for TJTO cjsg.

The TJTO Solr search has no pre-request flow: the public ``cjsg`` POSTs
directly to ``consulta.php``. Pagination is offset-based: ``start=0`` for
page 1, ``start=20`` for page 2, etc.
"""
import pandas as pd
import pytest
import responses
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjto.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjto.schemas import InputCJSGTJTO
from tests._helpers import corpo_enviado, load_sample

CJSG_FIELDS = {
    "processo", "uuid", "classe", "tipo_julgamento", "assunto",
    "competencia", "relator", "data_autuacao", "data_julgamento",
    "processo_link",
}


def _add_post(
    query: str, *, start: int, sample_path: str, instancia: str = "2", corpo: str | None = None, **filtros
) -> None:
    """Registra o POST da página ``start``; ``corpo`` troca o sample lido de ``sample_path``.

    ``filtros`` são campos de :class:`InputCJSGTJTO`, como ``tipo_documento``.
    """
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjto", sample_path) if corpo is None else corpo,
        status=200,
        content_type="text/html; charset=utf-8",
        match=[urlencoded_params_matcher(
            build_cjsg_payload(InputCJSGTJTO(pesquisa=query, **filtros), start=start, instancia=instancia),
            allow_blank=True,
        )],
    )


@responses.activate
def test_cjsg_typical_com_paginacao(mocker):
    """Two pages: ``start=0`` then ``start=20`` (Solr offset)."""
    mocker.patch("time.sleep")
    _add_post("dano moral", start=0, sample_path="cjsg/results_normal_page_01.html")
    _add_post("dano moral", start=20, sample_path="cjsg/results_normal_page_02.html")

    df = jus.scraper("tjto").cjsg("dano moral", paginas=range(1, 3))

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_FIELDS
    assert len(df) > 0


@responses.activate
def test_cjsg_single_page(mocker):
    """Single-hit query: only one POST with ``start=0``."""
    mocker.patch("time.sleep")
    _add_post('"alimentos avoengos"', start=0, sample_path="cjsg/single_page.html")

    df = jus.scraper("tjto").cjsg('"alimentos avoengos"', paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_FIELDS
    assert len(df) == 9


@responses.activate
def test_cjsg_no_results(mocker):
    """Zero-hit query returns an empty DataFrame (not an error)."""
    mocker.patch("time.sleep")
    _add_post("juscraper_probe_zero_hits_xyzqwe", start=0,
              sample_path="cjsg/no_results.html")

    df = jus.scraper("tjto").cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert df.empty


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
