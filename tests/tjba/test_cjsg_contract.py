"""Offline contract tests for TJBA cjsg."""
import json
from typing import Any

import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjba.download import COLUNAS_DA_DECISAO, FILTER_QUERY, _chave_da_decisao
from juscraper.courts.tjba.exceptions import DecisoesNaoServidasWarning, DecisoesRepetidasWarning
from tests._helpers import load_sample

BASE = "https://jurisprudenciaws.tjba.jus.br/graphql"


def _decisao_filter(
    pesquisa: str,
    *,
    numero_recurso: str | None = None,
    orgaos: list | None = None,
    relatores: list | None = None,
    classe: list | None = None,
    data_publicacao_inicio: str | None = None,
    data_publicacao_fim: str | None = None,
    segundo_grau: bool = True,
    turmas_recursais: bool = True,
    tipo_acordaos: bool = True,
    ordenado_por: str = "dataPublicacao",
) -> dict:
    filtro = {
        "assunto": pesquisa,
        "orgaos": orgaos or [],
        "relatores": relatores or [],
        # Chave do payload GraphQL fica "classes" (nome no backend). Refs #232.
        "classes": classe or [],
        "dataInicial": f"{data_publicacao_inicio}T03:00:00.000Z"
        if data_publicacao_inicio
        else "1980-02-01T03:00:00.000Z",
        "segundoGrau": segundo_grau,
        "turmasRecursais": turmas_recursais,
        "tipoAcordaos": tipo_acordaos,
        # O servidor ignora o campo; vai sempre como o formulário o manda.
        "tipoDecisoesMonocraticas": True,
        "ordenadoPor": ordenado_por,
    }
    if data_publicacao_fim:
        filtro["dataFinal"] = f"{data_publicacao_fim}T03:00:00.000Z"
    if numero_recurso:
        filtro["numeroRecurso"] = numero_recurso
    return filtro


def _payload(
    pesquisa: str,
    page_number: int,
    *,
    tamanho_pagina: int = 10,
    **filters,
) -> dict:
    return {
        "operationName": "filter",
        "variables": {
            "decisaoFilter": _decisao_filter(pesquisa, **filters),
            "pageNumber": page_number,
            "itemsPerPage": tamanho_pagina,
        },
        "query": FILTER_QUERY,
    }


def _add_page(pesquisa: str, page_number: int, sample_path: str, **kwargs) -> None:
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjba", sample_path),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(_payload(pesquisa, page_number, **kwargs))],
    )


@pytest.mark.parametrize(
    "pagina", [{}, {"data": None}, {"data": {"filter": None}}, {"data": {"filter": {"decisoes": None}}}],
)
def test_parse_de_resposta_graphql_sem_decisoes(pagina):
    tabela = jus.scraper("tjba").cjsg_parse([pagina])
    assert isinstance(tabela, pd.DataFrame)
    assert tabela.empty


@responses.activate
def test_cjsg_avisa_da_decisao_repetida_entre_paginas(mocker):
    """A decisão que o portal devolve em duas páginas fica na tabela, com o aviso de que outra pode ter ficado de fora.

    Em 16/12/2026, o portal ordenou as decisões da mesma data de publicação de um jeito diferente a cada pedido, e a
    mesma decisão veio no fim de uma página e no começo da seguinte (ver ``docs/condutas-dos-sistemas.qmd``).
    """
    mocker.patch("time.sleep")
    primeira = json.loads(load_sample("tjba", "cjsg/results_normal_page_01.json"))
    segunda = json.loads(load_sample("tjba", "cjsg/results_normal_page_02.json"))
    segunda["data"]["filter"]["decisoes"][0] = primeira["data"]["filter"]["decisoes"][-1]
    for numero, pagina in enumerate((primeira, segunda)):
        responses.add(
            responses.POST, BASE, json=pagina, match=[json_params_matcher(_payload("dano moral", numero))],
        )

    with pytest.warns(DecisoesRepetidasWarning, match="TJBA: 1 decisão veio repetida") as avisos:
        df = jus.scraper("tjba").cjsg("dano moral", paginas=range(1, 3))

    assert len(avisos) == 1
    assert len(df) == 20
    assert df.duplicated(COLUNAS_DA_DECISAO).sum() == 1


