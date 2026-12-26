"""Corpo HTTP 200 sem JSON não vira processo ausente nos dois agregadores PDPJ."""

import json

import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.aggregators.pdpj.download import BASE_URL as PDPJ_BASE_URL
from juscraper.core.exceptions import InvalidJSONResponseError
from tests._helpers import jwt_de_teste
from tests.jusbr._raspador import LIST_URL as JUSBR_URL
from tests.jusbr._raspador import PROCESSO_INEXISTENTE

CNJ = "10029886420194014100"


def _scraper(agregador):
    scraper = jus.scraper(agregador, sleep_time=0)
    scraper.auth(jwt_de_teste())
    return scraper


def _add_lista(agregador, corpo, content_type, *, status=200):
    if agregador == "jusbr":
        responses.add(
            responses.GET, JUSBR_URL, body=corpo, status=status, content_type=content_type,
            match=[query_param_matcher({"numeroProcesso": CNJ})],
        )
    else:
        responses.add(
            responses.GET, f"{PDPJ_BASE_URL}/processos/{CNJ}", body=corpo, status=status,
            content_type=content_type,
        )


@pytest.mark.parametrize(("agregador", "tentativas"), [("jusbr", 3), ("pdpj", 1)])
@pytest.mark.parametrize("corpo", ["", "<html>manutenção</html>"], ids=["vazio", "html"])
@responses.activate
def test_listagem_200_sem_json_preserva_linha_de_falha(agregador, tentativas, corpo, mocker):
    """Ambos classificam como JSON inválido; só o JusBR retenta o 200 transitório."""
    mocker.patch("time.sleep")
    scraper = _scraper(agregador)
    _add_lista(agregador, corpo, "text/html")

    with pytest.warns(UserWarning, match="json_invalido"):
        tabela = scraper.cpopg(CNJ)

    assert tabela["motivo_falha"].tolist() == ["json_invalido"]
    assert len(responses.calls) == tentativas


@responses.activate
def test_pdpj_existe_escalar_preserva_excecao_publica_em_200_vazio():
    """O caso escalar levanta ``InvalidJSONResponseError`` sem vazar JSONDecodeError."""
    scraper = _scraper("pdpj")
    responses.add(
        responses.GET, f"{PDPJ_BASE_URL}/processos/{CNJ}/existe", body="", status=200,
        content_type="application/json",
    )

    with pytest.raises(InvalidJSONResponseError):
        scraper.existe(CNJ)

    assert len(responses.calls) == 1


@pytest.mark.parametrize(
    ("agregador", "status", "corpo"), [("jusbr", 404, json.dumps(PROCESSO_INEXISTENTE)), ("pdpj", 200, "[]")],
)
@responses.activate
def test_ausencia_sai_nao_encontrado_sem_nova_tentativa(agregador, status, corpo):
    """JusBR usa 404 com a mensagem do processo inexistente; PDPJ usa também lista JSON vazia em 200 para ausência."""
    scraper = _scraper(agregador)
    _add_lista(agregador, corpo, "application/json", status=status)

    with pytest.warns(UserWarning, match="nao_encontrado"):
        tabela = scraper.cpopg(CNJ)

    assert tabela["motivo_falha"].tolist() == ["nao_encontrado"]
    assert len(responses.calls) == 1
