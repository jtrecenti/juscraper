"""Filter-propagation contract for TJPA cjsg."""

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjpa.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjpa.exceptions import FiltroDeDataIncompletoWarning
from juscraper.courts.tjpa.schemas import ORIGENS, TIPOS, InputCJSGTJPA, _catalogo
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
                tipo=["acórdão"],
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
        tipo=["acórdão"],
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
        "tipo": ["acórdão"],
        "page": 0,
        "size": 100,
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
    """Datas de julgamento e publicacao em ``DD/MM/YYYY`` chegam coercidas em ISO ao BFF.

    Cobre o caminho end-to-end de ``apply_input_pipeline_search`` lendo
    ``BACKEND_DATE_FORMAT='%Y-%m-%d'`` declarado em :class:`InputCJSGTJPA`
    e convertendo ambos os intervalos via ``coerce_brazilian_date``. Se o
    schema esquecer de declarar o ``BACKEND_DATE_FORMAT``, a data chega em
    ``DD/MM/YYYY`` ao ``build_cjsg_payload``, que nao a le como ISO, e o
    teste falha (refs #182, #173, #167).
    """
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


def _responder_vazio() -> None:
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjpa", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
    )


@pytest.mark.parametrize(
    ("campo", "valor", "com_acento"),
    [
        ("tipo", ["acordao"], "acórdão"),
        ("tipo", "decisao monocratica", "decisão monocrática"),
        ("origem", ["tribunal de justica do estado do para"], "tribunal de justiça do estado do pará"),
    ],
)
@responses.activate
def test_cjsg_tipo_e_origem_sem_acento_vao_com_o_valor_do_catalogo(mocker, campo, valor, com_acento):
    """O portal não reconhece o valor sem acento (0 resultados, 18/12/2026): ele vai como o catálogo o escreve."""
    mocker.patch("time.sleep")
    _responder_vazio()

    jus.scraper("tjpa").cjsg("dano moral", paginas=1, **{campo: valor})

    assert corpo_json_enviado(responses.calls[0].request)[campo] == [com_acento]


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
    """Valor fora do catálogo dá 0 resultados sem erro no portal: levanta antes do pedido, com os mais parecidos."""
    with pytest.raises(ValidationError, match=f"TJPA cjsg: {campo} '{valor[0]}' não está no catálogo do portal"):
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


@pytest.mark.parametrize(
    ("filtros", "trecho"),
    [
        ({"data_julgamento_inicio": "2018-03-01"}, "monocráticas"),
        ({"tipo": ["acórdão", "decisão monocrática"], "data_julgamento_fim": "2018-03-31"}, "monocráticas"),
        ({"tipo": ["decisão monocrática"], "data_julgamento_inicio": "2022-12-31"}, "monocráticas"),
        ({"tipo": ["acórdão"], "data_publicacao_inicio": "2024-03-01"}, "publicação"),
    ],
)
def test_filtro_de_data_que_deixa_decisoes_de_fora_avisa(filtros, trecho):
    """O filtro de julgamento deixa de fora as monocráticas sem a data no índice; o de publicação, a maior parte."""
    with pytest.warns(FiltroDeDataIncompletoWarning, match=trecho):
        InputCJSGTJPA(pesquisa="dano moral", **filtros)


def test_filtro_de_julgamento_so_de_acordaos_nao_avisa(recwarn):
    """Os acórdãos têm a data de julgamento no índice: o filtro não deixa nenhum de fora."""
    InputCJSGTJPA(pesquisa="dano moral", tipo=["acórdão"], data_julgamento_inicio="2024-03-01")

    assert not [aviso for aviso in recwarn.list if issubclass(aviso.category, FiltroDeDataIncompletoWarning)]


@pytest.mark.parametrize("campo", ["origem", "tipo"])
def test_origem_e_tipo_vazios_viram_none(campo):
    assert getattr(InputCJSGTJPA.model_validate({"pesquisa": "dano moral", campo: []}), campo) is None


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("origem", ["2º grau", " "]),
        ("origem", ["2º grau", None]),
        ("tipo", ["acórdão", " "]),
        ("tipo", ["acórdão", None]),
    ],
)
def test_origem_e_tipo_recusam_item_vazio(campo, valor):
    with pytest.raises(ValidationError, match=f"{campo} não aceita item vazio"):
        InputCJSGTJPA(pesquisa="dano moral", **{campo: valor})


@pytest.mark.parametrize(("campo", "valores", "digitado", "do_catalogo"), [
    ("tipo", TIPOS, "ACORDAO", "acórdão"),
    ("origem", ORIGENS, "Turmas Recursais dos Juizados Especiais", "turmas recursais dos juizados especiais"),
])
def test_catalogo_leva_o_nome_ao_valor_e_recusa_o_de_fora(campo, valores, digitado, do_catalogo):
    """O catálogo leva o nome ao valor do portal e recusa o de fora dele com o tribunal, o campo e a dica.

    Montado na hora: o ``CATALOGOS`` do módulo é montado na importação, que o teste de mutação não confere.
    """
    catalogo = _catalogo(campo, valores)

    assert catalogo.valores([digitado]) == [do_catalogo]
    with pytest.raises(ValueError, match=f"^TJPA cjsg: {campo} 'xyz' não está no catálogo do portal") as erro:
        catalogo.valores(["xyz"])
    assert str(erro.value).endswith(" O portal devolve 0 resultados, sem erro, para valor fora dele.")
