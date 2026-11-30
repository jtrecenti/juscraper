"""Filter-propagation contract for TJPR cjsg.

TJPR's ``cjsg`` exposes ``data_julgamento_inicio/fim`` and
``data_publicacao_inicio/fim``. The aliases removed in 0.6.0 (``query``,
``termo``, ``data_inicio``/``data_fim`` and ``*_de``/``*_ate``) raise
``TypeError``.
"""
from datetime import date, datetime, timezone

import pandas as pd
import pytest
import responses
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.courts.tjpr.download import build_cjsg_form_body
from tests._helpers import assert_unknown_kwarg_raises, corpo_form_enviado, load_sample, query_param_subset_matcher
from tests.tjpr._helpers import SEARCH_URL, add_home


def _add_search(pesquisa: str, page: int = 1, **filtros: str) -> None:
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample("tjpr", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[
            query_param_subset_matcher({"actionType": "pesquisar"}),
            urlencoded_params_matcher(
                build_cjsg_form_body(pesquisa, page=page, **filtros),
                allow_blank=True,
            ),
        ],
    )


@responses.activate
def test_cjsg_all_filters_land_in_body(mocker):
    """Every TJPR public filter must reach the form body."""
    mocker.patch("time.sleep")
    add_home()
    _add_search(
        "dano moral",
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
        data_publicacao_inicio="02/01/2024",
        data_publicacao_fim="01/04/2024",
    )

    df = jus.scraper("tjpr").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
        data_publicacao_inicio="02/01/2024",
        data_publicacao_fim="01/04/2024",
    )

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
    _add_search(
        "dano moral",
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
        data_publicacao_inicio="02/01/2024",
        data_publicacao_fim="01/04/2024",
    )

    getattr(jus.scraper("tjpr"), metodo)(
        "dano moral",
        paginas=1,
        data_julgamento_inicio=date(2024, 1, 1),
        data_julgamento_fim=datetime(2024, 3, 31, 15, 30, tzinfo=timezone.utc),
        data_publicacao_inicio=date(2024, 1, 2),
        data_publicacao_fim=datetime(2024, 4, 1, tzinfo=timezone.utc),
    )

    assert sum(c.request.method == "POST" for c in responses.calls) == 1


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJPR` raise ``TypeError`` with
    the field name, instead of being silently dropped (refs #84, #93, #165)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjpr").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


def test_cjsg_download_unknown_kwarg_raises():
    """``cjsg_download`` rejects unknown kwargs at the lower-level entry point
    too — guards against silent drop when the caller skips :meth:`cjsg` (refs #183)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjpr").cjsg_download,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


_ALIASES_REMOVIDOS = (
    "query",
    "termo",
    "data_inicio",
    "data_fim",
    "data_julgamento_de",
    "data_julgamento_ate",
    "data_publicacao_de",
    "data_publicacao_ate",
)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize("nome_antigo", _ALIASES_REMOVIDOS)
def test_aliases_removidos_levantam_typeerror(metodo, nome_antigo):
    """Os aliases deprecados saíram na 0.6.0: o nome antigo chega ao schema e levanta ``TypeError``.

    O ``cjsg`` confere ``pesquisa`` antes de delegar (o ``cjsg_parse`` precisa
    do termo); nenhum nome antigo pode ser descartado nesse caminho.
    """
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjpr"), metodo),
        nome_antigo,
        "dano moral",
        valor="01/01/2024",
        paginas=1,
        rotulo=f"TJPRScraper.{metodo}()",
    )
