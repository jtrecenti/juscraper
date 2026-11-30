"""Filter-propagation contract for TJAP cjsg."""
from typing import Any

import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from tests._helpers import assert_unknown_kwarg_raises, load_sample
from tests.tjap.test_cjsg_contract import BASE, _payload


@responses.activate
def test_cjsg_all_filters_land_in_json_body(mocker):
    """All TJAP public filters must reach the Tucujuris JSON payload."""
    mocker.patch("time.sleep")
    filters: dict[str, Any] = {
        "orgao": "tj",
        "numero_processo": "0000001-11.2024.8.03.0001",
        "numero_acordao": "12345",
        "numero_ano": "001858/1999",
        "palavras_exatas": True,
        "relator": "FULANO DE TAL",
        "secretaria": "CAMARA UNICA",
        "classe": "APELACAO",
        "votacao": "Unânime",
        "origem": "MACAPA",
    }
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjap", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload("dano moral", **filters))],
    )

    df = jus.scraper("tjap").cjsg("dano moral", paginas=1, **filters)

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_numero_processo_vai_ao_payload(mocker):
    """``numero_processo`` chega ao payload com o mesmo nome."""
    mocker.patch("time.sleep")
    numero = "0000001-11.2024.8.03.0001"
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjap", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload("dano moral", numero_processo=numero))],
    )

    df = jus.scraper("tjap").cjsg(
        "dano moral",
        paginas=1,
        numero_processo=numero,
    )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_votacao_unanime_sem_acento_vira_unanime_com_aviso(mocker):
    """``votacao="Unanime"`` vai ao portal como ``"Unânime"``, com aviso.

    Ao vivo, em 15/11/2026, o Tucujuris devolvia para ``"Unanime"`` os mesmos
    acordaos de ``"Maioria"``.
    """
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjap", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload("dano moral", votacao="Unânime"))],
    )

    with pytest.warns(DeprecationWarning, match='votacao="Unanime".*deprecado') as avisos:
        df = jus.scraper("tjap").cjsg("dano moral", paginas=1, votacao="Unanime")

    assert isinstance(df, pd.DataFrame)
    assert [str(a.message) for a in avisos] == [
        'votacao="Unanime" esta deprecado: o portal trata esse valor como "Maioria". '
        'O juscraper passa a enviar "Unânime"; use votacao="Unânime".'
    ]


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJAP` raise ``TypeError`` with
    the field name, instead of being silently dropped (refs #84, #93, #165)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjap").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


@pytest.mark.parametrize(
    ("metodo", "nome_antigo"),
    [
        ("cjsg", "numero_cnj"),
        ("cjsg_download", "numero_cnj"),
    ],
)
def test_aliases_removidos_levantam_typeerror(metodo, nome_antigo):
    """Os aliases deprecados na 0.3.0 saíram na 0.6.0: o nome antigo levanta ``TypeError``."""
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjap"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJAPScraper.{metodo}()",
    )
