"""Filter-propagation contract for TJTO cjpg (1st instance).

Same payload semantics as ``cjsg``, but the ``cjpg`` shortcut forces
``tip_criterio_inst='1'``.
"""
from datetime import date

import pandas as pd
import pytest
import responses
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.courts.tjto.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjto.schemas import InputCJPGTJTO
from tests._helpers import ALIASES_REMOVIDOS, assert_unknown_kwarg_raises, corpo_form_enviado, load_sample


def _add_post(expected_payload: dict) -> None:
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjto", "cjpg/no_results.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[urlencoded_params_matcher(expected_payload, allow_blank=True)],
    )


@responses.activate
def test_cjpg_all_filters_land_in_body(mocker):
    """Every TJTO public filter must reach the form body for cjpg too."""
    mocker.patch("time.sleep")
    _add_post(build_cjsg_payload(
        InputCJPGTJTO(
            pesquisa='"dano moral"',
            tipo_documento="sentencas",
            ordenacao="ASC",
            numero_processo="0000000-00.0000.0.00.0000",
            data_julgamento_inicio="01/01/2024",
            data_julgamento_fim="31/03/2024",
            soementa=True,
        ),
        start=0,
        instancia="1",
    ))

    df = jus.scraper("tjto").cjpg(
        '"dano moral"',
        paginas=1,
        tipo_documento="sentencas",
        ordenacao="ASC",
        numero_processo="0000000-00.0000.0.00.0000",
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
        soementa=True,
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de campo do Solr ficam pinados aqui.
    assert corpo_form_enviado(responses.calls[0].request) == {
        "start": "0",
        "rows": "20",
        "type_minuta_selected": "3",
        "q": '"dano moral"',
        "tip_criterio_inst": "1",
        "tip_criterio_data": "ASC",
        "numero_processo": "0000000-00.0000.0.00.0000",
        "tempo_julgados": "pers",
        "dat_jul_ini": "01/01/2024",
        "dat_jul_fim": "31/03/2024",
        "soementa": "on",
    }


# --- Auto-fill de data parcial (TJTO não passa por run_auto_chunk) -----------
# Refs bug TJSP cjpg: o pipeline canônico (``apply_input_pipeline_search``)
# autopreenche a data faltante para que backends sem auto-chunk (como TJTO
# cjpg) também recebam ambas as datas.


@responses.activate
def test_cjpg_so_data_inicio_autopreenche_fim_com_hoje(mocker):
    """Só ``data_julgamento_inicio`` → backend recebe ``dat_jul_fim=hoje``."""
    mocker.patch("time.sleep")
    hoje_br = date.today().strftime("%d/%m/%Y")
    _add_post(build_cjsg_payload(
        InputCJPGTJTO(pesquisa='"dano moral"', data_julgamento_inicio="01/01/2024", data_julgamento_fim=hoje_br),
        start=0,
        instancia="1",
    ))

    with pytest.warns(UserWarning, match=r"data_julgamento_fim"):
        df = jus.scraper("tjto").cjpg(
            '"dano moral"', paginas=1,
            data_julgamento_inicio="01/01/2024",
        )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjpg_so_data_fim_autopreenche_inicio_com_1990(mocker):
    """Só ``data_julgamento_fim`` → backend recebe ``dat_jul_ini=01/01/1990``."""
    mocker.patch("time.sleep")
    _add_post(build_cjsg_payload(
        InputCJPGTJTO(pesquisa='"dano moral"', data_julgamento_inicio="01/01/1990", data_julgamento_fim="31/12/2024"),
        start=0,
        instancia="1",
    ))

    with pytest.warns(UserWarning, match=r"01/01/1990"):
        df = jus.scraper("tjto").cjpg(
            '"dano moral"', paginas=1,
            data_julgamento_fim="31/12/2024",
        )

    assert isinstance(df, pd.DataFrame)


def test_cjpg_data_publicacao_kwarg_raises():
    """Mesmo principio do cjsg: :class:`InputCJPGTJTO` so herda
    :class:`DataJulgamentoMixin` (o backend Solr nao expoe filtro de data
    de publicacao), entao ``data_publicacao_*`` deve cair como
    ``extra_forbidden`` -> ``TypeError`` (refs #186)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjto").cjpg,
        "data_publicacao_inicio",
        '"dano moral"',
        paginas=1,
    )


@pytest.mark.parametrize("metodo", ["cjpg", "cjpg_download"])
def test_aliases_removidos_levantam_typeerror(metodo):
    """Os aliases que saíram na 0.7.0 chegam ao schema e levantam ``TypeError``, em vez de serem ignorados."""
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjto"), metodo),
        ALIASES_REMOVIDOS,
        "dano moral",
        paginas=1,
        rotulo=f"TJTOScraper.{metodo}()",
    )
