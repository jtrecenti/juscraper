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
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjpb.download import SEARCH_URL, build_cjsg_payload
from juscraper.courts.tjpb.schemas import InputCJSGTJPB
from tests._helpers import corpo_json_enviado, load_sample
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
    """Todo filtro público chega ao corpo JSON, no campo que o portal filtra.

    Valores reais do portal (17/12/2026): classe 50 (Apelação Cível), órgão 6
    (1ª Câmara Cível), relator 18. O número do processo vai em ``nr_processo``;
    com ``nr_rocesso``, como ia até então, o servidor devolvia a busca sem o filtro.
    """
    mocker.patch("time.sleep")
    add_get_classes()
    _add_post_no_results(build_cjsg_payload(
        InputCJSGTJPB(
            pesquisa="dano moral",
            numero_processo="0815435-18.2022.8.15.0001",
            id_classe="50",
            id_orgao_julgador="6",
            id_relator="18",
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
        numero_processo="0815435-18.2022.8.15.0001",
        id_classe="50",
        id_orgao_julgador="6",
        id_relator="18",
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
            "nr_processo": "0815435-18.2022.8.15.0001",
            "id_classe_judicial": "50",
            "id_orgao_julgador": "6",
            "id_relator": "18",
            "dt_inicio": "01/01/2024",
            "dt_fim": "31/03/2024",
            "id_origem": "2",
            "decisoes": True,
        },
        "page": 1,
    }


@responses.activate
def test_numero_processo_vai_no_campo_que_o_portal_filtra(mocker):
    """``numero_processo`` vai em ``nr_processo``; ``nr_rocesso`` o servidor ignora."""
    mocker.patch("time.sleep")
    add_get_classes()
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample("tjpb", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
    )

    jus.scraper("tjpb").cjsg("dano moral", paginas=1, numero_processo="0815435-18.2022.8.15.0001")

    busca = next(c for c in responses.calls if c.request.method == "POST")
    filtros = corpo_json_enviado(busca.request)["jurisprudencia"]
    assert filtros["nr_processo"] == "0815435-18.2022.8.15.0001"
    assert "nr_rocesso" not in filtros
