"""Filter-propagation contract for TJPA cjsg."""

import pandas as pd
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjpa.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjpa.schemas import InputCJSGTJPA
from tests._helpers import corpo_json_enviado, load_sample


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
                relator="LUANA DE NAZARETH AMARAL HENRIQUES SANTALICES",
                orgao_julgador_colegiado="2ª Turma de Direito Privado",
                classe="APELAÇÃO CÍVEL",
                assunto="Perdas e Danos",
                origem=["turmas recursais dos juizados especiais"],
                tipo=["decisão monocrática"],
                data_julgamento_inicio="2024-01-01",
                data_julgamento_fim="2024-03-31",
                data_publicacao_inicio="2024-02-01",
                data_publicacao_fim="2024-04-30",
                sort_by="datapublicacao",
                sort_order="asc",
            ),
            pagina_0based=0,
        ))],
    )

    df = jus.scraper("tjpa").cjsg(
        "dano moral",
        paginas=1,
        relator="LUANA DE NAZARETH AMARAL HENRIQUES SANTALICES",
        orgao_julgador_colegiado="2ª Turma de Direito Privado",
        classe="APELAÇÃO CÍVEL",
        assunto="Perdas e Danos",
        origem=["turmas recursais dos juizados especiais"],
        tipo=["decisão monocrática"],
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
        data_publicacao_inicio="2024-02-01",
        data_publicacao_fim="2024-04-30",
        sort_by="datapublicacao",
        sort_order="asc",
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de campo do BFF ficam pinados aqui.
    assert corpo_json_enviado(responses.calls[0].request) == {
        "query": "dano moral",
        # O servidor ignora os dois; vão com os valores padrão do front.
        "queryType": "free",
        "queryScope": "ementa",
        "origem": ["turmas recursais dos juizados especiais"],
        "tipo": ["decisão monocrática"],
        "page": 0,
        "size": 25,
        "sortBy": "datapublicacao",
        "sortOrder": "asc",
        "relator": "LUANA DE NAZARETH AMARAL HENRIQUES SANTALICES",
        "orgaoJulgadorColegiado": "2ª Turma de Direito Privado",
        "classe": "APELAÇÃO CÍVEL",
        "assunto": "Perdas e Danos",
        "dataJulgamentoInicio": "2024-01-01",
        "dataJulgamentoFim": "2024-03-31",
        "dataPublicacaoInicio": "2024-02-01",
        "dataPublicacaoFim": "2024-04-30",
    }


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
