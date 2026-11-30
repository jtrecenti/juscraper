"""Filter-propagation contract for TJDFT cjsg."""
import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from tests._helpers import assert_unknown_kwarg_raises, load_sample
from tests.tjdft.test_cjsg_contract import BASE, _add_page, _payload


@responses.activate
def test_cjsg_all_filters_land_in_json_body(mocker):
    """TJDFT-specific public filters must reach the POST JSON payload."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjdft", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(
                _payload(
                    "dano moral",
                    1,
                    sinonimos=False,
                    espelho=False,
                    inteiro_teor=True,
                    tamanho_pagina=25,
                )
            )
        ],
    )

    df = jus.scraper("tjdft").cjsg(
        "dano moral",
        paginas=1,
        sinonimos=False,
        espelho=False,
        buscar_em="inteiro_teor",
        tamanho_pagina=25,
    )

    assert isinstance(df, pd.DataFrame)


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJDFT` raise ``TypeError`` with
    the field name, instead of being silently dropped (refs #84, #93, #165)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjdft").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


@responses.activate
@pytest.mark.parametrize(
    ("kwargs", "tamanho"),
    [({}, 10), ({"tamanho_pagina": 10}, 10), ({"tamanho_pagina": 25}, 25)],
    ids=["nenhum", "so_canonico_default", "so_canonico"],
)
def test_cjsg_tamanho_pagina_vai_ao_payload(mocker, kwargs, tamanho):
    """``tamanho_pagina`` (ou o default 10) vai direto ao payload."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/no_results.json", tamanho_pagina=tamanho)

    df = jus.scraper("tjdft").cjsg("dano moral", paginas=1, **kwargs)

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_tamanho_pagina_40_e_o_maximo_aceito(mocker):
    """40 é o maior ``tamanho`` que a API aceita; vai ao payload sem ajuste."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/no_results.json", tamanho_pagina=40)

    df = jus.scraper("tjdft").cjsg("dano moral", paginas=1, tamanho_pagina=40)

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_tamanho_pagina_acima_de_40_falha_antes_da_rede():
    """Acima de 40 a API responde HTTP 400; o schema recusa antes da requisição."""
    with pytest.raises(ValidationError, match="less than or equal to 40"):
        jus.scraper("tjdft").cjsg("dano moral", paginas=1, tamanho_pagina=41)

    assert len(responses.calls) == 0


@responses.activate
def test_cjsg_data_julgamento_aceita_formato_brasileiro(mocker):
    """Datas em ``DD/MM/YYYY`` chegam coercidas em ISO ao backend.

    Cobre o caminho end-to-end de ``apply_input_pipeline_search`` lendo
    ``BACKEND_DATE_FORMAT='%Y-%m-%d'`` declarado em :class:`InputCJSGTJDFT`
    e convertendo via ``coerce_brazilian_date``. A data isolada chega ao
    payload como ``termosAcessorios`` na forma canonica
    ``"entre 2024-01-01 e 2024-03-31"`` — se o pipeline esquecer de
    coagir, o termo carrega o formato BR cru e o matcher dispara
    ``ConnectionError`` (refs #182, #173, #167)."""
    mocker.patch("time.sleep")
    expected_termos = [
        {"campo": "dataJulgamento", "valor": "entre 2024-01-01 e 2024-03-31"},
    ]
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjdft", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload("dano moral", 1, termos_acessorios=expected_termos))],
    )

    df = jus.scraper("tjdft").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
    )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_data_publicacao_vai_em_termos_acessorios(mocker):
    """``data_publicacao_inicio``/``_fim`` chegam ao corpo como termo ``dataPublicacao``."""
    mocker.patch("time.sleep")
    expected_termos = [
        {"campo": "dataPublicacao", "valor": "entre 2024-01-01 e 2024-03-31"},
    ]
    _add_page("dano moral", 1, "cjsg/no_results.json", termos_acessorios=expected_termos)

    df = jus.scraper("tjdft").cjsg(
        "dano moral",
        paginas=1,
        data_publicacao_inicio="2024-01-01",
        data_publicacao_fim="2024-03-31",
    )

    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize(("buscar_em", "inteiro_teor"), [("inteiro_teor", True), ("ementa", False)])
@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate
def test_cjsg_buscar_em_vai_ao_corpo_como_inteiro_teor(mocker, metodo, buscar_em, inteiro_teor):
    """``buscar_em="inteiro_teor"``/``"ementa"`` chega ao corpo como ``inteiroTeor`` ``True``/``False``."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/no_results.json", inteiro_teor=inteiro_teor)

    getattr(jus.scraper("tjdft"), metodo)("dano moral", paginas=1, buscar_em=buscar_em)

    assert len(responses.calls) == 1


@pytest.mark.parametrize("valor", ["inteiroTeor", "numero", "sim", True, False])
def test_cjsg_buscar_em_fora_do_portal_levanta_validation_error(valor):
    """O ``bool`` do antigo ``inteiro_teor`` também é recusado desde a 0.6.0."""
    with pytest.raises(ValidationError, match="buscar_em"):
        jus.scraper("tjdft").cjsg("dano moral", paginas=1, buscar_em=valor)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize(
    "nome_antigo",
    [
        "query",
        "termo",
        "quantidade_por_pagina",
        "inteiro_teor",
        "data_inicio",
        "data_fim",
        "data_julgamento_de",
        "data_julgamento_ate",
        "data_publicacao_de",
        "data_publicacao_ate",
    ],
)
def test_aliases_removidos_levantam_typeerror(metodo, nome_antigo):
    """Os aliases deprecados saíram na 0.6.0: o nome antigo levanta ``TypeError``.

    ``quantidade_por_pagina`` virou ``tamanho_pagina`` e ``inteiro_teor``,
    ``buscar_em`` (refs #211).
    """
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjdft"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJDFTScraper.{metodo}()",
    )


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
def test_filtro_so_nomeado_por_posicao_levanta_typeerror(metodo):
    """Desde a 0.6.0, ``sinonimos`` e os filtros depois dele só vão por nome."""
    posicionais = ("dano moral", 1, False)
    with pytest.raises(TypeError, match="positional argument"):
        getattr(jus.scraper("tjdft"), metodo)(*posicionais)
