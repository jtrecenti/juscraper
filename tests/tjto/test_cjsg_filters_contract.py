"""Filter-propagation contract for TJTO cjsg.

The Solr backend uses ``tempo_julgados='pers'`` (custom interval) when
``dat_jul_ini``/``dat_jul_fim`` are populated; the pipeline leaves them in
``dd/mm/yyyy`` (the schema's ``BACKEND_DATE_FORMAT``), as the builder sends them.
"""
import pandas as pd
import pytest
import responses
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.courts.tjto.download import BASE_URL, build_cjsg_payload
from tests._helpers import assert_unknown_kwarg_raises, corpo_form_enviado, load_sample


def _add_post(expected_payload: dict, sample: str = "cjsg/no_results.html") -> None:
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjto", sample),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[urlencoded_params_matcher(expected_payload, allow_blank=True)],
    )


@responses.activate
def test_cjsg_all_filters_land_in_body(mocker):
    """Every TJTO public filter must reach the form body."""
    mocker.patch("time.sleep")
    _add_post(build_cjsg_payload(
        "dano moral",
        start=0,
        type_minuta="2",
        tip_criterio_inst="2",
        tip_criterio_data="ASC",
        numero_processo="0000000-00.0000.0.00.0000",
        dat_jul_ini="01/01/2024",
        dat_jul_fim="31/03/2024",
        soementa=True,
    ))

    df = jus.scraper("tjto").cjsg(
        "dano moral",
        paginas=1,
        tipo_documento="decisoes",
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
        "type_minuta_selected": "2",
        "q": "dano moral",
        "tip_criterio_inst": "2",
        "tip_criterio_data": "ASC",
        "numero_processo": "0000000-00.0000.0.00.0000",
        "tempo_julgados": "pers",
        "dat_jul_ini": "01/01/2024",
        "dat_jul_fim": "31/03/2024",
        "soementa": "on",
    }


@responses.activate
def test_cjsg_tipo_documento_decisoes_le_a_pagina_de_decisoes(mocker):
    """``tipo_documento="decisoes"`` pede ``type_minuta`` 2 e lê a página real de decisões.

    Fica offline porque a integração do TJTO cabe em 4 POSTs (ver ``test_cjsg.py``).
    """
    mocker.patch("time.sleep")
    _add_post(
        build_cjsg_payload("direito", start=0, type_minuta="2", tip_criterio_inst="2"),
        sample="cjsg/decisoes_single_page.html",
    )

    df = jus.scraper("tjto").cjsg("direito", paginas=1, tipo_documento="decisoes")

    assert len(df) == 3
    assert df["processo"].notna().all()


def test_cjsg_data_publicacao_kwarg_raises():
    """TJTO backend Solr so expoe filtro de data de julgamento
    (``dat_jul_ini``/``dat_jul_fim``); :class:`InputCJSGTJTO` so herda
    :class:`DataJulgamentoMixin`, entao ``data_publicacao_*`` deve cair como
    ``extra_forbidden`` -> ``TypeError`` em vez de silently drop (refs #186)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjto").cjsg,
        "data_publicacao_inicio",
        "dano moral",
        paginas=1,
    )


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
        getattr(jus.scraper("tjto"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJTOScraper.{metodo}()",
    )


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
def test_soementa_por_posicao_levanta_typeerror(metodo):
    """``soementa`` é só nomeado desde a 0.6.0: por posição, ``TypeError`` nativo, sem aviso."""
    posicionais = ("dano moral", 1, "acordaos", "DESC", None, None, None)  # Os 7 que continuam posicionais.
    with pytest.raises(TypeError, match="positional argument"):
        getattr(jus.scraper("tjto"), metodo)(*posicionais, True)  # noqa: FBT003 - booleano por posição é o caso testado
