"""Falhas HTTP da busca do DataJud: nova tentativa em 429 e causa real no erro.

Em 04/11/2026 o DataJud devolveu HTTP 429 com ``es_rejected_execution_exception``
(fila de busca do cluster cheia) a consultas que passavam inteiras uma hora
antes. Estes testes fixam o contrato da busca: 429, 502 e 503 são repetidos
com espera pelo perfil ``"busca"``, e a falha que sobra chega ao
``ColetaParcialError`` como a exceção original, com o status HTTP.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests
import responses

from juscraper.aggregators.datajud.chave import WIKI_DA_CHAVE
from juscraper.aggregators.datajud.client import DatajudScraper
from juscraper.aggregators.datajud.download import call_datajud_api
from juscraper.core import http as core_http
from juscraper.core.exceptions import ColetaParcialError, InvalidJSONResponseError, RetryExhaustedError
from tests._helpers import corpo_json_enviado

URL_TJAC = f"{DatajudScraper.BASE_API_URL}/api_publica_tjac/_search"
URL_TJAL = f"{DatajudScraper.BASE_API_URL}/api_publica_tjal/_search"
URL_TJDFT = f"{DatajudScraper.BASE_API_URL}/api_publica_tjdft/_search"
# Corpo real do 401 de 09/12/2026, com a chave pública que o CNJ invalidou.
CORPO_CHAVE_INVALIDADA = (
    Path(__file__).parent / "samples" / "listar_processos" / "chave_invalidada_401.json"
).read_bytes()
MOTIVO_CHAVE_INVALIDADA = "API key: api key [p6Gc9YkBZuTDd2BzwPmv] has been invalidated"
CORPO_429 = {
    "error": {
        "root_cause": [{"type": "es_rejected_execution_exception", "reason": "rejected execution"}],
        "type": "search_phase_execution_exception",
    },
    "status": 429,
}


def _pagina(pagina: int, *, tamanho: int = 10, total: int = 15) -> dict[str, Any]:
    hits = [
        {"_source": {"numeroProcesso": f"{pagina:02d}-{item:02d}"}, "sort": [f"cursor-{pagina:02d}-{item:02d}"]}
        for item in range(tamanho)
    ]
    return {"hits": {"total": {"value": total, "relation": "eq"}, "hits": hits}}


@pytest.fixture
def esperas(monkeypatch) -> list[float]:
    """Registra as esperas do retry do core, sem dormir.

    ``core.http`` e o client usam o mesmo módulo ``time``; os testes criam o
    scraper com ``sleep_time=0.0``, e a pausa nula entre páginas fica de fora.
    """
    registradas: list[float] = []

    def dormir(segundos: float) -> None:
        if segundos:
            registradas.append(segundos)

    monkeypatch.setattr(core_http.time, "sleep", dormir)
    return registradas


def _scraper() -> DatajudScraper:
    return DatajudScraper(verbose=0, sleep_time=0.0)


def _buscar(payload: dict[str, Any] | None = None, **politica: Any) -> dict[str, Any]:
    return call_datajud_api(
        scraper=DatajudScraper(verbose=0, api_key="dummy", politica={"busca": politica} if politica else None),
        alias="api_publica_tjac",
        query_payload=payload if payload is not None else {"query": {"match_all": {}}, "size": 100},
    )


# ---------------------------------------------------------------------------
# call_datajud_api
# ---------------------------------------------------------------------------


@responses.activate
@pytest.mark.parametrize("status", [429, 502, 503])
def test_status_repetivel_e_refeito_com_backoff(esperas, status):
    responses.add(responses.POST, URL_TJAC, json=CORPO_429, status=status)
    responses.add(responses.POST, URL_TJAC, json=_pagina(1), status=200)

    assert _buscar() == _pagina(1)
    assert len(responses.calls) == 2
    assert esperas == [2.0]


@responses.activate
def test_429_respeita_retry_after_numerico(esperas):
    responses.add(responses.POST, URL_TJAC, json=CORPO_429, status=429, headers={"Retry-After": "7"})
    responses.add(responses.POST, URL_TJAC, json=_pagina(1), status=200)

    _buscar()

    assert esperas == [7.0]


@responses.activate
def test_429_em_todas_as_tentativas_levanta_retry_esgotado(esperas):
    for _ in range(3):
        responses.add(responses.POST, URL_TJAC, json=CORPO_429, status=429)

    with pytest.raises(RetryExhaustedError) as exc_info:
        _buscar()

    assert (exc_info.value.status_code, exc_info.value.attempts) == (429, 3)
    assert len(responses.calls) == 3
    assert esperas == [2.0, 4.0]


@responses.activate
def test_tentativas_e_backoff_vem_da_politica(esperas):
    for _ in range(5):
        responses.add(responses.POST, URL_TJAC, json=CORPO_429, status=429)

    with pytest.raises(RetryExhaustedError):
        _buscar(max_retries=5, base_backoff=3.0)

    assert len(responses.calls) == 5
    assert esperas == [3.0, 9.0, 27.0, 81.0]


@responses.activate
@pytest.mark.parametrize("status", [400, 401, 403, 404, 500])
def test_status_nao_repetivel_levanta_httperror_com_a_resposta(esperas, status):
    responses.add(responses.POST, URL_TJAC, json={"error": "x"}, status=status)

    with pytest.raises(requests.HTTPError) as exc_info:
        _buscar()

    assert exc_info.value.response.status_code == status
    assert len(responses.calls) == 1
    assert esperas == []


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_fallback_de_504_tambem_repete_429():
    """O 504 reduz o ``size``; a nova busca, se cair em 429, passa pelo retry do perfil."""
    responses.add(responses.POST, URL_TJAC, status=504)
    responses.add(responses.POST, URL_TJAC, json=CORPO_429, status=429)
    responses.add(responses.POST, URL_TJAC, json=_pagina(1), status=200)
    payload = {"query": {"match_all": {}}, "size": 400}

    with pytest.warns(UserWarning, match="Refazendo com ``size=100``"):
        assert _buscar(payload) == _pagina(1)

    assert [corpo_json_enviado(chamada.request)["size"] for chamada in responses.calls] == [400, 100, 100]


@responses.activate
def test_corpo_de_cada_resposta_de_erro_vai_ao_log(esperas, caplog):
    """O corpo do Elasticsearch diz o motivo (fila cheia, query malformada); sem ele, só sobra o status."""
    responses.add(responses.POST, URL_TJAC, json=CORPO_429, status=429)
    responses.add(responses.POST, URL_TJAC, json={"error": {"root_cause": [{"type": "parsing_exception"}]}}, status=400)

    with caplog.at_level(logging.WARNING, logger="juscraper.aggregators.datajud.download"), pytest.raises(
        requests.HTTPError
    ):
        _buscar()

    registros = [r.getMessage() for r in caplog.records if r.name == "juscraper.aggregators.datajud.download"]
    assert len(registros) == 2
    assert "HTTP 429" in registros[0]
    assert "es_rejected_execution_exception" in registros[0]
    assert "HTTP 400" in registros[1]
    assert "parsing_exception" in registros[1]
    assert esperas == [2.0]


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_erro_de_conexao_sobe():
    responses.add(responses.POST, URL_TJAC, body=requests.ConnectionError("recusada"))

    with pytest.raises(requests.ConnectionError, match="recusada"):
        _buscar()


CORPO_HTML = "<html>manutenção</html>"
HTML = "text/html; charset=utf-8"


@responses.activate
def test_corpo_que_nao_e_json_sobe_com_url_status_e_inicio_do_corpo(esperas):
    """Antes subia ``requests.JSONDecodeError``, sem URL nem corpo. A leitura não é repetida."""
    responses.add(responses.POST, URL_TJAC, body=CORPO_HTML, status=200, content_type=HTML)

    with pytest.raises(InvalidJSONResponseError) as exc_info:
        _buscar()

    erro = exc_info.value
    assert (erro.url, erro.status_code, erro.attempts) == (URL_TJAC, 200, 1)
    assert erro.content_type is not None
    assert erro.content_type.startswith("text/html")
    assert erro.snippet == CORPO_HTML
    assert isinstance(erro.__cause__, requests.JSONDecodeError)
    assert len(responses.calls) == 1
    assert esperas == []


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_verbose_registra_url_e_status_sem_a_chave(caplog):
    responses.add(responses.POST, URL_TJAC, json=_pagina(1), status=200)

    with caplog.at_level(logging.DEBUG, logger="juscraper.aggregators.datajud.download"):
        call_datajud_api(
            scraper=DatajudScraper(verbose=2, api_key="segredo"),
            alias="api_publica_tjac",
            query_payload={"size": 10},
        )

    assert URL_TJAC in caplog.text
    assert "Response Status Code: 200" in caplog.text
    assert "segredo" not in caplog.text


# ---------------------------------------------------------------------------
# listar_processos e contar_processos
# ---------------------------------------------------------------------------


@responses.activate
def test_429_passageiro_nao_interrompe_a_coleta(esperas):
    responses.add(responses.POST, URL_TJAC, json=_pagina(1), status=200)
    responses.add(responses.POST, URL_TJAC, json=CORPO_429, status=429)
    responses.add(responses.POST, URL_TJAC, json=_pagina(2, tamanho=5), status=200)

    df = _scraper().listar_processos(tribunal="TJAC", tamanho_pagina=10)

    assert len(df) == 15
    assert esperas == [2.0]


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_429_esgotado_chega_ao_erro_parcial_como_causa():
    responses.add(responses.POST, URL_TJAC, json=_pagina(1), status=200)
    for _ in range(3):
        responses.add(responses.POST, URL_TJAC, json=CORPO_429, status=429)

    with pytest.raises(ColetaParcialError) as exc_info:
        _scraper().listar_processos(tribunal="TJAC", tamanho_pagina=10)

    erro = exc_info.value
    causa = erro.falhas[0][2]
    assert isinstance(causa, RetryExhaustedError)
    assert causa.status_code == 429
    assert erro.__cause__ is causa
    assert "página 2" in str(erro)
    assert "Causa: HTTP 429 em todas as 3 tentativas." in str(erro)
    assert len(erro.resultado) == 10


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_status_nao_repetivel_chega_ao_erro_parcial_com_a_resposta():
    responses.add(responses.POST, URL_TJAC, json={"error": "chave inválida"}, status=401)

    with pytest.raises(ColetaParcialError) as exc_info:
        _scraper().listar_processos(tribunal="TJAC")

    erro = exc_info.value
    causa = erro.falhas[0][2]
    assert isinstance(causa, requests.HTTPError)
    assert causa.response.status_code == 401
    assert erro.__cause__ is causa
    assert "Causa: HTTP 401.; A chave padrão do juscraper foi recusada pelo CNJ" in str(erro)


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_401_interrompe_a_coleta_nos_aliases_seguintes():
    """Antes, o 401 virava falha do alias e a coleta seguia, recusada, em todos os outros."""
    url = f"{DatajudScraper.BASE_API_URL}/api_publica_{{}}/_search"
    responses.add(responses.POST, url.format("tjac"), json=_pagina(1, tamanho=2, total=2))
    responses.add(responses.POST, url.format("tjal"), json={"error": "chave inválida"}, status=401)
    responses.add(responses.POST, url.format("tjap"), json=_pagina(1, tamanho=2, total=2))
    responses.add(responses.POST, url.format("tjam"), json=_pagina(1, tamanho=2, total=2))
    cnjs = [f"0000001-23.2024.8.{codigo}.0001" for codigo in ("01", "02", "03", "04")]

    with pytest.raises(ColetaParcialError) as exc_info:
        _scraper().listar_processos(numero_processo=cnjs, tamanho_pagina=10)

    erro = exc_info.value
    assert [chamada.request.url for chamada in responses.calls] == [url.format("tjac"), url.format("tjal")]
    assert len(erro.resultado) == 2
    ((*_, causa),) = erro.falhas
    assert isinstance(causa, requests.HTTPError)
    assert causa.response.status_code == 401
    assert (
        "HTTP 401 (chave da API recusada): alias(es) não consultado(s): 'api_publica_tjap', 'api_publica_tjam'; "
        "A chave padrão do juscraper foi recusada pelo CNJ"
    ) in str(erro)


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_401_depois_de_outra_falha_e_a_causa_do_erro():
    """A causa do erro é o 401 que encerrou a coleta, não a falha do alias anterior.

    No último alias, nenhum fica sem consulta, e a mensagem não lista nenhum.
    """
    url = f"{DatajudScraper.BASE_API_URL}/api_publica_{{}}/_search"
    responses.add(responses.POST, url.format("tjac"), body=requests.ConnectionError("recusada"))
    responses.add(responses.POST, url.format("tjal"), json={"error": "chave inválida"}, status=401)
    cnjs = [f"0000001-23.2024.8.{codigo}.0001" for codigo in ("01", "02")]

    with pytest.raises(ColetaParcialError) as exc_info:
        _scraper().listar_processos(numero_processo=cnjs, tamanho_pagina=10)

    erro = exc_info.value
    assert [type(causa) for *_, causa in erro.falhas] == [requests.ConnectionError, requests.HTTPError]
    assert erro.__cause__ is erro.falhas[1][2]
    assert "Causa: HTTP 401.; A chave padrão do juscraper foi recusada pelo CNJ" in str(erro)


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_chave_padrao_invalidada_diz_o_que_fazer():
    """O 401 da chave que o CNJ invalidou em 09/12/2026 dizia só ``Causa: HTTP 401.``.

    A mensagem passa a dizer que a chave foi recusada, com o motivo do CNJ, onde
    está a chave vigente e como passá-la.
    """
    responses.add(responses.POST, URL_TJDFT, body=CORPO_CHAVE_INVALIDADA, status=401,
                  content_type="application/json")

    with pytest.raises(ColetaParcialError) as exc_info:
        _scraper().listar_processos(tribunal="TJDFT", paginas=1, tamanho_pagina=10)

    erro = exc_info.value
    assert isinstance(erro.__cause__, requests.HTTPError)
    assert erro.__cause__.response.status_code == 401
    assert str(erro).endswith(
        f"A chave padrão do juscraper foi recusada pelo CNJ (HTTP 401: {MOTIVO_CHAVE_INVALIDADA}). O CNJ troca a "
        f"chave pública da API de tempos em tempos e publica a vigente em {WIKI_DA_CHAVE}; passe-a em "
        "jus.scraper('datajud', api_key='<chave>')."
    )


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_chave_passada_recusada_diz_que_foi_a_do_api_key():
    responses.add(responses.POST, URL_TJDFT, body=CORPO_CHAVE_INVALIDADA, status=401,
                  content_type="application/json")

    with pytest.raises(ColetaParcialError) as exc_info:
        DatajudScraper(verbose=0, sleep_time=0.0, api_key="outra").listar_processos(tribunal="TJDFT")

    assert f"A chave passada em api_key= foi recusada pelo CNJ (HTTP 401: {MOTIVO_CHAVE_INVALIDADA})" in str(
        exc_info.value
    )


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_401_sem_corpo_json_explica_a_chave_sem_o_motivo():
    responses.add(responses.POST, URL_TJDFT, body="<html>Unauthorized</html>", status=401)

    with pytest.raises(ColetaParcialError) as exc_info:
        _scraper().listar_processos(tribunal="TJDFT")

    assert "A chave padrão do juscraper foi recusada pelo CNJ (HTTP 401). O CNJ troca" in str(exc_info.value)


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_contar_processos_anota_o_que_fazer_com_a_chave_invalidada():
    responses.add(responses.POST, URL_TJDFT, body=CORPO_CHAVE_INVALIDADA, status=401,
                  content_type="application/json")

    with pytest.raises(requests.HTTPError) as exc_info:
        _scraper().contar_processos(tribunal="TJDFT")

    assert exc_info.value.response.status_code == 401
    (nota,) = exc_info.value.__notes__
    assert nota.startswith(f"A chave padrão do juscraper foi recusada pelo CNJ (HTTP 401: {MOTIVO_CHAVE_INVALIDADA})")
    assert WIKI_DA_CHAVE in nota


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_timeout_chega_ao_erro_parcial_como_causa():
    responses.add(responses.POST, URL_TJAC, body=requests.ReadTimeout("lento"))

    with pytest.raises(ColetaParcialError) as exc_info:
        _scraper().listar_processos(tribunal="TJAC", tamanho_pagina=100)

    assert isinstance(exc_info.value.__cause__, requests.ReadTimeout)
    assert "Causa: timeout. Reduza o recorte" in str(exc_info.value)
    assert "aumente o timeout com politica=" in str(exc_info.value)


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_timeout_de_conexao_nao_leva_a_dica_de_timeout():
    # ``ConnectTimeout`` herda de ``Timeout`` e de ``ConnectionError``: é falha
    # de conexão, e reduzir o recorte ou aumentar o timeout de leitura não ajuda.
    responses.add(responses.POST, URL_TJAC, body=requests.ConnectTimeout("sem rota"))
    responses.add(responses.POST, URL_TJAC, body=requests.ConnectTimeout("sem rota"))

    with pytest.raises(ColetaParcialError) as exc_info:
        _scraper().listar_processos(tribunal="TJAC", tamanho_pagina=100)

    assert isinstance(exc_info.value.__cause__, requests.ConnectTimeout)
    assert str(exc_info.value).endswith("Causa: ConnectTimeout: sem rota.")


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_corpo_que_nao_e_json_no_meio_da_paginacao_chega_ao_erro_parcial():
    responses.add(responses.POST, URL_TJAC, json=_pagina(1), status=200)
    responses.add(responses.POST, URL_TJAC, body=CORPO_HTML, status=200, content_type=HTML)

    with pytest.raises(ColetaParcialError) as exc_info:
        _scraper().listar_processos(tribunal="TJAC", tamanho_pagina=10)

    erro = exc_info.value
    causa = erro.falhas[0][2]
    assert isinstance(causa, InvalidJSONResponseError)
    assert erro.__cause__ is causa
    assert causa.url == URL_TJAC
    assert "página 2" in str(erro)
    assert "10 registro(s) recebido(s) de 15" in str(erro)
    assert f"Início do corpo: {CORPO_HTML!r}" in str(erro)
    assert len(erro.resultado) == 10


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_corpo_que_nao_e_json_na_primeira_pagina_sobe_com_o_contexto():
    responses.add(responses.POST, URL_TJAC, body=CORPO_HTML, status=200, content_type=HTML)

    with pytest.raises(ColetaParcialError) as exc_info:
        _scraper().listar_processos(tribunal="TJAC", tamanho_pagina=10)

    erro = exc_info.value
    assert isinstance(erro.__cause__, InvalidJSONResponseError)
    assert [causa for *_, causa in erro.falhas] == [erro.__cause__]
    assert "página 1" in str(erro)
    assert "nenhum registro recebido" in str(erro)
    assert URL_TJAC in str(erro)
    assert erro.resultado.empty


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_contar_processos_marca_json_invalido_no_corpo_que_nao_e_json():
    """A contagem segue para o tribunal seguinte, como com o ``requests.JSONDecodeError`` de antes."""
    responses.add(responses.POST, URL_TJAC, body=CORPO_HTML, status=200, content_type=HTML)
    responses.add(responses.POST, URL_TJAL, json=_pagina(1, tamanho=0), status=200)

    cnjs = [f"0000001-23.2024.8.{codigo}.0001" for codigo in ("01", "02")]

    df = _scraper().contar_processos(numero_processo=cnjs)

    assert df["error"].tolist() == ["json_invalido", None]
    assert df["count"].isna().tolist() == [True, False]


@responses.activate
def test_contar_processos_repete_429_passageiro(esperas):
    responses.add(responses.POST, URL_TJAC, json=CORPO_429, status=429)
    responses.add(responses.POST, URL_TJAC, json=_pagina(1, tamanho=0), status=200)

    linha = _scraper().contar_processos(tribunal="TJAC").iloc[0]

    assert (linha["count"], linha["error"]) == (15, None)
    assert esperas == [2.0]


@responses.activate
@pytest.mark.usefixtures("esperas")
def test_contar_processos_informa_o_status_que_sobra():
    for _ in range(3):
        responses.add(responses.POST, URL_TJAC, json=CORPO_429, status=429)

    linha = _scraper().contar_processos(tribunal="TJAC").iloc[0]

    assert linha["count"] is pd.NA
    assert linha["error"] == "retry_esgotado_429"
