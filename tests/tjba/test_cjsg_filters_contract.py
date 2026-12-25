"""Filter-propagation contract for TJBA cjsg."""
import json
import warnings
from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError, PastaRecusadaError
from juscraper.courts.tjba.download import RELATORES_QUERY
from juscraper.courts.tjba.exceptions import AcordaosDoSajForaWarning
from tests._helpers import corpo_json_enviado, gravar_meta_da_retomada, load_sample
from tests.tjba._cjsg_contract import BASE, _payload


def _add_relatores(body: str | None = None) -> None:
    """A lista de relatores do portal (``findAllRelatores``), que ``relatores`` confere antes da busca."""
    responses.add(
        responses.POST,
        BASE,
        body=body if body is not None else load_sample("tjba", "cjsg/relatores.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher({"query": RELATORES_QUERY})],
    )


def _add_busca() -> None:
    responses.add(
        responses.POST, BASE, body=load_sample("tjba", "cjsg/no_results.json"), status=200,
        content_type="application/json",
    )


@responses.activate
def test_cjsg_all_filters_land_in_graphql_body(mocker):
    """All TJBA public filters must reach the GraphQL variables payload."""
    mocker.patch("time.sleep")
    filters: dict[str, Any] = {
        "numero_recurso": "8000001-11.2024.8.05.0001",
        "orgaos": [5, 4],
        "relatores": ["ISABELA KRUSCHEWSKY PEDREIRA DA SILVA"],
        "classe": [198],
        "data_publicacao_inicio": "2024-01-01",
        "data_publicacao_fim": "2024-03-31",
        "segundo_grau": False,
        "turmas_recursais": True,
        "tipo_acordaos": False,
        "ordenado_por": "relevancia",
        "tamanho_pagina": 5,
    }
    _add_relatores()
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjba", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload("dano moral", 1, **filters))],
    )

    df = jus.scraper("tjba").cjsg("dano moral", paginas=[2], **filters)

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_data_publicacao_aceita_formato_brasileiro(mocker):
    """Datas em ``DD/MM/YYYY`` chegam coercidas em ISO ao backend GraphQL.

    Cobre o caminho end-to-end de ``apply_input_pipeline_search`` lendo
    ``BACKEND_DATE_FORMAT='%Y-%m-%d'`` declarado em :class:`InputCJSGTJBA`
    e convertendo via ``coerce_brazilian_date``. Se o schema esquecer de
    declarar o ``BACKEND_DATE_FORMAT`` (cai no default ``%d/%m/%Y``), o
    backend recebe ``01/01/2024`` cru e o matcher dispara
    ``ConnectionError`` (refs #182, #173, #167).
    """
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjba", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload(
            "dano moral",
            0,
            data_publicacao_inicio="2024-01-01",
            data_publicacao_fim="2024-03-31",
        ))],
    )

    df = jus.scraper("tjba").cjsg(
        "dano moral",
        paginas=1,
        data_publicacao_inicio="01/01/2024",
        data_publicacao_fim="31/03/2024",
    )

    assert isinstance(df, pd.DataFrame)


@responses.activate
@pytest.mark.parametrize(
    "relatores",
    ["vera lúcia freire de carvalho", ["Vera Lucia  Freire de Carvalho "], ["VERA LUCIA FREIRE DE CARVALHO"]],
)
def test_relator_sem_acento_e_caixa_vai_como_a_lista_o_escreve(mocker, relatores):
    """``relatores`` vai em ``decisaoFilter.relatores`` com o nome (o id dava 0); o portal compara o nome exato.

    Em 20/12/2026, o nome em minúsculas, com acento ou com espaço no fim dava 0.

    O nome casa com a lista sem diferença de acento, caixa e espaços, solto ou em lista, e vai como ela o escreve.
    """
    mocker.patch("time.sleep")
    _add_relatores()
    _add_busca()

    jus.scraper("tjba").cjsg("dano moral", paginas=1, relatores=relatores)

    assert len(responses.calls) == 2
    filtro = corpo_json_enviado(responses.calls[1].request)["variables"]["decisaoFilter"]
    assert filtro["relatores"] == ["VERA LUCIA FREIRE DE CARVALHO"]


