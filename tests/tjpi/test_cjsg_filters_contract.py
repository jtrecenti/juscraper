"""Filter-propagation contract for TJPI cjsg.

After PR #94, ``TJPIScraper.cjsg`` wires ``data_julgamento_inicio``/``fim``
through ``apply_input_pipeline_search`` (ISO ``BACKEND_DATE_FORMAT``) to ``data_min``/``data_max``
on the GET query-string.
"""
import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts.tjpi.download import BASE_URL, build_cjsg_params
from tests._helpers import assert_unknown_kwarg_raises, load_sample, params_enviados


@responses.activate
def test_cjsg_all_filters_land_in_query_params(mocker):
    """Every TJPI public filter must reach the GET query-string.

    Note: ``TJPIScraper.cjsg`` exposes only ``data_julgamento_inicio``/``fim``
    (wired to ``data_min``/``data_max``, already ISO from the schema); ``data_publicacao_*``
    is not in the public signature, so the publication date filter does not
    enter the matcher.
    """
    mocker.patch("time.sleep")
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("tjpi", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_cjsg_params(
            "dano moral",
            page=1,
            tipo="Acordao",
            relator="FULANO DE TAL",
            classe="Apelacao",
            orgao="1a Camara Civel",
            data_min="2024-01-01",
            data_max="2024-03-31",
        ))],
    )

    df = jus.scraper("tjpi").cjsg(
        "dano moral",
        paginas=1,
        tipo="Acordao",
        relator="FULANO DE TAL",
        classe="Apelacao",
        orgao="1a Camara Civel",
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de parâmetro do backend ficam pinados aqui.
    assert params_enviados(responses.calls[0].request) == {
        "q": "dano moral",
        "page": "1",
        "tipo": "Acordao",
        "relator": "FULANO DE TAL",
        "classe": "Apelacao",
        "orgao": "1a Camara Civel",
        "data_min": "2024-01-01",
        "data_max": "2024-03-31",
    }


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJPI` raise ``TypeError`` with
    the field name (refs #84, #93)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjpi").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


def test_cjsg_data_publicacao_kwarg_raises():
    """TJPI backend nao expoe filtro de data de publicacao; ``InputCJSGTJPI``
    nao herda ``DataPublicacaoMixin``, entao ``data_publicacao_*`` deve cair
    como ``extra_forbidden`` -> ``TypeError`` (refs #84, #93, #125, #186)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjpi").cjsg,
        "data_publicacao_inicio",
        "dano moral",
        paginas=1,
    )


def test_cjsg_download_unknown_kwarg_raises():
    """``cjsg_download`` rejects unknown kwargs at the lower-level entry point
    too — guards against silent drop when the caller skips :meth:`cjsg` (refs #183)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjpi").cjsg_download,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


@responses.activate
def test_cjsg_data_julgamento_aceita_formato_brasileiro(mocker):
    """Datas em ``DD/MM/YYYY`` chegam coercidas em ISO ao backend.

    Cobre o caminho end-to-end de ``apply_input_pipeline_search`` lendo
    ``BACKEND_DATE_FORMAT='%Y-%m-%d'`` declarado em :class:`InputCJSGTJPI`
    e convertendo via ``coerce_brazilian_date``. Se o schema esquecer de
    declarar o ``BACKEND_DATE_FORMAT``, o backend recebe
    ``data_min=01/01/2024`` em vez de ``2024-01-01`` e o matcher dispara
    ``ConnectionError`` (refs #182, #173, #167)."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("tjpi", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_cjsg_params(
            "dano moral",
            page=1,
            data_min="2024-01-01",
            data_max="2024-03-31",
        ))],
    )

    df = jus.scraper("tjpi").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
    )

    assert isinstance(df, pd.DataFrame)


#: Aliases deprecados que saíram na 0.6.0: os de ``pesquisa`` e os de datas.
_ALIASES_REMOVIDOS = (
    "query", "termo", "data_inicio", "data_fim",
    "data_julgamento_de", "data_julgamento_ate", "data_publicacao_de", "data_publicacao_ate",
)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize("nome_antigo", _ALIASES_REMOVIDOS)
def test_aliases_removidos_levantam_typeerror(metodo, nome_antigo):
    """O alias que saiu na 0.6.0 chega ao schema e levanta ``TypeError``, em vez de ser ignorado."""
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjpi"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJPIScraper.{metodo}()",
    )
