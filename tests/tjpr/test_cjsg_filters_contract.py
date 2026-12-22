"""Filter-propagation contract for TJPR cjsg.

TJPR's ``cjsg`` exposes ``data_julgamento_inicio/fim`` and
``data_publicacao_inicio/fim``. The aliases removed in 0.7.0 (``query``,
``termo``, ``data_inicio``/``data_fim`` and ``*_de``/``*_ate``) raise
``TypeError``.
"""
from datetime import date, datetime, timezone
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from tests._helpers import corpo_form_enviado
from tests.tjpr._helpers import add_home, add_search_page

_DATAS: dict[str, Any] = {
    "data_julgamento_inicio": "01/01/2024",
    "data_julgamento_fim": "31/03/2024",
    "data_publicacao_inicio": "02/01/2024",
    "data_publicacao_fim": "01/04/2024",
}


@responses.activate
def test_cjsg_all_filters_land_in_body(mocker):
    """Every TJPR public filter must reach the form body."""
    mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/no_results.html", **_DATAS)

    df = jus.scraper("tjpr").cjsg("dano moral", paginas=1, **_DATAS)

    assert isinstance(df, pd.DataFrame)
    assert df.empty
    # O matcher deriva do builder; os nomes de campo do formulário ficam pinados aqui.
    busca = next(c for c in responses.calls if c.request.method == "POST")
    assert corpo_form_enviado(busca.request) == {
        "usuarioCienteSegredoJustica": "false",
        "segredoJustica": "pesquisar com",
        "id": "",
        "chave": "",
        "dataJulgamentoInicio": "01/01/2024",
        "dataJulgamentoFim": "31/03/2024",
        "dataPublicacaoInicio": "02/01/2024",
        "dataPublicacaoFim": "01/04/2024",
        "processo": "",
        "acordao": "",
        "idComarca": "",
        "idRelator": "",
        "idOrgaoJulgador": "",
        "idClasseProcessual": "",
        "idAssunto": "",
        "pageVoltar": "0",
        "idLocalPesquisa": "1",
        "ambito": "-1",
        "descricaoAssunto": "",
        "descricaoClasseProcessual": "",
        "nomeComarca": "",
        "nomeOrgaoJulgador": "",
        "nomeRelator": "",
        "idTipoDecisaoAcordao": "",
        "idTipoDecisaoMonocratica": "",
        "idTipoDecisaoDuvidaCompetencia": "",
        "criterioPesquisa": "dano moral",
        "pesquisaLivre": "",
        "pageSize": "50",
        "pageNumber": "1",
        "sortColumn": "processo_sDataJulgamento",
        "sortOrder": "DESC",
        "page": "0",
        "iniciar": "Pesquisar",
    }


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate
def test_cjsg_date_e_datetime_geram_o_mesmo_body_que_a_string(mocker, metodo):
    """``date`` e ``datetime`` chegam ao formulário como a string ``DD/MM/AAAA`` equivalente."""
    mocker.patch("time.sleep")
    add_home()
    add_search_page("dano moral", 1, "cjsg/no_results.html", **_DATAS)

    getattr(jus.scraper("tjpr"), metodo)(
        "dano moral",
        paginas=1,
        data_julgamento_inicio=date(2024, 1, 1),
        data_julgamento_fim=datetime(2024, 3, 31, 15, 30, tzinfo=timezone.utc),
        data_publicacao_inicio=date(2024, 1, 2),
        data_publicacao_fim=datetime(2024, 4, 1, tzinfo=timezone.utc),
    )

    assert sum(c.request.method == "POST" for c in responses.calls) == 1
