"""Contrato offline do ``auto_chunk`` do TJMT: a busca acima do teto é dividida por data de publicação.

O portal de mentira responde com os 20 acórdãos reais do sample
``janela_publicacao.json`` (publicados entre 11/03 e 21/03/2025), filtrados
pelas datas da consulta (``periodoDataDe`` inclusivo, ``periodoDataAte`` com
``T23:59:59.9999999``, como a API compara o instante) e paginados por
``indicePagina``/``quantidadePagina``, a partir de 0. Só o total e o teto (10
no lugar de 10.000) são do teste.
"""
import functools
import json
from datetime import date
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjmt import download
from tests._helpers import load_sample
from tests.tjmt.test_cjsg_contract import API_URL, HOME_URL, _add_config

TETO = 10
HOJE = "2025-03-31"

# O aviso da primeira divisão tem teste próprio; nos demais é esperado.
pytestmark = pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning")


@functools.cache
def _resultados() -> list[dict]:
    resultados: list[dict] = json.loads(load_sample("tjmt", "cjsg/janela_publicacao.json"))["value"]["resultados"]
    return resultados


@pytest.fixture
def portal(mocker):
    """Registra a configuração e o portal de mentira; devolve as consultas recebidas.

    ``portal.falhar`` recebe um predicado dos parâmetros: a consulta que o satisfaz cai sem resposta.
    """
    mocker.patch("time.sleep")
    mocker.patch.object(download, "MAX_RESULTS", TETO)
    mocker.patch("juscraper.utils.divisao_por_data._hoje", return_value=date.fromisoformat(HOJE))
    estado = SimpleNamespace(consultas=[], falhar=None)

    def responder(request):
        params = {chave: valores[0] for chave, valores in parse_qs(urlparse(request.url).query).items()}
        if estado.falhar and estado.falhar(params):
            raise requests.ConnectionError("portal caiu")
        estado.consultas.append(params)
        indice, tamanho = int(params["indicePagina"]), int(params["quantidadePagina"])
        if (indice + 1) * tamanho > TETO:
            return (500, {}, "")
        inicio = params.get("periodoDataDe", "0000")
        fim = params.get("periodoDataAte", "9999")
        achados = [item for item in _resultados() if inicio <= item["dataPublicacao"][:10] <= fim[:10]]
        corpo = {
            "success": True,
            "errorMessage": None,
            "value": {
                "resultados": achados[indice * tamanho:(indice + 1) * tamanho],
                "countAcordaoDocumento": len(achados),
                "countDecisaoMonocratica": 0,
            },
        }
        return (200, {"Content-Type": "application/json"}, json.dumps(corpo))

    # ``_add_config`` registra no mock padrão do ``responses``.
    with responses.mock:
        _add_config()
        responses.add_callback(responses.GET, API_URL, callback=responder)
        yield estado


def test_busca_acima_do_teto_e_dividida_por_data_de_publicacao_e_vem_inteira(portal):
    with pytest.warns(UserWarning, match="TJMT: a busca tem 20 resultados.*dividida por data_publicacao") as avisos:
        df = jus.scraper("tjmt").cjsg("dano moral")

    assert len(df) == 20
    assert df["uuid"].is_unique
    assert len(avisos) == 1
    # A busca original vai sem data; a divisão vai do piso até hoje, com o fim no último segundo do dia.
    assert "periodoDataDe" not in portal.consultas[0]
    assert portal.consultas[1]["periodoDataAte"] == f"{HOJE}T23:59:59.9999999"
    assert min(consulta["periodoDataDe"] for consulta in portal.consultas[1:]) == "1990-01-01"
    assert all(consulta["termoDeBusca"] == "dano moral" for consulta in portal.consultas)
    # A configuração da API (home e scripts) é lida uma vez, não por janela.
    assert sum(chamada.request.url == HOME_URL for chamada in responses.calls) == 1


def test_datas_de_quem_chamou_limitam_a_divisao(portal):
    df = jus.scraper("tjmt").cjsg(
        "dano moral", data_publicacao_inicio="13/03/2025", data_publicacao_fim="18/03/2025", tamanho_pagina=5
    )

    assert len(df) == 16
    assert all(
        consulta["periodoDataDe"] >= "2025-03-13" and consulta["periodoDataAte"] <= "2025-03-18T23:59:59.9999999"
        for consulta in portal.consultas
    )
    assert {consulta["quantidadePagina"] for consulta in portal.consultas} == {"5"}


def test_auto_chunk_false_para_no_teto_com_aviso(portal):
    with pytest.warns(UserWarning, match="o portal só entrega as 1 primeiras"):
        df = jus.scraper("tjmt").cjsg("dano moral", auto_chunk=False)

    assert len(df) == 10
    assert len(portal.consultas) == 1


def test_falha_depois_da_divisao_levanta_coleta_parcial_com_dataframe(portal):
    """As janelas mais recentes são baixadas; a mais antiga cai, e o erro leva as primeiras."""
    portal.falhar = lambda params: (
        params.get("periodoDataDe") == "2025-03-01" and params["periodoDataAte"] < "2025-03-31"
    )

    with pytest.raises(ColetaParcialError, match="dividida por data_publicacao") as erro:
        jus.scraper("tjmt").cjsg_download(
            "dano moral", data_publicacao_inicio="01/03/2025", data_publicacao_fim="31/03/2025"
        )

    fim_da_janela_que_falhou = date.fromisoformat(erro.value.falhas[0][1])
    assert 0 < len(erro.value.resultado) < 20
    assert {"processo", "ementa", "data_publicacao"} <= set(erro.value.resultado.columns)
    assert erro.value.resultado["data_publicacao"].min() > fim_da_janela_que_falhou
