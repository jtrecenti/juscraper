"""Filter-propagation contract for TJPA cjsg."""

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjpa.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjpa.schemas import InputCJSGTJPA
from tests._helpers import ALIASES_REMOVIDOS, assert_unknown_kwarg_raises, corpo_json_enviado, load_sample


@responses.activate
def test_cjsg_all_filters_land_in_json_body(mocker):
    """Every public filter must reach the BFF POST payload via ``build_cjsg_payload``."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjpa", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(build_cjsg_payload(
            InputCJSGTJPA(
                pesquisa="dano moral",
                relator="FULANO DE TAL",
                orgao_julgador_colegiado="1a Turma",
                classe="Apelacao",
                assunto="Dano moral",
                origem=["tribunal de justica"],
                tipo=["acordao"],
                data_julgamento_inicio="2024-01-01",
                data_julgamento_fim="2024-03-31",
                data_publicacao_inicio="2024-02-01",
                data_publicacao_fim="2024-04-30",
                sort_by="datapublicacao",
                sort_order="asc",
                query_type="anywords",
                buscar_em="inteiro_teor",
            ),
            pagina_0based=0,
        ))],
    )

    df = jus.scraper("tjpa").cjsg(
        "dano moral",
        paginas=1,
        relator="FULANO DE TAL",
        orgao_julgador_colegiado="1a Turma",
        classe="Apelacao",
        assunto="Dano moral",
        origem=["tribunal de justica"],
        tipo=["acordao"],
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
        data_publicacao_inicio="2024-02-01",
        data_publicacao_fim="2024-04-30",
        sort_by="datapublicacao",
        sort_order="asc",
        query_type="anywords",
        buscar_em="inteiro_teor",
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de campo do BFF ficam pinados aqui.
    assert corpo_json_enviado(responses.calls[0].request) == {
        "query": "dano moral",
        "queryType": "anywords",
        "queryScope": "inteiroTeor",
        "origem": ["tribunal de justica"],
        "tipo": ["acordao"],
        "page": 0,
        "size": 25,
        "sortBy": "datapublicacao",
        "sortOrder": "asc",
        "relator": "FULANO DE TAL",
        "orgaoJulgadorColegiado": "1a Turma",
        "classe": "Apelacao",
        "assunto": "Dano moral",
        "dataJulgamentoInicio": "2024-01-01",
        "dataJulgamentoFim": "2024-03-31",
        "dataPublicacaoInicio": "2024-02-01",
        "dataPublicacaoFim": "2024-04-30",
    }


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJPA` raise ``TypeError`` with
    the field and the public method name, although the pipeline runs in
    ``cjsg_download`` (refs #84, #93, #183, #263)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjpa").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
        rotulo="TJPAScraper.cjsg()",
    )


def test_cjsg_download_unknown_kwarg_raises():
    """``cjsg_download`` rejects unknown kwargs at the lower-level entry point
    too — guards against silent drop when the caller skips :meth:`cjsg` (refs #183)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjpa").cjsg_download,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


@responses.activate
def test_cjsg_datas_aceitam_formato_brasileiro(mocker):
    """Datas de julgamento e publicacao em ``DD/MM/YYYY`` chegam coercidas
    em ISO ao BFF.

    Cobre o caminho end-to-end de ``apply_input_pipeline_search`` lendo
    ``BACKEND_DATE_FORMAT='%Y-%m-%d'`` declarado em :class:`InputCJSGTJPA`
    e convertendo ambos os intervalos via ``coerce_brazilian_date``. Se o
    schema esquecer de declarar o ``BACKEND_DATE_FORMAT``, a data chega em
    ``DD/MM/YYYY`` ao ``build_cjsg_payload``, que nao a le como ISO, e o
    teste falha (refs #182, #173, #167)."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjpa", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(build_cjsg_payload(
            InputCJSGTJPA(
                pesquisa="dano moral",
                data_julgamento_inicio="2024-01-01",
                data_julgamento_fim="2024-03-31",
                data_publicacao_inicio="2024-02-01",
                data_publicacao_fim="2024-04-30",
            ),
            pagina_0based=0,
        ))],
    )

    df = jus.scraper("tjpa").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
        data_publicacao_inicio="01/02/2024",
        data_publicacao_fim="30/04/2024",
    )

    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize(("buscar_em", "query_scope"), [("ementa", "ementa"), ("inteiro_teor", "inteiroTeor")])
@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate
def test_cjsg_buscar_em_vai_ao_corpo_como_query_scope(mocker, metodo, buscar_em, query_scope):
    """``buscar_em`` chega ao corpo como o ``queryScope`` do front do portal."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjpa", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(
            build_cjsg_payload(InputCJSGTJPA(pesquisa="dano moral", buscar_em=buscar_em), pagina_0based=0)
        )],
    )

    getattr(jus.scraper("tjpa"), metodo)("dano moral", paginas=1, buscar_em=buscar_em)

    assert corpo_json_enviado(responses.calls[0].request)["queryScope"] == query_scope


@pytest.mark.parametrize("valor", ["I", "numero", "inteiroTeor", "inteiroteor"])
def test_cjsg_buscar_em_fora_do_portal_levanta_validation_error(valor):
    """Os valores do antigo ``query_scope`` (``"inteiroTeor"``) também são recusados desde a 0.7.0."""
    with pytest.raises(ValidationError, match="buscar_em"):
        jus.scraper("tjpa").cjsg("dano moral", paginas=1, buscar_em=valor)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
def test_aliases_removidos_levantam_typeerror(metodo):
    """Os aliases deprecados saíram na 0.7.0: os nomes antigos levantam ``TypeError``.

    ``query_scope`` virou ``buscar_em``.
    """
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjpa"), metodo),
        [*ALIASES_REMOVIDOS, "query_scope"],
        "dano moral",
        paginas=1,
        rotulo=f"TJPAScraper.{metodo}()",
    )
