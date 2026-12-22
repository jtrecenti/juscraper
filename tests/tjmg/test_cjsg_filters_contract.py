"""Filter-propagation contract for TJMG cjsg.

TJMG's ``cjsg`` accepts ``pesquisar_por`` (``"ementa"`` | ``"acordao"``),
``order_by`` (``0``/``1``/``2``), ``tamanho_pagina``, and the two
date ranges (``data_julgamento_inicio/fim``,
``data_publicacao_inicio/fim``). These ride into the GET on
``pesquisaPalavrasEspelhoAcordao.do`` as query params.

Os aliases deprecados (``query``/``termo``, ``data_inicio``/``data_fim`` e
``linhas_por_pagina``) saíram na 0.7.0 e levantam ``TypeError``.
"""
from __future__ import annotations

import pandas as pd
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from tests.tjmg._helpers import add_busca, add_sessao


@responses.activate(registry=OrderedRegistry)
def test_cjsg_all_filters_land_in_request(txtcaptcha_falso, mocker):
    """All public filters propagate to the query string of the search GET."""
    mocker.patch("time.sleep")
    add_sessao()
    add_busca("no_results.html", {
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
