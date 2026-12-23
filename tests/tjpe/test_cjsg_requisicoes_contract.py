"""O que o ``cjsg`` do TJPE pede à API e o que faz com a resposta fora do esperado.

Perfil HTTP (timeout ajustável) da busca e das listas do formulário, pausas
entre os pedidos avulsos da página remontada, corpo JSON que não é lista e os
erros de cada lista do formulário. A API é a dos samples de "dano moral" de
``tests/tjpe/_helpers.py`` (``api_por_data``).
"""
from __future__ import annotations

import json
import re
from functools import partial

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import InvalidJSONResponseError, PaginaInesperadaError, RetryExhaustedError
from juscraper.courts.tjpe.download import ASSUNTOS_URL, CLASSES_URL, RELATORES_URL, SEARCH_URL
from tests._helpers import chamadas_para, params_enviados, relogio_do_intervalo, timeout_enviado
from tests.tjpe._helpers import JANELA, api_por_data, decisoes, registrar_busca, registrar_catalogo, sample

# Uma tentativa por pedido: sem o backoff das novas tentativas, as pausas são só as do intervalo entre pedidos.
_UMA_TENTATIVA = {"cjsg": {"max_retries": 1}}


@responses.activate
def test_busca_e_listas_do_formulario_usam_o_timeout_do_perfil_cjsg():
    """O ``timeout`` de ``politica={"cjsg": ...}`` vale na busca e no ``GET`` de cada lista do formulário."""
    for url in (RELATORES_URL, CLASSES_URL, ASSUNTOS_URL):
        registrar_catalogo(url)
    registrar_busca(sample("no_results"))
    tjpe = jus.scraper("tjpe", sleep_time=0, politica={"cjsg": {"timeout": 7}})

    tjpe.cjsg(
        "dano moral", paginas=1, relator="Eurico Brandão de Barros Correia", classe="198", assunto="6226"
    )

    assert [timeout_enviado(chamada.request) for chamada in responses.calls] == [7, 7, 7, 7]


@responses.activate
def test_pagina_remontada_pausa_o_sleep_time_entre_os_pedidos_avulsos(mocker):
    """Uma pausa antes da página 2 e uma antes de cada decisão pedida sozinha (a 101, que falha, e a 102).

    A página 2 só tem a decisão que a API não serve: o aviso diz que ela não tinha outras.
    """
    pausas = relogio_do_intervalo(mocker)
    api = partial(api_por_data, defeituosas={decisoes()[100]["chave"]}, n_decisoes=101)
    responses.add_callback(responses.GET, SEARCH_URL, callback=api)
    tjpe = jus.scraper("tjpe", sleep_time=0.25, politica=_UMA_TENTATIVA)

    with pytest.warns(UserWarning, match="não serve a decisão 101") as avisos:
        df = tjpe.cjsg("dano moral", None, tipo_decisao="todos", **JANELA)

    assert pausas == [0.25, 0.25, 0.25]
    assert len(df) == 100
    assert [str(aviso.message) for aviso in avisos] == [
        (
            "TJPE cjsg: a API não serve a decisão 101 da busca na janela de 2016-03-01 a 2016-03-10 (página 2): toda "
            'página que a contém responde HTTP 500 ("Erro ao processar a consulta."), também pedida sozinha. Ela '
            "ficou de fora, e a página não tinha outras decisões."
        )
    ]


@responses.activate
def test_aviso_da_decisao_pulada_sem_data_nao_diz_janela(mocker):
    """Sem data e com ``paginas`` (sem divisão), o aviso não fala de janela e conta as outras 29 decisões da página 2.

    Com uma data só, o pipeline já fecha o outro lado (piso ou o dia de hoje), e o aviso traz a janela inteira.
    """
    relogio_do_intervalo(mocker)
    api = partial(api_por_data, defeituosas={decisoes()[120]["chave"]})
    responses.add_callback(responses.GET, SEARCH_URL, callback=api)
    tjpe = jus.scraper("tjpe", sleep_time=0, politica=_UMA_TENTATIVA)

    with pytest.warns(UserWarning, match="não serve a decisão 121") as avisos:
        tjpe.cjsg("dano moral", paginas=[2], tipo_decisao="todos")

    assert [str(aviso.message) for aviso in avisos if "não serve" in str(aviso.message)] == [
        (
            "TJPE cjsg: a API não serve a decisão 121 da busca (página 2): toda página que a contém responde HTTP 500 "
            '("Erro ao processar a consulta."), também pedida sozinha. Ela ficou de fora, e as outras 29 decisões da '
            "página vieram uma por vez."
        )
    ]


