"""Filter-propagation contract for TJPB cjsg.

The TJPB backend's release-date filter is ``dt_inicio``/``dt_fim`` inside
``jurisprudencia``; ``normalize_datas`` keeps ISO ``yyyy-mm-dd``, and
``build_cjsg_payload`` sends ``dd/mm/yyyy``, the only format the API accepts
(ISO answers HTTP 500, measured on 2026-11-29). The client also runs a post-filter
on the parsed DataFrame against ``data_julgamento`` — for filter contracts
we use the ``no_results`` sample so the post-filter is a no-op regardless
of date ranges.
"""

import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjpb.download import SEARCH_URL, build_cjsg_payload
from tests._helpers import assert_unknown_kwarg_raises, corpo_json_enviado, load_sample
from tests.tjpb._helpers import add_get_classes


def _add_post_no_results(expected_payload: dict) -> None:
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample("tjpb", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(expected_payload)],
    )


@responses.activate
def test_cjsg_all_filters_land_in_body(mocker):
    """Every TJPB public filter must reach the JSON body."""
    mocker.patch("time.sleep")
    add_get_classes()
    _add_post_no_results(build_cjsg_payload(
        pesquisa="dano moral",
        page=1,
        nr_processo="0000000-00.0000.0.00.0000",
        id_classe="C123",
        id_orgao_julgador="O456",
        id_relator="R789",
        id_origem="2",
        dt_inicio="2024-01-01",
        dt_fim="2024-03-31",
        decisoes=True,
    ))

    df = jus.scraper("tjpb").cjsg(
        "dano moral",
        paginas=1,
        numero_processo="0000000-00.0000.0.00.0000",
        id_classe="C123",
        id_orgao_julgador="O456",
        id_relator="R789",
        id_origem="2",
        decisoes=True,
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de campo do backend ficam pinados aqui.
    busca = next(c for c in responses.calls if c.request.method == "POST")
    assert corpo_json_enviado(busca.request) == {
        "jurisprudencia": {
            "ementa": "dano moral",
            "teor": "",
            "nr_rocesso": "0000000-00.0000.0.00.0000",
            "id_classe_judicial": "C123",
            "id_orgao_julgador": "O456",
            "id_relator": "R789",
            "dt_inicio": "01/01/2024",
            "dt_fim": "31/03/2024",
            "id_origem": "2",
            "decisoes": True,
        },
        "page": 1,
    }


@responses.activate
def test_cjsg_query_alias_emits_deprecation_warning(mocker):
    """The deprecated ``query`` alias is normalized to ``pesquisa``."""
    mocker.patch("time.sleep")
    add_get_classes()
    _add_post_no_results(build_cjsg_payload(pesquisa="dano moral", page=1))

    with pytest.warns(DeprecationWarning, match="query.*deprecado"):
        df = jus.scraper("tjpb").cjsg(pesquisa=None, query="dano moral", paginas=1)

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_termo_alias_emits_deprecation_warning(mocker):
    """The deprecated ``termo`` alias is also normalized."""
    mocker.patch("time.sleep")
    add_get_classes()
    _add_post_no_results(build_cjsg_payload(pesquisa="dano moral", page=1))

    with pytest.warns(DeprecationWarning, match="termo.*deprecado"):
        df = jus.scraper("tjpb").cjsg(pesquisa=None, termo="dano moral", paginas=1)

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_nr_processo_alias_emits_deprecation_warning(mocker):
    """The deprecated ``nr_processo`` alias maps to ``numero_processo``."""
    mocker.patch("time.sleep")
    add_get_classes()
    _add_post_no_results(build_cjsg_payload(
        pesquisa="dano moral", page=1,
        nr_processo="0000000-00.0000.0.00.0000",
    ))

    with pytest.warns(DeprecationWarning, match="nr_processo.*deprecado"):
        df = jus.scraper("tjpb").cjsg(
            "dano moral", paginas=1,
            nr_processo="0000000-00.0000.0.00.0000",
        )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_id_classe_judicial_alias_emits_deprecation_warning(mocker):
    """The deprecated ``id_classe_judicial`` alias maps to ``id_classe`` and
    the backend body keeps the ``id_classe_judicial`` field (refs #129)."""
    mocker.patch("time.sleep")
    add_get_classes()
    _add_post_no_results(build_cjsg_payload(
        pesquisa="dano moral", page=1, id_classe="C123",
    ))

    with pytest.warns(DeprecationWarning, match="id_classe_judicial.*id_classe"):
        df = jus.scraper("tjpb").cjsg(
            "dano moral", paginas=1,
            id_classe_judicial="C123",
        )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_data_inicio_alias_maps_to_data_julgamento(mocker):
    """``data_inicio``/``data_fim`` map to ``data_julgamento_*`` via ``normalize_datas``."""
    mocker.patch("time.sleep")
    add_get_classes()
    _add_post_no_results(build_cjsg_payload(
        pesquisa="dano moral", page=1,
        dt_inicio="2024-01-01", dt_fim="2024-03-31",
    ))

    with pytest.warns(DeprecationWarning) as warning_list:
        df = jus.scraper("tjpb").cjsg(
            "dano moral", paginas=1,
            data_inicio="2024-01-01", data_fim="2024-03-31",
        )

    assert isinstance(df, pd.DataFrame)
    messages = [str(w.message) for w in warning_list]
    assert any("data_inicio" in m and "deprecado" in m for m in messages)
    assert any("data_fim" in m and "deprecado" in m for m in messages)


def test_cjsg_data_publicacao_kwarg_raises():
    """TJPB backend nao expoe filtro de data de publicacao;
    :class:`InputCJSGTJPB` so herda :class:`DataJulgamentoMixin`, entao
    ``data_publicacao_*`` deve cair como ``extra_forbidden`` -> ``TypeError``
    em vez de silently drop (refs #186)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjpb").cjsg,
        "data_publicacao_inicio",
        "dano moral",
        paginas=1,
    )
