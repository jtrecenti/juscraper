"""Filter-propagation contract for TJPB cjsg.

The TJPB backend's release-date filter is ``dt_inicio``/``dt_fim`` inside
``jurisprudencia``; ``normalize_datas`` keeps ISO ``yyyy-mm-dd``, and
``build_cjsg_payload`` sends ``dd/mm/yyyy``, the only format the API accepts
(ISO answers HTTP 500, measured on 2026-11-29). The client also runs a post-filter
on the parsed DataFrame against ``data_julgamento`` — for filter contracts
we use the ``no_results`` sample so the post-filter is a no-op regardless
of date ranges.
"""

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjpb.download import SEARCH_URL, build_cjsg_payload
from juscraper.courts.tjpb.schemas import LISTAS_DE_IDS, InputCJSGTJPB
from tests._helpers import corpo_json_enviado, load_sample
from tests.tjpb._helpers import add_get_classes, add_get_lista


def _add_post_no_results(expected_payload: dict) -> None:
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample("tjpb", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(expected_payload)],
    )


@responses.activate
def test_cjsg_all_filters_land_in_body(mocker):
    """Todo filtro público chega ao corpo JSON, no campo que o portal filtra.

    Valores reais do portal (17/12/2026): classe 50 (Apelação Cível), órgão 6
    (1ª Câmara Cível), relator 18. O número do processo vai em ``nr_processo``;
    com ``nr_rocesso``, como ia até então, o servidor devolvia a busca sem o filtro.
    """
    mocker.patch("time.sleep")
    add_get_classes()
    add_get_lista("id_orgao_julgador")
    add_get_lista("id_relator")
    _add_post_no_results(build_cjsg_payload(
        InputCJSGTJPB(
            pesquisa="dano moral",
            numero_processo="0815435-18.2022.8.15.0001",
            id_classe="50",
            id_orgao_julgador="6",
            id_relator="18",
            id_origem="2",
            data_julgamento_inicio="2024-01-01",
            data_julgamento_fim="2024-03-31",
            decisoes=True,
        ),
        page=1,
    ))

    df = jus.scraper("tjpb").cjsg(
        "dano moral",
        paginas=1,
        numero_processo="0815435-18.2022.8.15.0001",
        id_classe="50",
        id_orgao_julgador="6",
        id_relator="18",
        id_origem="2",
        decisoes=True,
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de campo do backend ficam pinados aqui.
    busca = next(c for c in responses.calls if c.request.method == "POST")
    assert corpo_json_enviado(busca.request) == {
        "jurisprudencia": {
            "ementa": "dano moral",
            "teor": "",
            "nr_processo": "0815435-18.2022.8.15.0001",
            "id_classe_judicial": "50",
            "id_orgao_julgador": "6",
            "id_relator": "18",
            "dt_inicio": "01/01/2024",
            "dt_fim": "31/03/2024",
            "id_origem": "2",
            "decisoes": True,
        },
        "page": 1,
    }


def _add_busca() -> None:
    responses.add(responses.POST, SEARCH_URL, body=load_sample("tjpb", "cjsg/no_results.json"))


def _pedidos(url: str) -> int:
    return sum(chamada.request.url == url for chamada in responses.calls)


@responses.activate
@pytest.mark.parametrize("filtro", list(LISTAS_DE_IDS))
def test_id_fora_da_lista_avisa_e_a_busca_segue(mocker, filtro):
    """O portal devolvia zero, sem erro; as listas têm falhas (o órgão 11 tem 446 decisões), e o id vai assim mesmo."""
    mocker.patch("time.sleep")
    add_get_classes()
    if filtro != "id_classe":
        add_get_lista(filtro)
    _add_busca()

    with pytest.warns(UserWarning, match=f"{filtro} '999999' não está na lista do portal"):
        jus.scraper("tjpb").cjsg("dano moral", paginas=1, **{filtro: 999999})

    busca = corpo_json_enviado(responses.calls[-1].request)["jurisprudencia"]
    assert "999999" in busca.values()


@responses.activate
@pytest.mark.parametrize("nome", ["Apelação Cível", "50,53", "５０"])
def test_nome_da_classe_levanta_antes_de_qualquer_pedido(nome):
    """Com o nome, a API respondia HTTP 500, depois das novas tentativas (26/12/2026)."""
    with pytest.raises(ValidationError, match=f"id interno do PJe.*{LISTAS_DE_IDS['id_classe'][0]}"):
        jus.scraper("tjpb").cjsg("dano moral", paginas=1, id_classe=nome)

    assert not responses.calls


@responses.activate
@pytest.mark.parametrize(
    ("nome", "id_"),
    [
        ("Gabinete 02 - Desa. Maria de Fátima Moraes Bezerra Cavalcanti Maranhão", "18"),
        ("Desa. Maria de Fatima Moraes Bezerra Cavalcanti Maranhao", "18"),
        ("maria de fátima moraes bezerra cavalcanti maranhão", "18"),
        ("Túlia Gomes de Souza Neves", "132"),
        ("Des(a). Túlia Gomes de Souza Neves", "132"),
        ("Leila Cristiani Correia de Freitas e Sousa", "139"),
        ("Luiz Sílvio Ramalho Júnior", "16"),
        # O nome inteiro escolhe entre os ids da mesma pessoa.
        ("Des. José Aurélio da Cruz : Antigo", "13"),
        ("Gabinete Vice-Presidência", "36"),
    ],
)
def test_nome_do_relator_vale_com_e_sem_o_cargo(mocker, nome, id_):
    mocker.patch("time.sleep")
    add_get_classes()
    add_get_lista("id_relator")
    _add_busca()

    jus.scraper("tjpb").cjsg("dano moral", paginas=1, id_relator=nome)

    assert corpo_json_enviado(responses.calls[-1].request)["jurisprudencia"]["id_relator"] == id_


@responses.activate
@pytest.mark.parametrize(
    ("filtro", "nome", "mensagem"),
    [
        ("id_orgao_julgador", "5ª Câmara Cível", r"'6: 1ª Câmara Cível'.*3, 4, 11 e 12\), passe o id"),
        ("id_relator", "Maria de Fátima Bezerra", r"'18: Gabinete 02 - Desa\. Maria.*para os que faltam, passe o id"),
        ("id_relator", "João Batista Barbosa", r"mais de uma opção.*'127: Gabinete 18.*'93: Des\. João"),
    ],
)
def test_nome_inexistente_ou_ambiguo_levanta_antes_da_busca(mocker, filtro, nome, mensagem):
    mocker.patch("time.sleep")
    add_get_classes()
    add_get_lista(filtro)

    with pytest.raises(ValueError, match=mensagem):
        jus.scraper("tjpb").cjsg("dano moral", paginas=1, **{filtro: nome})

    assert len(responses.calls) == 2  # o token e a lista


@responses.activate
def test_nome_com_a_lista_que_falha_levanta(mocker):
    """Sem a lista não há id a enviar, e o nome daria HTTP 500."""
    mocker.patch("time.sleep")
    add_get_classes()
    responses.add(responses.GET, LISTAS_DE_IDS["id_relator"][0], json=[])

    with pytest.raises(PaginaInesperadaError, match=r"lista de opções de id_relator .* veio vazia"):
        jus.scraper("tjpb").cjsg("dano moral", paginas=1, id_relator="João Benedito da Silva")


@responses.activate
def test_listas_de_ids_sao_lidas_uma_vez_por_instancia(mocker):
    """A das classes vem no pedido do token, sem pedido a mais; a dos relatores, só na primeira busca que a usa."""
    mocker.patch("time.sleep")
    add_get_classes()
    add_get_lista("id_relator")
    _add_busca()
    tjpb = jus.scraper("tjpb")

    tjpb.cjsg("dano moral", paginas=1, id_classe=" 50 ")
    assert _pedidos(LISTAS_DE_IDS["id_classe"][0]) == 1
    tjpb.cjsg("dano moral", paginas=1, id_relator="18")
    tjpb.cjsg("dano material", paginas=1, id_relator="Maria de Fátima Moraes Bezerra Cavalcanti Maranhão")

    assert _pedidos(LISTAS_DE_IDS["id_relator"][0]) == 1
    assert len(responses.calls) == 5  # três buscas, o token e a lista dos relatores


@responses.activate
@pytest.mark.parametrize("resposta", [{"json": [{"outro": 1}]}, {"body": "<html>"}, {"status": 500}, {"status": 404}])
def test_lista_que_falha_avisa_e_a_busca_segue(mocker, resposta):
    """A lista só serve ao aviso: sem ela, o filtro vai como veio."""
    mocker.patch("time.sleep")
    add_get_classes()
    responses.add(responses.GET, LISTAS_DE_IDS["id_relator"][0], **resposta)
    _add_busca()

    with pytest.warns(UserWarning, match="lista de id_relator do portal não pôde ser lida"):
        jus.scraper("tjpb").cjsg("dano moral", paginas=1, id_relator="18")

    assert corpo_json_enviado(responses.calls[-1].request)["jurisprudencia"]["id_relator"] == "18"