@responses.activate
def test_relator_fora_da_lista_levanta_antes_da_busca_com_os_parecidos(mocker):
    """O nome fora da lista dava 0 resultados sem erro (20/12/2026); levanta antes da busca, com os mais parecidos."""
    mocker.patch("time.sleep")
    _add_relatores()

    with pytest.raises(ValueError, match=r"relatores 'vera lucia carvalho' não está na lista de relatores") as erro:
        jus.scraper("tjba").cjsg("dano moral", paginas=1, relatores="vera lucia carvalho")

    assert "VERA LUCIA FREIRE DE CARVALHO" in str(erro.value)
    assert len(responses.calls) == 1  # só a lista: a busca não sai


@responses.activate
def test_relatores_de_mesmo_nome_na_lista_vao_juntos(mocker):
    """Dois nomes da lista com a mesma chave (sem acento, caixa e espaços) vão os dois, pela regra do ``Opcoes``."""
    mocker.patch("time.sleep")
    lista = {"data": {"findAllRelatores": [{"nome": "JOSE DA SILVA"}, {"nome": "JOSÉ DA SILVA"}, {"nome": "OUTRO"}]}}
    _add_relatores(json.dumps(lista))
    _add_busca()

    jus.scraper("tjba").cjsg("dano moral", paginas=1, relatores=["jose da silva", "José da Silva"])

    filtro = corpo_json_enviado(responses.calls[1].request)["variables"]["decisaoFilter"]
    assert filtro["relatores"] == ["JOSE DA SILVA", "JOSÉ DA SILVA"]


@responses.activate
def test_relator_sem_nome_na_lista_fica_de_fora_sem_derrubar_o_filtro(mocker):
    """Um item da lista sem nome não tem o que casar; os outros nomes continuam filtrando."""
    mocker.patch("time.sleep")
    lista = {"data": {"findAllRelatores": [{"nome": None}, {"nome": "VERA LUCIA FREIRE DE CARVALHO"}]}}
    _add_relatores(json.dumps(lista))
    _add_busca()

    jus.scraper("tjba").cjsg("dano moral", paginas=1, relatores="vera lucia freire de carvalho")

    filtro = corpo_json_enviado(responses.calls[1].request)["variables"]["decisaoFilter"]
    assert filtro["relatores"] == ["VERA LUCIA FREIRE DE CARVALHO"]


@responses.activate
def test_lista_de_relatores_com_erro_do_graphql_levanta_como_a_busca(mocker):
    mocker.patch("time.sleep")
    _add_relatores(json.dumps({"data": None, "errors": [{"message": "x"}]}))

    with pytest.raises(ValueError, match="GraphQL errors"):
        jus.scraper("tjba").cjsg("dano moral", paginas=1, relatores="VERA LUCIA FREIRE DE CARVALHO")

    assert len(responses.calls) == 1


@responses.activate
def test_busca_sem_relatores_nao_pede_a_lista(mocker):
    mocker.patch("time.sleep")
    _add_busca()

    jus.scraper("tjba").cjsg("dano moral", paginas=1)

    assert len(responses.calls) == 1
    assert "findAllRelatores" not in corpo_json_enviado(responses.calls[0].request)["query"]