def _portal_que_repete_na_primeira_passada(mocker, *, servir_a_decisao_que_falta: bool) -> list[int]:
    """Registra as 2 páginas reais; na 1ª passada, a página 2 repete a última decisão da 1 e perde a primeira dela."""
    mocker.patch("time.sleep")
    primeira = json.loads(load_sample("tjba", "cjsg/results_normal_page_01.json"))
    segunda = json.loads(load_sample("tjba", "cjsg/results_normal_page_02.json"))
    for pagina in (primeira, segunda):
        pagina["data"]["filter"].update(itemCount=20, pageCount=2)
    repetida = json.loads(json.dumps(segunda))
    repetida["data"]["filter"]["decisoes"][0] = primeira["data"]["filter"]["decisoes"][-1]
    pedidos: list[int] = []

    def responder(request):
        numero = json.loads(request.body)["variables"]["pageNumber"]
        pedidos.append(numero)
        if numero == 1 and (len(pedidos) == 2 or not servir_a_decisao_que_falta):
            return (200, {"Content-Type": "application/json"}, json.dumps(repetida))
        return (200, {"Content-Type": "application/json"}, json.dumps((primeira, segunda)[numero]))

    responses.add_callback(responses.POST, BASE, callback=responder, content_type="application/json")
    return pedidos


@responses.activate
def test_cjsg_completo_repassa_as_paginas_ate_somar_o_total(mocker):
    """A decisão que a ordem do portal trocou de página volta na segunda passada, e a tabela sai sem repetida."""
    pedidos = _portal_que_repete_na_primeira_passada(mocker, servir_a_decisao_que_falta=True)

    df = jus.scraper("tjba").cjsg("dano moral")

    assert pedidos == [0, 1, 0, 1]
    assert len(df) == 20
    assert not df.duplicated(COLUNAS_DA_DECISAO).any()


@responses.activate
def test_cjsg_completo_avisa_da_decisao_que_o_portal_nao_serve(mocker):
    """O portal que informa 20 e serve 19 ganha duas passadas sem decisão nova e um aviso do que ficou de fora."""
    pedidos = _portal_que_repete_na_primeira_passada(mocker, servir_a_decisao_que_falta=False)

    with pytest.warns(DecisoesNaoServidasWarning, match="3 passada.s. pelas páginas trouxeram 19 distintos"):
        df = jus.scraper("tjba").cjsg("dano moral")

    assert pedidos == [0, 1] * 3
    assert len(df) == 19
    assert not df.duplicated(COLUNAS_DA_DECISAO).any()


def _pagina_com_duas_decisoes_sem_hash() -> dict[str, Any]:
    """A página 1 real, com 10 decisões e o total 10, em que as duas primeiras viram decisões distintas sem ``hash``.

    As duas são do mesmo processo, dia e órgão julgador e só diferem no texto: o caso de 3 das 11.361 linhas de
    "dano moral" de 01/01 a 20/02/2024 (medido em 16/11/2026).
    """
    pagina: dict[str, Any] = json.loads(load_sample("tjba", "cjsg/results_normal_page_01.json"))
    pagina["data"]["filter"].update(itemCount=10, pageCount=1)
    primeira, segunda = pagina["data"]["filter"]["decisoes"][:2]
    segunda.update({k: primeira[k] for k in ("numeroProcesso", "dataPublicacao", "orgaoJulgador")})
    for decisao, texto in ((primeira, "primeira"), (segunda, "segunda")):
        decisao.update(hash=None, ementa=f"Ementa {texto}", conteudo=f"<p>Voto {texto}</p>")
    return pagina


def test_chave_da_decisao_sem_hash_distingue_o_texto_e_a_com_hash_segue_a_mesma():
    """Sem ``hash``, o texto entra na chave; com ``hash``, a chave são só os quatro campos de sempre."""
    primeira, segunda = _pagina_com_duas_decisoes_sem_hash()["data"]["filter"]["decisoes"][:2]
    assert _chave_da_decisao(primeira) != _chave_da_decisao(segunda)
    com_hash = {**primeira, "hash": "abc"}
    assert _chave_da_decisao(com_hash) == ("abc", primeira["numeroProcesso"], primeira["dataPublicacao"], "9")
    assert _chave_da_decisao({**segunda, "hash": "abc"}) == _chave_da_decisao(com_hash)


@responses.activate
def test_cjsg_completo_nao_descarta_a_decisao_sem_hash_do_mesmo_processo_dia_e_orgao(mocker, recwarn):
    """Duas decisões sem ``hash`` que só diferem no texto contam como duas: sem repasse inútil nem aviso falso."""
    mocker.patch("time.sleep")
    pedidos: list[int] = []

    def responder(request):
        pedidos.append(json.loads(request.body)["variables"]["pageNumber"])
        return (200, {"Content-Type": "application/json"}, json.dumps(_pagina_com_duas_decisoes_sem_hash()))

    responses.add_callback(responses.POST, BASE, callback=responder, content_type="application/json")

    df = jus.scraper("tjba").cjsg("dano moral")

    assert pedidos == [0]  # as 10 chaves distintas somam o total, sem passada extra
    assert len(df) == 10
    assert df["ementa"].iloc[:2].tolist() == ["Ementa primeira", "Ementa segunda"]
    assert not [aviso for aviso in recwarn if issubclass(aviso.category, DecisoesNaoServidasWarning)]
