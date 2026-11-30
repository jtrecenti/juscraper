"""Filter-propagation contract for TJAP cjsg."""
from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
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


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
def test_votacao_unanime_sem_acento_levanta_validation_error(metodo):
    """``votacao="Unanime"`` (sem acento) saiu na 0.6.0 e é recusado antes da rede.

    Ao vivo, em 15/11/2026, o Tucujuris devolvia para ``"Unanime"`` os mesmos
    acórdãos de ``"Maioria"``; o canônico é ``"Unânime"``.
    """
    with pytest.raises(ValidationError, match="votacao"):
        getattr(jus.scraper("tjap"), metodo)("dano moral", paginas=1, votacao="Unanime")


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
        ("cjsg", "query"),
        ("cjsg", "termo"),
        ("cjsg_download", "query"),
    ],
)
def test_aliases_removidos_levantam_typeerror(metodo, nome_antigo):
    """Os aliases deprecados saíram na 0.6.0: o nome antigo levanta ``TypeError``."""
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjap"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJAPScraper.{metodo}()",
    )


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
def test_filtro_so_nomeado_por_posicao_levanta_typeerror(metodo):
    """Desde a 0.6.0, ``palavras_exatas`` e os filtros depois dele só vão por nome."""
    posicionais = ("dano moral", 1, "0", None, None, None, True)
    with pytest.raises(TypeError, match="positional argument"):
        getattr(jus.scraper("tjap"), metodo)(*posicionais)