@responses.activate
@pytest.mark.parametrize(
    "corpo",
    [
        {"data": {"findAllRelatores": None}},
        {"data": {"findAllRelatores": [{"id": "1"}]}},
        {"data": {"findAllRelatores": []}},
    ],
)
def test_lista_de_relatores_que_nao_vem_levanta(mocker, corpo):
    mocker.patch("time.sleep")
    _add_relatores(json.dumps(corpo))

    with pytest.raises(PaginaInesperadaError, match="lista de relatores do portal") as erro:
        jus.scraper("tjba").cjsg("dano moral", paginas=1, relatores="VERA LUCIA FREIRE DE CARVALHO")

    assert len(responses.calls) == 1
    assert (erro.value.tribunal, erro.value.etapa) == ("TJBA", "lista de relatores")


@pytest.mark.parametrize("relatores", [[10], ["10"], ["ISABELA KRUSCHEWSKY PEDREIRA DA SILVA", " 7 "]])
def test_relatores_recusa_id_numerico(relatores):
    """O id numérico do relator não filtra; o schema o recusa em vez de devolver 0 resultados."""
    with pytest.raises(ValidationError, match="relatores"):
        jus.scraper("tjba").cjsg("dano moral", paginas=1, relatores=relatores)


def _pedidos_da_lista() -> int:
    return sum("findAllRelatores" in corpo_json_enviado(chamada.request)["query"] for chamada in responses.calls)


@responses.activate
def test_lista_de_relatores_e_lida_uma_vez_por_instancia(mocker):
    """Duas buscas na mesma instância pedem a lista uma vez; outra instância a pede de novo."""
    mocker.patch("time.sleep")
    # Uma resposta da lista para cada instância: o ``responses`` gasta a que casa junto com a da busca.
    _add_relatores()
    _add_relatores()
    _add_busca()
    tjba = jus.scraper("tjba")

    tjba.cjsg("dano moral", paginas=1, relatores="vera lucia freire de carvalho")
    tjba.cjsg("dano material", paginas=1, relatores="VERA LUCIA FREIRE DE CARVALHO")
    assert _pedidos_da_lista() == 1

    jus.scraper("tjba").cjsg("dano moral", paginas=1, relatores="vera lucia freire de carvalho")
    assert _pedidos_da_lista() == 2


@responses.activate
def test_retomada_completa_nao_pede_a_lista_de_relatores(mocker, tmp_path):
    """A pasta completa volta sem pedido nenhum, também numa instância que ainda não leu a lista."""
    mocker.patch("time.sleep")
    _add_relatores()
    _add_busca()
    filtros = {"paginas": 1, "relatores": "vera lucia freire de carvalho", "retomada": tmp_path / "coleta"}
    primeira = jus.scraper("tjba").cjsg("dano moral", **filtros)
    feitas = len(responses.calls)

    segunda = jus.scraper("tjba").cjsg("dano moral", **filtros)

    assert len(responses.calls) == feitas
    pd.testing.assert_frame_equal(primeira, segunda)


@responses.activate
def test_sem_as_monocraticas_vai_no_payload():
    """Depois do SAJ, o filtro não avisa de nada: o ``filterwarnings`` da suíte reprovaria o aviso."""
    filtros: dict[str, Any] = {
        "data_publicacao_inicio": "2025-06-01", "data_publicacao_fim": "2025-06-30",
        "tipo_decisoes_monocraticas": False,
    }
    responses.add(
        responses.POST, BASE, body=load_sample("tjba", "cjsg/no_results.json"),
        match=[json_params_matcher(_payload("", 0, **filtros))],
    )

    jus.scraper("tjba").cjsg("", paginas=1, **filtros)

    assert len(responses.calls) == 1


@responses.activate
def test_sem_acordaos_e_sem_monocraticas_levanta_antes_da_busca():
    """O portal ignora as duas opções desligadas juntas e devolve tudo (25/12/2026)."""
    with pytest.raises(ValidationError, match="tipo_acordaos e tipo_decisoes_monocraticas"):
        jus.scraper("tjba").cjsg("dano moral", paginas=1, tipo_acordaos=False, tipo_decisoes_monocraticas=False)

    assert not responses.calls


