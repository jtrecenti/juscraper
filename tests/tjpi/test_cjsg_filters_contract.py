"""Filter-propagation contract for TJPI cjsg.

After PR #94, ``TJPIScraper.cjsg`` wires ``data_julgamento_inicio``/``fim``
through ``apply_input_pipeline_search`` (ISO ``BACKEND_DATE_FORMAT``) to ``data_min``/``data_max``
on the GET query-string.
"""
import pandas as pd
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts.tjpi.download import BASE_URL, build_cjsg_params
from juscraper.courts.tjpi.schemas import InputCJSGTJPI
from tests._helpers import load_sample, params_enviados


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
            InputCJSGTJPI(
                pesquisa="dano moral",
                tipo="Acórdão",
                relator="AGRIMAR RODRIGUES DE ARAUJO",
                classe="AGRAVO DE INSTRUMENTO",
                orgao="1ª Câmara Especializada Cível",
                data_julgamento_inicio="2024-01-01",
                data_julgamento_fim="2024-03-31",
            ),
            page=1,
        ))],
    )

    df = jus.scraper("tjpi").cjsg(
        "dano moral",
        paginas=1,
        tipo="Acórdão",
        relator="AGRIMAR RODRIGUES DE ARAUJO",
        classe="AGRAVO DE INSTRUMENTO",
        orgao="1ª Câmara Especializada Cível",
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de parâmetro do backend ficam pinados aqui.
    assert params_enviados(responses.calls[0].request) == {
        "q": "dano moral",
        "page": "1",
        "tipo": "Acórdão",
        "relator": "AGRIMAR RODRIGUES DE ARAUJO",
        "classe": "AGRAVO DE INSTRUMENTO",
        "orgao": "1ª Câmara Especializada Cível",
        "data_min": "2024-01-01",
        "data_max": "2024-03-31",
    }


@responses.activate
def test_cjsg_data_julgamento_aceita_formato_brasileiro(mocker):
    """Datas em ``DD/MM/YYYY`` chegam coercidas em ISO ao backend.

    Cobre o caminho end-to-end de ``apply_input_pipeline_search`` lendo
    ``BACKEND_DATE_FORMAT='%Y-%m-%d'`` declarado em :class:`InputCJSGTJPI`
    e convertendo via ``coerce_brazilian_date``. Se o schema esquecer de
    declarar o ``BACKEND_DATE_FORMAT``, o backend recebe
    ``data_min=01/01/2024`` em vez de ``2024-01-01`` e o matcher dispara
    ``ConnectionError`` (refs #182, #173, #167).
    """
    mocker.patch("time.sleep")
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("tjpi", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_cjsg_params(
            InputCJSGTJPI(
                pesquisa="dano moral", data_julgamento_inicio="2024-01-01", data_julgamento_fim="2024-03-31"
            ),
            page=1,
        ))],
    )

    df = jus.scraper("tjpi").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
    )

    assert isinstance(df, pd.DataFrame)
