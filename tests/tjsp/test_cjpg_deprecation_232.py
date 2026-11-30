"""Filtros ``classe``/``assunto``/``vara`` do cjpg do eSAJ (refs #232).

Garante que:

1. Os plurais ``classes``/``assuntos``/``varas``, deprecados desde o #232,
   saíram na 0.6.0: levantam ``TypeError`` em todos os caminhos do cjpg
   (janela única, ``count_only``, auto-chunk e ``cjpg_download`` direto).
2. O body final do GET é idêntico independente do tipo (int/str/list).
"""
from __future__ import annotations

import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from tests._helpers import assert_unknown_kwarg_raises, load_sample_bytes
from tests.fixtures.capture._util import make_tjsp_cjpg_params

BASE = "https://esaj.tjsp.jus.br/cjpg"

_JANELA_LONGA = {"data_julgamento_inicio": "01/01/2022", "data_julgamento_fim": "31/12/2024"}


@pytest.mark.parametrize("tribunal", ["tjsp", "tjms"])
@pytest.mark.parametrize("plural", ["classes", "assuntos", "varas"])
@pytest.mark.parametrize(
    "caminho",
    [
        ("cjpg", "cjpg()", {"paginas": 1}),
        ("cjpg", "cjpg(count_only=True)", {"count_only": True}),
        ("cjpg", "cjpg()", _JANELA_LONGA),
        ("cjpg_download", "cjpg_download()", {"paginas": 1}),
    ],
    ids=["janela_unica", "count_only", "auto_chunk", "cjpg_download"],
)
@responses.activate  # sem stub: uma requisição falharia com ConnectionError, não TypeError
def test_plurais_removidos_levantam_typeerror(tmp_path, tribunal, plural, caminho):
    """O plural chega ao schema e levanta ``TypeError`` antes de qualquer requisição."""
    metodo, rotulo, extras = caminho
    scraper = jus.scraper(tribunal, download_path=str(tmp_path))
    assert_unknown_kwarg_raises(
        getattr(scraper, metodo),
        plural,
        "dano",
        valor="12728",
        rotulo=f"{type(scraper).__name__}.{rotulo}",
        **extras,
    )


# --- Body parity: int / str / list / plural-alias geram o mesmo POST --------


def _expected_params(**overrides):
    base = make_tjsp_cjpg_params(
        pesquisa="dano moral",
        id_processo="",
        classes=["12728", "5885"],
        assuntos=None,
        varas=None,
        data_inicio="",
        data_fim="",
    )
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not None}


@responses.activate
def test_body_parity_classe_lista_vs_csv_string(tmp_path, mocker):
    """``classe=[12728, 5885]`` deve produzir o mesmo POST que ``classe='12728,5885'``."""
    mocker.patch("time.sleep")
    expected = _expected_params()
    responses.add(
        responses.GET,
        f"{BASE}/pesquisar.do",
        body=load_sample_bytes("tjsp", "cjpg/no_results.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(expected)],
    )
    jus.scraper("tjsp", download_path=str(tmp_path)).cjpg(
        "dano moral", paginas=1, classe=[12728, 5885]
    )


@responses.activate
def test_body_parity_classe_int_unico(tmp_path, mocker):
    """``classe=12728`` (int) deve produzir o mesmo POST que ``classe='12728'``."""
    mocker.patch("time.sleep")
    expected = _expected_params(**{"classeTreeSelection.values": "12728"})
    responses.add(
        responses.GET,
        f"{BASE}/pesquisar.do",
        body=load_sample_bytes("tjsp", "cjpg/no_results.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(expected)],
    )
    jus.scraper("tjsp", download_path=str(tmp_path)).cjpg(
        "dano moral", paginas=1, classe=12728
    )
