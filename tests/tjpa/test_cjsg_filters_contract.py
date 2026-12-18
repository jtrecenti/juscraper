"""Filter-propagation contract for TJPA cjsg."""

import warnings

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjpa.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjpa.exceptions import FiltroDeDataIncompletoWarning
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
                relator="FULANO DE TAL",
                orgao_julgador_colegiado="1a Turma",
                classe="Apelacao",
                assunto="Dano moral",
                origem=["turmas recursais dos juizados especiais"],
                tipo=["acórdão"],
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
        origem=["turmas recursais dos juizados especiais"],
        tipo=["acórdão"],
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
        "origem": ["turmas recursais dos juizados especiais"],
        "tipo": ["acórdão"],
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


def _responder_vazio() -> None:
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjpa", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
    )


@responses.activate
def test_cjsg_tipo_e_origem_sem_acento_viram_os_do_catalogo(mocker):
    """O portal não reconhece o valor sem acento (0 resultados, 18/12/2026), que a docstring indicava como padrão."""
    mocker.patch("time.sleep")
    _responder_vazio()

    with pytest.warns(DeprecationWarning, match="com acento"):
        jus.scraper("tjpa").cjsg(
            "dano moral", paginas=1, tipo=["acordao", "decisao monocratica"],
            origem=["tribunal de justica do estado do para"],
        )

    corpo = corpo_json_enviado(responses.calls[0].request)
    assert corpo["tipo"] == ["acórdão", "decisão monocrática"]
    assert corpo["origem"] == ["tribunal de justiça do estado do pará"]


@responses.activate
def test_cjsg_tipo_e_origem_com_maiusculas_passam_sem_aviso(mocker):
    """O portal ignora maiúsculas; o valor vai como o catálogo o escreve, sem aviso."""
    mocker.patch("time.sleep")
    _responder_vazio()

    jus.scraper("tjpa").cjsg(
        "dano moral", paginas=1, tipo=["Decisão Monocrática"], origem=["Turmas Recursais dos Juizados Especiais"],
    )

    corpo = corpo_json_enviado(responses.calls[0].request)
    assert corpo["tipo"] == ["decisão monocrática"]
    assert corpo["origem"] == ["turmas recursais dos juizados especiais"]


@pytest.mark.parametrize(("campo", "valor"), [("tipo", ["sentença"]), ("origem", ["turmas recursais"])])
@responses.activate
def test_cjsg_tipo_e_origem_fora_do_catalogo_levantam(campo, valor):
    """Valor fora do catálogo dá 0 resultados sem erro no portal: levanta antes do pedido."""
    with pytest.raises(ValidationError, match="Valores aceitos"):
        jus.scraper("tjpa").cjsg("dano moral", paginas=1, **{campo: valor})

    assert not responses.calls


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate
def test_cjsg_so_monocraticas_julgadas_desde_2023_levanta(metodo):
    """No índice, as monocráticas desde 2022 têm julgamento em 01/01/1970: a busca volta vazia (18/12/2026)."""
    with pytest.raises(ValidationError, match="data_documento"):
        getattr(jus.scraper("tjpa"), metodo)(
            "dano moral", paginas=1, tipo=["decisão monocrática"], data_julgamento_inicio="01/03/2024",
            data_julgamento_fim="31/03/2024",
        )

    assert not responses.calls


@pytest.mark.parametrize("tipo", [None, ["acórdão", "decisão monocrática"], ["decisão monocrática"]])
@responses.activate
def test_cjsg_julgamento_com_monocraticas_avisa(mocker, tipo):
    """Com monocráticas no ``tipo``, o filtro de julgamento deixa de fora as que o índice guarda sem a data."""
    mocker.patch("time.sleep")
    _responder_vazio()
    filtros = {} if tipo is None else {"tipo": tipo}

    with pytest.warns(FiltroDeDataIncompletoWarning, match="monocráticas"):
        jus.scraper("tjpa").cjsg(
            "dano moral", paginas=1, data_julgamento_inicio="01/03/2018", data_julgamento_fim="31/03/2018", **filtros
        )


@responses.activate
def test_cjsg_julgamento_so_de_acordaos_nao_avisa(mocker):
    """Os acórdãos têm a data de julgamento no índice: o filtro não deixa nenhum de fora."""
    mocker.patch("time.sleep")
    _responder_vazio()

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        jus.scraper("tjpa").cjsg(
            "dano moral", paginas=1, tipo=["acórdão"], data_julgamento_inicio="01/03/2024",
            data_julgamento_fim="31/03/2024",
        )

    assert not [a for a in avisos if issubclass(a.category, FiltroDeDataIncompletoWarning)]


@responses.activate
def test_cjsg_filtro_de_publicacao_avisa(mocker):
    """A maior parte das decisões não tem data de publicação no índice, também nos acórdãos."""
    mocker.patch("time.sleep")
    _responder_vazio()

    with pytest.warns(FiltroDeDataIncompletoWarning, match="publicação"):
        jus.scraper("tjpa").cjsg(
            "dano moral", paginas=1, tipo=["acórdão"], data_publicacao_inicio="01/03/2024",
            data_publicacao_fim="31/03/2024",
        )
