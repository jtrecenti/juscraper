"""Contratos (offline) do HTTP 400 passageiro do Falcao e de ``ordenacao`` com data.

Em 05/12/2026, a busca com ``ordenacao`` explícita e data de juntada parecia
receber HTTP 400 sempre. A matriz medida ao vivo mostrou outra causa: o
backend devolve ao acaso o 400 ``Request execution cancelled``
(``erro_400_passageiro.json``, gravado pela captura) a qualquer busca, com ou
sem ``ordenacao``, data ou filtro, e o mesmo pedido repetido passa. O
raspador repete esse 400 em todo caminho que pede uma página (página única,
coleta integral, divisão por data, retomada e download); os demais 400 levantam
na hora, com as mensagens do backend.
"""
import json
from collections.abc import Callable
from typing import Any, cast

import pytest
import requests
import responses

import juscraper as jus
from juscraper.aggregators.falcao import client as falcao_client
from juscraper.aggregators.falcao.download import SEARCH_URL, FalhaPassageiraDoBackendError
from juscraper.aggregators.falcao.schemas import ORDENACOES
from tests._helpers import load_sample, urls_enviadas
from tests.falcao.test_falcao_contract import _register, _sample
from tests.falcao.test_falcao_divisao_contract import _JANELA, _TETO, _metades, _registrar

_CORPO_400 = cast(dict, json.loads(load_sample("falcao", "pesquisa/erro_400_passageiro.json")))
_MARCO = {"data_juntada_inicio": "2024-03-01", "data_juntada_fim": "2024-03-31"}


def _com_400_antes(original: Callable, vistas: set[str]) -> Callable:
    """O callback do backend simulado que responde o 400 passageiro ao primeiro pedido de cada URL."""
    def responder(request):
        if request.url not in vistas:
            vistas.add(request.url)
            return 400, {"Content-Type": "application/json"}, json.dumps(_CORPO_400)
        return original(request)
    return responder


def _pagina_unica(ordenacao: str) -> Callable[[Any, Any], int]:
    def coletar(falcao, _tmp_path):
        _register("acordaos")
        return len(falcao.listar_decisoes("dano moral", paginas=1, ordenacao=ordenacao, **_MARCO))
    return coletar


def _integral(falcao, _tmp_path):
    _register("acordaos", total=15)
    return len(falcao.listar_decisoes("dano moral", tamanho_pagina=5, **_MARCO))


def _download(falcao, tmp_path):
    _register("acordaos", total=15)
    pasta = falcao.listar_decisoes_download("dano moral", paginas=range(1, 3), diretorio=str(tmp_path),
                                            ordenacao="menos_recente", tamanho_pagina=5, **_MARCO)
    return len(falcao.listar_decisoes_parse(pasta))


def _retomada(falcao, tmp_path):
    _register("acordaos", total=15)
    return len(falcao.listar_decisoes("dano moral", paginas=range(1, 3), retomada=tmp_path / "coleta",
                                           tamanho_pagina=5, **_MARCO))


def _divisao(falcao, _tmp_path):
    _registrar(_metades())
    with pytest.warns(UserWarning, match="dividida por data_juntada"):
        return len(falcao.listar_decisoes("dano moral", **_JANELA))


def _divisao_com_retomada(falcao, tmp_path):
    _registrar(_metades())
    with pytest.warns(UserWarning, match="dividida por data_juntada"):
        return len(falcao.listar_decisoes("dano moral", retomada=tmp_path / "coleta", **_JANELA))


_COLETAS = {
    **{f"pagina_unica_{ordem}": _pagina_unica(ordem) for ordem in ORDENACOES},
    "integral": _integral,
    "download": _download,
    "retomada": _retomada,
    "divisao": _divisao,
    "divisao_com_retomada": _divisao_com_retomada,
}


