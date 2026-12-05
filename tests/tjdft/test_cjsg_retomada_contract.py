"""Contrato da ``retomada=`` no cjsg do TJDFT: portal JSON do laço comum."""
import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from tests._helpers import corpo_json_enviado, load_sample
from tests._pyarrow import requer_pyarrow

pytestmark = requer_pyarrow

BASE = "https://jurisdf.tjdft.jus.br/api/v1/pesquisa"
PESQUISA = "enfiteuse"


def _payload(pagina: int) -> dict:
    return {
        "query": PESQUISA,
        "termosAcessorios": [],
        "pagina": pagina - 1,
        "tamanho": 10,
        "sinonimos": True,
        "espelho": True,
        "inteiroTeor": False,
        "retornaInteiroTeor": False,
        "retornaTotalizacao": True,
    }


def _add_page(pagina: int, *, falha: bool = False) -> None:
    kwargs = {"status": 404} if falha else {"body": load_sample("tjdft", f"cjsg/todas_paginas_page_{pagina:02d}.json")}
    responses.add(
        responses.POST,
        BASE,
        content_type="application/json",
        match=[json_params_matcher(_payload(pagina))],
        **kwargs,
    )


@responses.activate
def test_retomada_continua_sem_repetir_paginas(mocker, tmp_path):
    """A falha na página 2 guarda a 1; a retomada pede a 1 (total) e a 2; igual à coleta sem retomada."""
    mocker.patch("time.sleep")
    _add_page(1)
    _add_page(2)
    sem_retomada = jus.scraper("tjdft").cjsg(PESQUISA)
    responses.reset()

    _add_page(1)
    _add_page(2, falha=True)
    pasta = tmp_path / "tjdft"
    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("tjdft").cjsg(PESQUISA, retomada=pasta)
    assert len(erro.value.resultado) == 10
    assert "mesma retomada=" in str(erro.value)
    responses.reset()

    _add_page(1)
    _add_page(2)
    df = jus.scraper("tjdft").cjsg(PESQUISA, retomada=pasta)

    assert [corpo_json_enviado(call.request)["pagina"] for call in responses.calls] == [0, 1]
    pd.testing.assert_frame_equal(df, sem_retomada)


@responses.activate
def test_coleta_completa_nao_requisita(mocker, tmp_path):
    mocker.patch("time.sleep")
    _add_page(1)
    _add_page(2)
    tjdft = jus.scraper("tjdft")
    primeira = tjdft.cjsg(PESQUISA, retomada=tmp_path)
    responses.reset()

    segunda = tjdft.cjsg(PESQUISA, retomada=tmp_path)

    assert not responses.calls
    pd.testing.assert_frame_equal(primeira, segunda)
    assert tjdft.cjsg_download(PESQUISA, retomada=tmp_path) == str(tmp_path)
    pd.testing.assert_frame_equal(tjdft.cjsg_parse(str(tmp_path)), primeira)


@responses.activate
def test_outros_parametros_na_mesma_pasta_levantam_antes_de_requisitar(mocker, tmp_path):
    mocker.patch("time.sleep")
    _add_page(1)
    _add_page(2)
    jus.scraper("tjdft").cjsg(PESQUISA, retomada=tmp_path)
    responses.reset()

    with pytest.raises(ValueError, match="tamanho_pagina"):
        jus.scraper("tjdft").cjsg(PESQUISA, retomada=tmp_path, tamanho_pagina=20)
    assert not responses.calls
