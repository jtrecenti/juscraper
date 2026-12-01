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
from juscraper.courts.tjpb.schemas import InputCJSGTJPB
from tests._helpers import ALIASES_REMOVIDOS, assert_unknown_kwarg_raises, corpo_json_enviado, load_sample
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
        InputCJSGTJPB(
            pesquisa="dano moral",
            numero_processo="0000000-00.0000.0.00.0000",
            id_classe="C123",
            id_orgao_julgador="O456",
            id_relator="R789",
            id_origem="2",
            data_julgamento_inicio="2024-01-01",
            data_julgamento_fim="2024-03-31",
            decisoes=True,
        ),
        page=1,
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


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
def test_aliases_removidos_levantam_typeerror(metodo):
    """Os aliases deprecados saíram na 0.7.0: os nomes antigos levantam ``TypeError``.

    No ``cjsg``, o alias de data também não alimenta mais o pós-filtro local de
    ``data_julgamento``: chega ao schema e é recusado.
    """
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjpb"), metodo),
        [*ALIASES_REMOVIDOS, "nr_processo", "id_classe_judicial"],
        "dano moral",
        paginas=1,
        rotulo=f"TJPBScraper.{metodo}()",
    )