@responses.activate
@pytest.mark.parametrize("coleta", list(_COLETAS.values()), ids=list(_COLETAS))
def test_400_passageiro_e_repetido_em_todo_caminho(coleta, tmp_path, monkeypatch):
    """Cada pedido recebe antes o 400 passageiro: a coleta sai igual à sem falha, com cada URL pedida duas vezes."""
    monkeypatch.setattr(falcao_client, "_MAX_RESULTADOS", _TETO)
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0)
    esperado = coleta(falcao, tmp_path / "sem_falha")
    sem_falha = urls_enviadas()
    responses.reset()

    # ``coleta`` registra o backend simulado, e o callback registrado ganha a falha.
    registrar, vistas = responses.add_callback, set[str]()

    def registrar_com_falha(metodo, url, *, callback, **kwargs):
        registrar(metodo, url, callback=_com_400_antes(callback, vistas), **kwargs)

    monkeypatch.setattr(responses, "add_callback", registrar_com_falha)
    # A mesma instância, com o mesmo ``sessionId``: as URLs das duas coletas se comparam inteiras.
    obtido = coleta(falcao, tmp_path / "com_falha")

    assert obtido == esperado
    assert urls_enviadas()[::2] == sem_falha
    assert urls_enviadas()[1::2] == sem_falha


@responses.activate
def test_repeticao_espera_o_sleep_time(mocker):
    dormir = mocker.patch("juscraper.core.intervalo.time.sleep")
    responses.add(responses.GET, SEARCH_URL, status=400, json=_CORPO_400)
    _register("acordaos")

    jus.scraper("falcao", verbose=0, sleep_time=2).listar_decisoes("dano moral", paginas=1)

    assert len(responses.calls) == 2
    dormir.assert_called_once()
    assert 0 < dormir.call_args.args[0] <= 2


@responses.activate
def test_400_passageiro_persistente_levanta_depois_das_tentativas(falcao, caplog):
    responses.add(responses.GET, SEARCH_URL, status=400, json=_CORPO_400)

    with pytest.raises(FalhaPassageiraDoBackendError, match=r"em 20 pedidos seguidos da página 1\.") as erro:
        falcao.listar_decisoes("dano moral", paginas=1)

    assert len(responses.calls) == 20
    # É o ``requests.HTTPError`` que o 400 já levantava, com a resposta.
    assert isinstance(erro.value, requests.HTTPError)
    assert erro.value.response.status_code == 400
    assert "repita a chamada mais tarde" in str(erro.value)
    assert caplog.text.count("Request execution cancelled") >= 19


@responses.activate
def test_outro_400_levanta_na_hora_com_as_mensagens_do_backend(falcao):
    """O 400 que não é o passageiro (``dataFim`` sozinho dava ``For input string``) não é repetido."""
    responses.add(responses.GET, SEARCH_URL, status=400, json={
        "userMessage": "Erro ao tentar processar a sua solicitação! Entre em contato com o suporte.",
        "developerMessage": 'For input string: ""',
    })

    with pytest.raises(requests.HTTPError, match=r"recusou a busca \(HTTP 400: .*For input string") as erro:
        falcao.listar_decisoes("dano moral", paginas=1)

    assert not isinstance(erro.value, FalhaPassageiraDoBackendError)
    assert len(responses.calls) == 1


@responses.activate
@pytest.mark.parametrize("ordenacao", ORDENACOES)
def test_ordenacao_com_data_vai_ao_backend_como_o_site(falcao, ordenacao):
    """Os nomes, os valores e o formato de data são os do site público (``main.js``, conferido em 05/12/2026)."""
    _register("acordaos", ordenacao=ordenacao, dataInicio="2024-03-01", dataFim="2024-03-31")
    falcao.listar_decisoes("dano moral", paginas=1, ordenacao=ordenacao,
                           data_juntada_inicio="01/03/2024", data_juntada_fim="31/03/2024")
    assert len(responses.calls) == 1


@responses.activate
def test_pagina_real_de_menos_recente_com_data(falcao):
    """A página real de ``menos_recente`` em março de 2024: juntadas no intervalo, em ordem crescente."""
    _register("acordaos", "menos_recente_marco_2024", total=5,
              ordenacao="menos_recente", dataInicio="2024-03-01", dataFim="2024-03-31")
    df = falcao.listar_decisoes("dano moral", paginas=1, ordenacao="menos_recente", **_MARCO)

    datas = df["data_juntada"].map(lambda d: tuple(reversed(d.split("/")))).tolist()
    assert len(df) == len(_sample("acordaos", "menos_recente_marco_2024")["documentos"])
    assert datas == sorted(datas)
    assert all(("2024", "03", "01") <= d <= ("2024", "03", "31") for d in datas)
