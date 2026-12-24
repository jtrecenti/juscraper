"""Filter-propagation contract for TJPA cjsg."""
import json

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjpa.download import BASE_URL, FILTROS_URL, build_cjsg_payload
from juscraper.courts.tjpa.exceptions import FiltroDeDataIncompletoWarning
from juscraper.courts.tjpa.schemas import ORIGENS, TIPOS, InputCJSGTJPA, _catalogo
from tests._helpers import corpo_json_enviado, load_sample


def _add_catalogo(body: str | None = None) -> None:
    """O catálogo de filtros do portal, que ``relator``, ``orgao_julgador_colegiado`` e ``classe`` conferem."""
    responses.add(
        responses.GET,
        FILTROS_URL,
        body=body if body is not None else load_sample("tjpa", "cjsg/filtros.json"),
        status=200,
        content_type="application/json",
    )


def _pedidos_do_catalogo() -> int:
    return sum(chamada.request.url == FILTROS_URL for chamada in responses.calls)


@responses.activate
def test_cjsg_all_filters_land_in_json_body(mocker):
    """Every public filter must reach the BFF POST payload via ``build_cjsg_payload``."""
    mocker.patch("time.sleep")
    _add_catalogo()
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
                classe="agravo de instrumento",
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
        relator="Luana de Nazareth Amaral Henriques Santalices",
        orgao_julgador_colegiado="2a turma de direito privado",
        classe="Agravo de Instrumento",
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
    assert corpo_json_enviado(responses.calls[1].request) == {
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
        "classe": "agravo de instrumento",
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


#: O filtro do órgão e o campo dele no corpo da busca.
_ORGAO = "orgao_julgador_colegiado"
_NO_CORPO = {"relator": "relator", _ORGAO: "orgaoJulgadorColegiado", "classe": "classe"}


@pytest.mark.parametrize(
    ("campo", "digitado", "do_catalogo"),
    [
        ("relator", "ezilda pastana mutran", "EZILDA PASTANA MUTRAN"),
        ("relator", "usuario do sistema", "Usuário do sistema"),
        (_ORGAO, "1a Turma de Direito Publico", "1ª Turma de Direito Público"),
        ("classe", "Ação Rescisória", "ação rescisória"),
        # Escrito exatamente como uma das opções de mesma chave, o valor vai como foi escrito.
        ("relator", "EVA DO AMARAL COELHO ", "EVA DO AMARAL COELHO "),
        (_ORGAO, "3ª Turma de Direito Penal", "3ª Turma de Direito Penal"),
        ("classe", "apelacao civel", "apelacao civel"),
    ],
)
@responses.activate
def test_nome_vai_como_o_catalogo_o_escreve(mocker, campo, digitado, do_catalogo):
    """A busca compara o valor exato do catálogo: outra caixa, outro acento ou outro espaço davam 0 (24/12/2026)."""
    mocker.patch("time.sleep")
    _add_catalogo()
    _responder_vazio()

    jus.scraper("tjpa").cjsg("dano moral", paginas=1, **{campo: digitado})

    assert corpo_json_enviado(responses.calls[1].request)[_NO_CORPO[campo]] == do_catalogo


@pytest.mark.parametrize(
    ("campo", "digitado", "parecido"),
    [
        ("relator", "ezilda pastana", "EZILDA PASTANA MUTRAN"),
        (_ORGAO, "1ª Turma de Direito Privad", "1ª Turma de Direito Privado"),
        ("classe", "198 - apelação cível", "apelação cível"),
    ],
)
@responses.activate
def test_nome_fora_do_catalogo_levanta_antes_da_busca_com_os_parecidos(mocker, campo, digitado, parecido):
    """O valor fora do catálogo dava 0 resultados sem erro (24/12/2026); levanta antes da busca."""
    mocker.patch("time.sleep")
    _add_catalogo()

    with pytest.raises(ValueError, match=f"^TJPA cjsg: {campo} '{digitado}' não está na lista de") as erro:
        jus.scraper("tjpa").cjsg("dano moral", paginas=1, **{campo: digitado})

    assert parecido in str(erro.value)
    assert "sem erro, para valor fora dela. A lista é a lida na primeira busca" in str(erro.value)
    assert len(responses.calls) == 1  # só o catálogo: a busca não sai


@pytest.mark.parametrize(
    ("campo", "digitado", "opcoes"),
    [
        ("relator", "eva do amaral coelho", ["EVA DO AMARAL COELHO", "EVA DO AMARAL COELHO "]),
        (_ORGAO, "3ª turma de direito penal", ["3ª TURMA DE DIREITO PENAL", "3ª Turma de Direito Penal"]),
        ("classe", "Apelação Cível", ["apelacao civel", "apelação cível"]),
    ],
)
@responses.activate
def test_nome_de_duas_opcoes_do_catalogo_levanta_com_elas(mocker, campo, digitado, opcoes):
    """O catálogo escreve o mesmo nome de dois jeitos, e cada um traz outras decisões: a busca aceita um só."""
    mocker.patch("time.sleep")
    _add_catalogo()

    with pytest.raises(ValueError, match="casa com mais de uma opção") as erro:
        jus.scraper("tjpa").cjsg("dano moral", paginas=1, **{campo: digitado})

    assert str(opcoes) in str(erro.value)
    assert len(responses.calls) == 1


@responses.activate
def test_assunto_vai_como_foi_escrito_sem_ler_o_catalogo(mocker):
    """O catálogo traz só os 250 primeiros assuntos, e o portal filtra pelos de fora dele (24/12/2026)."""
    mocker.patch("time.sleep")
    _responder_vazio()

    jus.scraper("tjpa").cjsg("dano moral", paginas=1, assunto="Indenização por Dano Moral")

    assert len(responses.calls) == 1
    assert corpo_json_enviado(responses.calls[0].request)["assunto"] == "Indenização por Dano Moral"


@responses.activate
def test_catalogo_e_lido_uma_vez_por_instancia(mocker):
    """Duas buscas na mesma instância, com filtros diferentes, pedem o catálogo uma vez; outra instância, de novo."""
    mocker.patch("time.sleep")
    # Uma resposta do catálogo para cada pedido: o ``responses`` gasta a que casa junto com a da busca.
    _add_catalogo()
    _add_catalogo()
    _responder_vazio()
    tjpa = jus.scraper("tjpa")

    tjpa.cjsg("dano moral", paginas=1, relator="ezilda pastana mutran", classe="ação rescisória")
    assert _pedidos_do_catalogo() == 1
    tjpa.cjsg("dano material", paginas=1, relator="EZILDA PASTANA MUTRAN")
    assert _pedidos_do_catalogo() == 1

    jus.scraper("tjpa").cjsg("dano moral", paginas=1, relator="ezilda pastana mutran")
    assert _pedidos_do_catalogo() == 2


@responses.activate
def test_retomada_completa_nao_pede_o_catalogo(mocker, tmp_path):
    """A pasta completa volta sem pedido nenhum, também numa instância que ainda não leu o catálogo."""
    mocker.patch("time.sleep")
    _add_catalogo()
    _responder_vazio()
    filtros = {"paginas": 1, "relator": "ezilda pastana mutran", "retomada": tmp_path / "coleta"}
    primeira = jus.scraper("tjpa").cjsg("dano moral", **filtros)
    feitas = len(responses.calls)

    segunda = jus.scraper("tjpa").cjsg("dano moral", **filtros)

    assert len(responses.calls) == feitas
    pd.testing.assert_frame_equal(primeira, segunda)


@pytest.mark.parametrize(
    ("corpo", "trecho"),
    [
        ({"message": "Sucesso", "data": None}, "veio sem ``data``"),
        ({"message": "Sucesso", "data": {"relatores": []}}, "sem a lista de relatores"),
        ({"message": "Sucesso", "data": {"relatores": [{"descricao": "X"}]}}, "sem a lista de relatores"),
    ],
)
@responses.activate
def test_catalogo_sem_a_lista_levanta(mocker, corpo, trecho):
    mocker.patch("time.sleep")
    _add_catalogo(json.dumps(corpo))

    with pytest.raises(PaginaInesperadaError, match=trecho) as erro:
        jus.scraper("tjpa").cjsg("dano moral", paginas=1, relator="EZILDA PASTANA MUTRAN")

    assert len(responses.calls) == 1
    assert (erro.value.tribunal, erro.value.etapa) == ("TJPA", "catálogo de filtros")