def _so_a_pagina_inteira_falha(request):
    """A página de 100 dá HTTP 500, e cada decisão pedida sozinha vem: nenhuma decisão explica a falha."""
    query = params_enviados(request)
    if query["size"] == "100":
        return 500, {}, "Erro ao processar a consulta."
    posicao = int(str(query["page"]))
    corpo = decisoes()[posicao:posicao + 1]
    return 200, {"X-Total-Count": "130"}, json.dumps(corpo)


@responses.activate
def test_pagina_que_falha_sem_decisao_que_a_explique_levanta_o_erro_da_pagina(mocker):
    """Se toda decisão da página vem sozinha, o HTTP 500 não é de uma decisão: sai o erro da página."""
    relogio_do_intervalo(mocker)
    responses.add_callback(responses.GET, SEARCH_URL, callback=_so_a_pagina_inteira_falha)
    tjpe = jus.scraper("tjpe", sleep_time=0, politica=_UMA_TENTATIVA)

    with pytest.raises(RetryExhaustedError) as erro:
        tjpe.cjsg_download("dano moral", paginas=[1], tipo_decisao="todos", **JANELA)

    assert erro.value.status_code == 500
    # O pedido da página e as 100 decisões sozinhas, todas servidas.
    assert [params_enviados(c)["size"] for c in chamadas_para(SEARCH_URL)] == ["100"] + ["1"] * 100


@responses.activate
def test_busca_com_corpo_json_que_nao_e_lista_levanta():
    """A busca responde a lista de decisões; um objeto JSON no lugar dela é ``InvalidJSONResponseError``."""
    responses.add(
        responses.GET, SEARCH_URL, json={"message": "erro"}, headers={"X-Total-Count": "130"}, status=200
    )

    with pytest.raises(InvalidJSONResponseError):
        jus.scraper("tjpe", sleep_time=0).cjsg_download("dano moral", paginas=1)


@responses.activate
def test_lista_do_formulario_com_corpo_json_que_nao_e_lista_levanta():
    responses.add(responses.GET, RELATORES_URL, json={}, status=200)

    with pytest.raises(InvalidJSONResponseError):
        jus.scraper("tjpe", sleep_time=0).cjsg("dano moral", paginas=1, relator="Eurico")
    assert not chamadas_para(SEARCH_URL)


@responses.activate
@pytest.mark.parametrize("corpo", [["APELAÇÃO CÍVEL"], [{"nome": "APELAÇÃO CÍVEL"}]], ids=["sem_objetos", "sem_opcoes"])
def test_erro_da_lista_do_formulario_diz_o_tribunal_e_a_lista(corpo):
    responses.add(responses.GET, CLASSES_URL, json=corpo, status=200)

    with pytest.raises(PaginaInesperadaError) as erro:
        jus.scraper("tjpe", sleep_time=0).cjsg("dano moral", paginas=1, classe="198")

    assert erro.value.tribunal == "TJPE"
    assert erro.value.etapa == "lista de classes"


@responses.activate
@pytest.mark.parametrize(
    ("filtro", "valor", "url", "dica"),
    [
        ("relator", "Fulano de Tal", RELATORES_URL, "A API responde zero decisões, sem erro, para valor fora dela."),
        (
            "classe",
            "APELAÇÃO CÍVEL",
            CLASSES_URL,
            "O valor é o código CNJ, como na lista. A API responde zero decisões, sem erro, para valor fora dela.",
        ),
        (
            "assunto",
            "DANO MORAL",
            ASSUNTOS_URL,
            "O valor é o código CNJ, como na lista. A API responde zero decisões, sem erro, para valor fora dela.",
        ),
    ],
)
def test_valor_fora_da_lista_traz_a_dica_do_filtro(filtro, valor, url, dica):
    """A classe e o assunto vão pelo código CNJ, e a mensagem diz isso; a do relator, não."""
    registrar_catalogo(url)

    with pytest.raises(ValueError, match="não está na lista") as erro:
        jus.scraper("tjpe", sleep_time=0).cjsg("dano moral", paginas=1, **{filtro: valor})

    # A dica vem logo depois da lista (ou dos nomes parecidos), sem nada antes dela.
    assert re.search(rf"[\])]\. {re.escape(dica)} A lista é a lida na primeira busca", str(erro.value))
    assert ("código CNJ" in str(erro.value)) is (filtro != "relator")


@responses.activate
def test_pagina_com_mais_decisoes_que_a_contagem_levanta():
    """A página 1 real com ``X-Total-Count`` menor que as decisões dela: a contagem não confere, e a busca levanta."""
    dados = sample("results_normal_page_01")
    registrar_busca({"cabecalhos": {**dados["cabecalhos"], "X-Total-Count": "3"}, "corpo": dados["corpo"]})

    with pytest.raises(PaginaInesperadaError, match=f"traz {len(dados['corpo'])} resultado"):
        jus.scraper("tjpe", sleep_time=0).cjsg_download("dano moral", paginas=1, tipo_decisao="todos")
