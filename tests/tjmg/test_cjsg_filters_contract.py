"""Filter-propagation contract for TJMG cjsg.

TJMG's ``cjsg`` accepts ``pesquisar_por`` (``"ementa"`` | ``"acordao"``),
``order_by`` (``0``/``1``/``2``), ``tamanho_pagina``, and the two
date ranges (``data_julgamento_inicio/fim``,
``data_publicacao_inicio/fim``). These ride into the GET on
``pesquisaPalavrasEspelhoAcordao.do`` as query params.

Os aliases deprecados (``query``/``termo``, ``data_inicio``/``data_fim`` e
``linhas_por_pagina``) saíram na 0.6.0 e levantam ``TypeError``.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from tests._helpers import assert_unknown_kwarg_raises, load_sample_bytes, query_param_subset_matcher
from tests.tjmg._helpers import SEARCH_URL, add_captcha, add_dwr, add_form

_SAMPLES_DIR = Path(__file__).parent / "samples" / "cjsg"
pytestmark = pytest.mark.skipif(
    not (_SAMPLES_DIR / "form_acordao.html").exists(),
    reason=(
        "TJMG samples ainda não capturados — rode "
        "`uv pip install -e \".[tjmg]\" && python -m tests.fixtures.capture.tjmg` "
        "para popular tests/tjmg/samples/cjsg/."
    ),
)


def _add_search(expected_query_subset: dict[str, str]):
    responses.add(
        responses.GET,
        SEARCH_URL,
        body=load_sample_bytes("tjmg", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=ISO-8859-1",
        match=[query_param_subset_matcher(expected_query_subset)],
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_all_filters_land_in_request(mock_txtcaptcha, mocker):
    """All public filters propagate to the query string of the search GET."""
    mocker.patch("time.sleep")
    add_form()
    add_captcha()
    add_dwr()
    _add_search({
        "palavras": "dano moral",
        "numeroRegistro": "1",
        "pesquisarPor": "acordao",
        "orderByData": "1",
        "linhasPorPagina": "20",
        "dataJulgamentoInicial": "01/01/2024",
        "dataJulgamentoFinal": "31/03/2024",
        "dataPublicacaoInicial": "02/01/2024",
        "dataPublicacaoFinal": "01/04/2024",
    })

    df = jus.scraper("tjmg").cjsg(
        "dano moral",
        paginas=1,
        pesquisar_por="acordao",
        order_by=1,
        tamanho_pagina=20,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
        data_publicacao_inicio="02/01/2024",
        data_publicacao_fim="01/04/2024",
    )

    assert isinstance(df, pd.DataFrame)
    assert df.empty


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJMG` raise ``TypeError`` (refs #84, #93, #165, #183)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjmg").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


def test_cjsg_download_unknown_kwarg_raises():
    """``cjsg_download`` rejects unknown kwargs at the lower-level entry point
    too — guards against silent drop when the caller skips :meth:`cjsg` (refs #183)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjmg").cjsg_download,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize(
    "nome_antigo",
    [
        "query",
        "termo",
        "linhas_por_pagina",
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

    ``linhas_por_pagina`` virou ``tamanho_pagina`` (refs #211).
    """
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjmg"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJMGScraper.{metodo}()",
    )