@responses.activate
def test_sem_nenhuma_instancia_levanta_antes_da_busca():
    """O portal ignora as duas instâncias desligadas juntas e devolve tudo (25/12/2026)."""
    with pytest.raises(ValidationError, match="segundo_grau e turmas_recursais"):
        jus.scraper("tjba").cjsg("dano moral", paginas=1, segundo_grau=False, turmas_recursais=False)

    assert not responses.calls


@pytest.mark.parametrize(
    ("filtros", "avisa"),
    [
        ({}, True),
        ({"data_publicacao_inicio": "30/06/2022"}, True),
        ({"data_publicacao_inicio": "01/07/2022"}, False),
        ({"data_publicacao_inicio": "01/01/2010", "data_publicacao_fim": "01/07/2012"}, True),
        ({"data_publicacao_inicio": "01/01/2010", "data_publicacao_fim": "30/06/2012"}, False),
        ({"segundo_grau": False}, False),
        ({"tipo_decisoes_monocraticas": True}, False),
    ],
)
@responses.activate
def test_sem_as_monocraticas_avisa_dos_acordaos_do_saj(filtros, avisa):
    """O SAJ só tem decisões das Câmaras, publicadas de 2012 a junho de 2022, com rótulo de monocrática."""
    _add_busca()
    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        jus.scraper("tjba").cjsg("dano moral", paginas=1, **{"tipo_decisoes_monocraticas": False, **filtros})

    mensagens = [str(aviso.message) for aviso in registro if aviso.category is AcordaosDoSajForaWarning]
    assert len(mensagens) == avisa
    assert all("tipo_acordaos=False" in mensagem for mensagem in mensagens)


#: A busca que a versão sem ``tipo_decisoes_monocraticas`` gravava: cópia fixa, porque a pasta daquela versão não muda.
_BUSCA_SEM_O_FILTRO: dict[str, object] = {
    "data_publicacao_inicio": None, "data_publicacao_fim": None, "pesquisa": "dano moral", "numero_recurso": None,
    "orgaos": None, "relatores": None, "classe": None, "segundo_grau": True, "turmas_recursais": True,
    "tipo_acordaos": True, "ordenado_por": "dataPublicacao", "tamanho_pagina": 10, "auto_chunk": True,
    "paginas": {"inicio": 1, "fim": 2, "passo": 1},
}


@responses.activate
def test_pasta_comecada_sem_o_filtro_continua_no_padrao_e_recusa_a_busca_sem_monocraticas(tmp_path):
    _add_busca()
    tjba = jus.scraper("tjba")
    tjba.cjsg("dano moral", paginas=1, retomada=tmp_path, tamanho_pagina=10)
    gravar_meta_da_retomada(
        tmp_path, "identidade", {"tribunal": "TJBA", "metodo": "cjsg", "busca": _BUSCA_SEM_O_FILTRO}
    )

    tjba.cjsg("dano moral", paginas=1, retomada=tmp_path, tamanho_pagina=10)

    assert len(responses.calls) == 1
    with pytest.raises(PastaRecusadaError, match="parâmetros que diferem: tipo_decisoes_monocraticas"):
        tjba.cjsg(
            "dano moral", paginas=1, retomada=tmp_path, tamanho_pagina=10, tipo_decisoes_monocraticas=False
        )


@responses.activate
def test_pasta_comecada_com_a_pagina_de_10_diz_o_parametro_que_mudou(tmp_path):
    """O padrão era 10 até a 0.7.0: a pasta daquela época só continua com ``tamanho_pagina=10``."""
    _add_busca()
    tjba = jus.scraper("tjba")
    tjba.cjsg("dano moral", paginas=1, retomada=tmp_path, tamanho_pagina=10)

    with pytest.raises(PastaRecusadaError, match="parâmetros que diferem: tamanho_pagina"):
        tjba.cjsg("dano moral", paginas=1, retomada=tmp_path)

    assert len(responses.calls) == 1
