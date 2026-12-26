"""Testes de ``juscraper.core.http.HTTPScraper._request_with_retry``.

Inclui os casos canônicos da issue #185 (validação de ``session=`` na fronteira).
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import ClassVar

import numpy as np
import pytest
import requests
import responses
from urllib3 import HTTPConnectionPool
from urllib3.connection import HTTPConnection
from urllib3.exceptions import ConnectTimeoutError, MaxRetryError, NewConnectionError, ProtocolError

import juscraper as jus
from juscraper.core.exceptions import InvalidJSONResponseError, RetryExhaustedError
from juscraper.core.failures import motivo_falha
from juscraper.core.http import (
    DEFAULT_POLICY,
    RETRYABLE_STATUSES,
    USER_AGENT_DO_JUSCRAPER,
    HTTPScraper,
    RequestPolicy,
    conexao_fechada_pelo_servidor,
    requisitar_pelo_raspador,
)
from tests._helpers import (
    ConexaoLocal,
    corpo_json_enviado,
    perfis_efetivos,
    queda_do_keep_alive,
    responder_com,
    resposta_falsa,
    servidor_local,
)

URL = "https://example.test/api"


class _Probe(HTTPScraper):
    """Subclasse mínima de HTTPScraper só para instanciar nos testes."""


@pytest.fixture
def probe(mocker):
    mocker.patch("juscraper.core.http.time.sleep")
    return _Probe()


@responses.activate
def test_request_with_retry_200_immediate(probe, mocker):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    resp = requisitar_pelo_raspador(probe)("GET", URL)

    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    sleep_spy.assert_not_called()


@responses.activate
def test_request_with_retry_429_with_retry_after(probe, mocker):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=429, headers={"Retry-After": "0.1"})
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    resp = requisitar_pelo_raspador(probe)("GET", URL)

    assert resp.status_code == 200
    sleep_spy.assert_called_once_with(0.1)


@responses.activate
def test_request_with_retry_5xx_with_backoff(probe, mocker):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=503)
    responses.add(responses.GET, URL, status=503)
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    resp = requisitar_pelo_raspador(probe)("GET", URL)

    assert resp.status_code == 200
    waits = [c.args[0] for c in sleep_spy.call_args_list]
    assert waits == [2.0, 4.0]


@responses.activate
def test_request_with_retry_exhausted(probe):
    for _ in range(3):
        responses.add(responses.GET, URL, status=503)

    with pytest.raises(RetryExhaustedError) as exc:
        requisitar_pelo_raspador(probe)("GET", URL)

    assert exc.value.status_code == 503
    assert exc.value.attempts == 3


@responses.activate
def test_status_acima_de_599_nao_se_repete(probe, mocker):
    """O ``raise_for_status`` não levanta nele, que também não está entre os que se repetem."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=999)

    with pytest.raises(RetryExhaustedError) as exc:
        requisitar_pelo_raspador(probe)("GET", URL)

    assert (exc.value.status_code, exc.value.attempts) == (999, 1)
    assert len(responses.calls) == 1
    sleep_spy.assert_not_called()


def test_request_with_retry_invalid_session_raises_typeerror(probe):
    with pytest.raises(TypeError, match=r"session deve ser requests\.Session, recebido str"):
        requisitar_pelo_raspador(probe)("GET", URL, session="oops")


@responses.activate
def test_request_with_retry_session_none_uses_self_session(probe, mocker):
    spy = mocker.spy(probe.session, "request")
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(probe)("GET", URL, session=None)

    assert spy.call_count == 1


@responses.activate
def test_request_with_retry_session_override(probe, mocker):
    self_spy = mocker.spy(probe.session, "request")
    override = requests.Session()
    override_spy = mocker.spy(override, "request")
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(probe)("GET", URL, session=override)

    assert override_spy.call_count == 1
    assert self_spy.call_count == 0


@responses.activate
def test_request_with_retry_retry_after_invalid_falls_back(probe, mocker):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=503, headers={"Retry-After": "banana"})
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(probe)("GET", URL)

    sleep_spy.assert_called_once_with(2.0)


@responses.activate
def test_request_with_retry_4xx_no_retry(probe):
    responses.add(responses.GET, URL, status=404)
    responses.add(responses.GET, URL, status=200)

    with pytest.raises(requests.HTTPError):
        requisitar_pelo_raspador(probe)("GET", URL)


@responses.activate
def test_request_with_retry_403_with_backoff(probe, mocker):
    """403 e retryable (WAF do TJSP eSAJ, #233) e usa o mesmo backoff de 5xx."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=403)
    responses.add(responses.GET, URL, status=403)
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    resp = requisitar_pelo_raspador(probe)("GET", URL)

    assert resp.status_code == 200
    waits = [c.args[0] for c in sleep_spy.call_args_list]
    assert waits == [2.0, 4.0]


@responses.activate
def test_request_with_retry_403_exhausted(probe, mocker):
    """403 persistente esgota ``max_retries`` em ``RetryExhaustedError`` (nao ``HTTPError``)."""
    mocker.patch("juscraper.core.http.time.sleep")
    for _ in range(3):
        responses.add(responses.GET, URL, status=403)

    with pytest.raises(RetryExhaustedError) as exc:
        requisitar_pelo_raspador(probe)("GET", URL)

    assert exc.value.status_code == 403
    assert exc.value.attempts == 3


@responses.activate
def test_request_with_retry_403_with_retry_after(probe, mocker):
    """403 tambem respeita ``Retry-After`` numerico (mesmo branch de 429/5xx)."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=403, headers={"Retry-After": "0.5"})
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    resp = requisitar_pelo_raspador(probe)("GET", URL)

    assert resp.status_code == 200
    sleep_spy.assert_called_once_with(0.5)


@responses.activate
def test_request_with_retry_max_retries_param(probe, mocker):
    mocker.patch("juscraper.core.http.time.sleep")
    for _ in range(2):
        responses.add(responses.GET, URL, status=503)

    with pytest.raises(RetryExhaustedError) as exc:
        requisitar_pelo_raspador(probe)("GET", URL, max_retries=2)

    assert exc.value.attempts == 2


@pytest.mark.parametrize("sigla", sorted(jus._SCRAPERS))  # noqa: SLF001 - não há lista pública das siglas
def test_construtor_recusa_argumento_desconhecido(sigla):
    # Antes, o ``HTTPScraper`` guardava o nome errado em ``self.args``, sem efeito e sem aviso.
    with pytest.raises(TypeError, match="'sleep_tim'"):
        jus.scraper(sigla, sleep_tim=0)


def test_recusa_lista_os_argumentos_e_aponta_politica_quando_ha_perfis():
    with pytest.raises(TypeError, match=r"^_Probe\(\) não aceita o\(s\) argumento\(s\) 'max_retries', 'proxy'\.$"):
        _Probe(max_retries=0, proxy="http://localhost")
    # ``max_retries`` é campo de perfil: no raspador com perfis, a mensagem diz onde ajustá-lo.
    with pytest.raises(TypeError, match=r"'max_retries'.*politica="):
        jus.scraper("stf", max_retries=0)
    with pytest.raises(TypeError, match=r"'proxy'\.$"):
        jus.scraper("stf", proxy="http://localhost")


def test_init_sets_user_agent_and_session():
    probe = _Probe()
    assert isinstance(probe.session, requests.Session)
    assert "juscraper" in probe.session.headers.get("User-Agent", "")
    assert probe.sleep_time == 1.0


def test_configure_session_hook_called():
    spy_calls: list = []

    class _ProbeWithHook(HTTPScraper):
        def _configure_session(self, session):
            spy_calls.append(session)

    instance = _ProbeWithHook()
    assert spy_calls == [instance.session]


@responses.activate
def test_request_with_retry_post_forwards_body(probe):
    """POST encaminha ``json=`` via ``**kwargs`` para ``session.request``."""
    captured: dict = {}

    def _callback(request):
        captured["body"] = request.body
        captured["method"] = request.method
        return (200, {}, '{"ok": true}')

    responses.add_callback(responses.POST, URL, callback=_callback, content_type="application/json")

    resp = requisitar_pelo_raspador(probe)("POST", URL, json={"x": 1})

    assert resp.status_code == 200
    assert captured["method"] == "POST"
    assert captured["body"] == b'{"x": 1}'


@responses.activate
def test_request_with_retry_negative_retry_after_clamped(probe, mocker):
    """``Retry-After: -5`` é tolerado (clamp em 0) em vez de explodir em ``time.sleep``."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=503, headers={"Retry-After": "-5"})
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(probe)("GET", URL)

    sleep_spy.assert_called_once_with(0.0)


@responses.activate
@pytest.mark.parametrize("cabecalho", ["inf", "-inf", "nan", "Infinity"])
def test_retry_after_nao_finito_cai_no_backoff(probe, mocker, cabecalho):
    """``float`` aceita ``inf`` e ``nan``, que levantavam no ``time.sleep``."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=503, headers={"Retry-After": cabecalho})
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(probe)("GET", URL)

    sleep_spy.assert_called_once_with(2.0)


@responses.activate
def test_retry_after_acima_do_teto_espera_o_teto(probe, mocker):
    """``Retry-After: 86400`` prendia a coleta por um dia."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=429, headers={"Retry-After": "86400"})
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(probe)("GET", URL)

    sleep_spy.assert_called_once_with(300.0)


@responses.activate
def test_max_retry_after_ajustavel_na_politica(mocker):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=429, headers={"Retry-After": "120"})
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(_ProbeBackoff(politica={"lento": {"max_retry_after": 30}}))("GET", URL, perfil="lento")

    sleep_spy.assert_called_once_with(30.0)


@pytest.mark.parametrize("valor", ["false", 1, None])
def test_request_policy_recusa_expect_json_que_nao_e_bool(valor):
    """``"false"`` é verdadeiro: sem a checagem, ligaria a validação de JSON em silêncio."""
    with pytest.raises(ValueError, match=rf"expect_json deve ser bool, recebido {re.escape(repr(valor))}"):
        RequestPolicy(expect_json=valor)


@pytest.mark.parametrize("valor", [0, -1, "300", True, float("inf"), float("nan")])
def test_request_policy_recusa_max_retry_after_invalido(valor):
    with pytest.raises(ValueError, match=rf"max_retry_after deve ser .*recebido {re.escape(repr(valor))}"):
        RequestPolicy(max_retry_after=valor)


def test_request_with_retry_invalid_max_retries(probe):
    with pytest.raises(ValueError, match=r"max_retries deve ser um inteiro >= 1, recebido 0"):
        requisitar_pelo_raspador(probe)("GET", URL, max_retries=0)


@responses.activate
def test_request_with_retry_200_invalid_json_no_retry(probe, mocker):
    """200 com body invalido nao retenta — caller chama ``.json()`` e ``ValueError`` propaga.

    Documenta a mudanca herdada pelo refactor #194: o ``_fetch_page`` antigo
    de TJAP/TJES capturava ``ValueError`` no laco de retry, mas o
    ``_request_with_retry`` so retry-a 429/5xx — entao body invalido em 200
    propaga ``ValueError`` na primeira ocorrencia. Refs #202.
    """
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, body="not-json", status=200, content_type="application/json")

    resp = requisitar_pelo_raspador(probe)("GET", URL)

    assert resp.status_code == 200
    sleep_spy.assert_not_called()
    with pytest.raises(requests.JSONDecodeError):
        resp.json()


@responses.activate
def test_request_with_retry_expect_json_retries_empty_body(mocker):
    """``expect_json=True`` trata 200 com corpo vazio como transitório e retenta. Refs #275."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, body="", status=200)
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    resp = requisitar_pelo_raspador(_ProbeJson())("GET", URL, perfil="api")

    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    sleep_spy.assert_called_once_with(2.0)


@responses.activate
def test_request_with_retry_expect_json_exhausted_raises_invalid_json(mocker):
    """Corpo vazio persistente com ``expect_json=True`` levanta ``InvalidJSONResponseError``. Refs #275."""
    mocker.patch("juscraper.core.http.time.sleep")
    for _ in range(3):
        responses.add(responses.GET, URL, body="", status=200)

    with pytest.raises(InvalidJSONResponseError) as exc:
        requisitar_pelo_raspador(_ProbeJson())("GET", URL, perfil="api")

    assert exc.value.status_code == 200
    assert exc.value.attempts == 3
    assert exc.value.url == URL


@responses.activate
def test_request_with_retry_expect_json_default_off_does_not_retry(probe, mocker):
    """Sem ``expect_json``, 200 com corpo inválido não retenta (default preservado, #202)."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, body="not-json", status=200, content_type="application/json")

    resp = requisitar_pelo_raspador(probe)("GET", URL)

    assert resp.status_code == 200
    sleep_spy.assert_not_called()
    with pytest.raises(requests.JSONDecodeError):
        resp.json()


class _SentinelError(Exception):
    """Erro de teste levantado pelo callback ``on_response``."""


@responses.activate
def test_request_with_retry_on_response_short_circuits_retry(probe, mocker):
    """Um ``on_response`` que levanta curto-circuita o retry de status retryable.

    403 está em ``RETRYABLE_STATUSES``; sem o callback, seria retentado até
    ``RetryExhaustedError``. Com o callback levantando, a exceção propaga na
    primeira resposta — é como o ``_trf`` transforma o 403 do Akamai em
    ``BotChallengeBlockedError`` sem gastar tentativas num bloqueio session-wide.
    """
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    # Só uma resposta registrada: se houvesse retry, o responses levantaria
    # ConnectionError por falta de mock para a 2a tentativa.
    responses.add(responses.GET, URL, status=403)

    def _raise(resp):
        if resp.status_code == 403:
            raise _SentinelError

    with pytest.raises(_SentinelError):
        requisitar_pelo_raspador(probe)("GET", URL, on_response=_raise)

    assert len(responses.calls) == 1
    sleep_spy.assert_not_called()


@responses.activate
def test_request_with_retry_on_response_noop_lets_flow_proceed(probe, mocker):
    """Um ``on_response`` que não levanta deixa o fluxo normal (retry/return) seguir."""
    mocker.patch("juscraper.core.http.time.sleep")
    seen: list[int] = []
    responses.add(responses.GET, URL, status=503)
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    resp = requisitar_pelo_raspador(probe)("GET", URL, on_response=lambda r: seen.append(r.status_code))

    assert resp.status_code == 200
    # O callback viu as duas respostas (503 transitório, depois 200).
    assert seen == [503, 200]


@responses.activate
def test_kwargs_da_tentativa_montam_cada_tentativa(probe):
    """Cada tentativa leva os kwargs que o gancho monta para ela, por cima dos da chamada."""
    responses.add(responses.POST, URL, status=503)
    responses.add(responses.POST, URL, status=503)
    responses.add(responses.POST, URL, json={"ok": True})

    resp = requisitar_pelo_raspador(probe)(
        "POST", URL, json={"token": "fixo"}, kwargs_da_tentativa=lambda n: {"json": {"token": f"t{n}"}},
    )

    assert resp.status_code == 200
    assert [corpo_json_enviado(c.request)["token"] for c in responses.calls] == ["t1", "t2", "t3"]


# --- Política de requisição por perfil -------------------------------------


class _ProbeComPerfis(HTTPScraper):
    """Scraper com perfis declarados, como PDPJ/JusBR farão."""

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "listagem": RequestPolicy(timeout=60),
        "documento": RequestPolicy(
            timeout=30,
            max_retries=4,
            retryable_statuses=frozenset({429, 503}),
            retry_on_timeout=True,
        ),
    }


@pytest.fixture
def probe_perfis(mocker):
    mocker.patch("juscraper.core.http.time.sleep")
    return _ProbeComPerfis()


def test_default_policy_values():
    """Default da chamada sem perfil: timeout de 60 s, que dá prazo total ao pedido."""
    assert RequestPolicy(
        timeout=60.0,
        max_retries=3,
        base_backoff=2.0,
        retryable_statuses=RETRYABLE_STATUSES,
        retry_on_timeout=False,
        retry_on_connection_error=False,
    ) == DEFAULT_POLICY


def test_politica_merges_only_passed_fields():
    probe = _ProbeComPerfis(politica={"documento": {"timeout": 10}})

    doc = perfis_efetivos(probe)["documento"]
    assert doc.timeout == 10
    assert doc.max_retries == 4
    assert doc.retryable_statuses == frozenset({429, 503})
    assert doc.retry_on_timeout is True
    assert perfis_efetivos(probe)["listagem"] == _ProbeComPerfis.perfis_http["listagem"]


def test_politica_does_not_mutate_class_profiles():
    _ProbeComPerfis(politica={"documento": {"timeout": 10}})
    assert _ProbeComPerfis.perfis_http["documento"].timeout == 30


def test_politica_coerces_statuses_to_frozenset():
    probe = _ProbeComPerfis(politica={"documento": {"retryable_statuses": [500]}})
    assert perfis_efetivos(probe)["documento"].retryable_statuses == frozenset({500})


def test_politica_on_scraper_without_profiles_raises():
    with pytest.raises(ValueError, match="não declara perfis HTTP"):
        _Probe(politica={"documento": {"timeout": 10}})


def test_politica_unknown_profile_raises():
    with pytest.raises(ValueError, match=r"Perfil HTTP desconhecido.*'inexistente'"):
        _ProbeComPerfis(politica={"inexistente": {"timeout": 10}})


def test_politica_unknown_field_raises():
    with pytest.raises(ValueError, match=r"Campo.*desconhecido.*'tempo'"):
        _ProbeComPerfis(politica={"documento": {"tempo": 10}})


def test_politica_invalid_max_retries_raises():
    with pytest.raises(ValueError, match=r"max_retries deve ser um inteiro >= 1, recebido 0"):
        _ProbeComPerfis(politica={"documento": {"max_retries": 0}})


@pytest.mark.parametrize(
    ("campo", "valor"),
    # Sem a validação, todos passavam no construtor e só estouravam no primeiro
    # status retentável: ``range(True)`` dá uma tentativa só, ``range(2.5)`` e
    # ``"2" ** 1`` levantam ``TypeError`` no meio da coleta.
    [
        ("max_retries", True), ("max_retries", 2.5), ("max_retries", "3"), ("max_retries", -1),
        ("base_backoff", True), ("base_backoff", "2"), ("base_backoff", 0), ("base_backoff", -1.0),
        ("base_backoff", float("inf")), ("base_backoff", float("nan")),
    ],
)
def test_request_policy_recusa_tentativas_ou_backoff_invalido(campo, valor):
    with pytest.raises(ValueError, match=rf"{campo} deve ser .*recebido {re.escape(repr(valor))}"):
        RequestPolicy(**{campo: valor})
    # O mesmo vale para o ajuste por ``politica=`` e, no ``max_retries``, para o kwarg por chamada.
    with pytest.raises(ValueError, match=rf"{campo} deve ser"):
        _ProbeComPerfis(politica={"documento": {campo: valor}})
    if campo == "max_retries":
        with pytest.raises(ValueError, match=rf"{campo} deve ser"):
            requisitar_pelo_raspador(_ProbeComPerfis())("GET", URL, max_retries=valor)


def test_request_policy_aceita_backoff_inteiro_e_fracionario():
    assert RequestPolicy(max_retries=1, base_backoff=1).base_backoff == 1
    assert RequestPolicy(base_backoff=2.5).base_backoff == 2.5


def test_request_policy_aceita_escalares_do_numpy():
    # Política lida de planilha ou DataFrame traz escalares do numpy, que
    # funcionavam antes da validação; ``numpy.bool_`` continua recusado.
    politica = RequestPolicy(max_retries=np.int64(5), base_backoff=np.float64(2.5))
    assert (politica.max_retries, politica.base_backoff) == (5, 2.5)
    with pytest.raises(ValueError, match="max_retries deve ser"):
        RequestPolicy(max_retries=np.True_)  # type: ignore[arg-type]  # entrada inválida de propósito


@pytest.mark.parametrize(
    "timeout",
    # Sem a validação no core, o JusBR e a PDPJ aceitavam todos na construção,
    # e o erro só vinha do ``requests`` na primeira requisição.
    [
        -1, 0, "10", True, float("inf"), float("nan"), [5], (5, -1), (5, "x"), ((1, 2), 3),
        pytest.param(10**400, id="10**400"),
    ],
)
def test_request_policy_recusa_timeout_invalido(timeout):
    with pytest.raises(ValueError, match=rf"timeout deve ser .*recebido {re.escape(repr(timeout))}"):
        RequestPolicy(timeout=timeout)
    with pytest.raises(ValueError, match="timeout deve ser"):
        _ProbeComPerfis(politica={"documento": {"timeout": timeout}})


@pytest.mark.parametrize(
    ("timeout", "esperado"),
    [(None, None), (10, 10), (2.5, 2.5), (np.float64(10), 10), ((5, 30), (5, 30)), ([5, 30], (5, 30)),
     ((5, None), (5, None))],
)
def test_request_policy_aceita_timeout_do_requests(timeout, esperado):
    assert RequestPolicy(timeout=timeout).timeout == esperado


@pytest.mark.parametrize("valor", [0, -1, "300", True, float("inf"), float("nan")])
def test_request_policy_recusa_max_backoff_invalido(valor):
    with pytest.raises(ValueError, match=rf"max_backoff deve ser .*recebido {re.escape(repr(valor))}"):
        RequestPolicy(max_backoff=valor)


def test_espera_e_exponencial_ate_o_teto():
    politica = RequestPolicy(base_backoff=10, max_backoff=50)
    assert [politica.espera(t) for t in (1, 2, 3)] == [10, 50, 50]
    # O default de 300 s não muda as esperas de 2 e 4 s dos defaults.
    assert [DEFAULT_POLICY.espera(t) for t in (1, 2)] == [2.0, 4.0]
    assert DEFAULT_POLICY.max_backoff == 300


@responses.activate
def test_base_backoff_enorme_espera_o_teto_sem_estourar(mocker):
    """``1e200 ** 2`` levantava ``OverflowError`` no segundo recuo, no meio da coleta."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=503)
    responses.add(responses.GET, URL, status=503)
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(_ProbeBackoff(politica={"lento": {"base_backoff": 1e200}}))("GET", URL, perfil="lento")

    assert [c.args[0] for c in sleep_spy.call_args_list] == [300.0, 300.0]


def test_base_backoff_enorme_no_retry_de_rede_espera_o_teto(mocker):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    probe = _ProbeBackoff(politica={"lento": {"base_backoff": 1e200, "max_backoff": 7}})
    ok = resposta_falsa()
    mocker.patch.object(probe.session, "request", side_effect=[requests.ReadTimeout(), requests.ReadTimeout(), ok])

    requisitar_pelo_raspador(probe)("GET", URL, perfil="lento")

    assert [c.args[0] for c in sleep_spy.call_args_list] == [7.0, 7.0]


def test_request_unknown_profile_raises(probe_perfis):
    with pytest.raises(ValueError, match=r"Perfil HTTP desconhecido.*'inexistente'"):
        requisitar_pelo_raspador(probe_perfis)("GET", URL, perfil="inexistente")


def test_request_profile_on_scraper_without_profiles_raises(probe):
    with pytest.raises(ValueError, match="Perfil HTTP desconhecido"):
        requisitar_pelo_raspador(probe)("GET", URL, perfil="documento")


@responses.activate
def test_profile_timeout_reaches_session_request(probe_perfis, mocker):
    spy = mocker.spy(probe_perfis.session, "request")
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(probe_perfis)("GET", URL, perfil="documento")

    assert spy.call_args.kwargs["timeout"] == 30
    assert "perfil" not in spy.call_args.kwargs


@responses.activate
def test_no_profile_injects_default_timeout(probe_perfis, mocker):
    spy = mocker.spy(probe_perfis.session, "request")
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(probe_perfis)("GET", URL)

    assert spy.call_args.kwargs["timeout"] == 60.0


@responses.activate
def test_explicit_timeout_beats_profile(probe_perfis, mocker):
    spy = mocker.spy(probe_perfis.session, "request")
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(probe_perfis)("GET", URL, perfil="documento", timeout=5)

    assert spy.call_args.kwargs["timeout"] == 5


@responses.activate
def test_explicit_max_retries_beats_profile(probe_perfis):
    for _ in range(4):
        responses.add(responses.GET, URL, status=503)

    with pytest.raises(RetryExhaustedError) as exc:
        requisitar_pelo_raspador(probe_perfis)("GET", URL, perfil="documento", max_retries=2)

    assert exc.value.attempts == 2


@responses.activate
def test_profile_max_retries_used(probe_perfis):
    for _ in range(4):
        responses.add(responses.GET, URL, status=503)

    with pytest.raises(RetryExhaustedError) as exc:
        requisitar_pelo_raspador(probe_perfis)("GET", URL, perfil="documento")

    assert exc.value.attempts == 4


@responses.activate
def test_profile_retryable_statuses_drop_403(probe_perfis, mocker):
    """No perfil que tira o 403 dos retentáveis, ele vira ``HTTPError`` na primeira resposta."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=403)
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    with pytest.raises(requests.HTTPError):
        requisitar_pelo_raspador(probe_perfis)("GET", URL, perfil="documento")

    assert len(responses.calls) == 1
    sleep_spy.assert_not_called()


@pytest.mark.parametrize(
    ("exc_cls", "perfil"),
    [
        (requests.ReadTimeout, {"retry_on_timeout": True}),
        (requests.ConnectionError, {"retry_on_connection_error": True}),
        (requests.ConnectTimeout, {"retry_on_connection_error": True}),
        (requests.exceptions.ChunkedEncodingError, {"retry_on_connection_error": True}),
    ],
)
def test_network_error_retried_when_enabled(mocker, exc_cls, perfil):
    class _P(HTTPScraper):
        perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {"p": RequestPolicy(**perfil)}

    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    probe = _P()
    ok = resposta_falsa()
    mocker.patch.object(probe.session, "request", side_effect=[exc_cls(), exc_cls(), ok])

    resp = requisitar_pelo_raspador(probe)("GET", URL, perfil="p")

    assert resp is ok
    assert [c.args[0] for c in sleep_spy.call_args_list] == [2.0, 4.0]


@pytest.mark.parametrize(
    ("exc_cls", "perfil"),
    [
        (requests.ReadTimeout, {"retry_on_connection_error": True}),
        (requests.ConnectionError, {"retry_on_timeout": True}),
        (requests.ConnectTimeout, {"retry_on_timeout": True}),
        (requests.ReadTimeout, None),
        (requests.ConnectionError, None),
        (requests.exceptions.ChunkedEncodingError, {"retry_on_timeout": True}),
    ],
)
def test_network_error_not_retried_when_disabled(mocker, exc_cls, perfil):
    class _P(HTTPScraper):
        perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {"p": RequestPolicy(**perfil)} if perfil else {}

    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    probe = _P()
    request = mocker.patch.object(probe.session, "request", side_effect=exc_cls())

    with pytest.raises(exc_cls):
        requisitar_pelo_raspador(probe)("GET", URL, perfil="p" if perfil else None)

    assert request.call_count == 1
    sleep_spy.assert_not_called()


_CABECALHO_CHUNKED = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n"


def test_queda_no_meio_do_corpo_real_e_retentada(mocker):
    """Uma resposta truncada de verdade levanta ``ChunkedEncodingError`` dentro de ``session.request``.

    O teste com ``side_effect`` acima não prova que o ``requests`` lê o corpo
    dentro de ``session.request``; este usa um socket local e uma sessão real.
    """
    class _P(HTTPScraper):
        perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
            "p": RequestPolicy(timeout=5, retry_on_connection_error=True, expect_json=True),
        }

    mocker.patch("juscraper.core.http.time.sleep")
    # A 1ª resposta cai no meio do corpo; a 2ª vem inteira.
    atendimentos = (
        responder_com(_CABECALHO_CHUNKED + b"5\r\n{\"ok\"\r\n"),
        responder_com(_CABECALHO_CHUNKED + b"2\r\n{}\r\n0\r\n\r\n"),
    )

    with servidor_local(*atendimentos) as servidor:
        resp = requisitar_pelo_raspador(_P())("GET", servidor.url, perfil="p")

    assert resp.json() == {}
    assert len(servidor.pedidos) == 2


def test_corpo_comprimido_corrompido_nao_e_retentado(mocker):
    """Gzip que não descomprime levanta ``ContentDecodingError`` dentro de ``session.request``.

    Não é queda de conexão: a queda no meio de um corpo gzip sai
    ``ChunkedEncodingError`` (ver acima), e o corpo corrompido viria igual de
    novo. Sem retry mesmo com ``retry_on_connection_error``; a falha por linha
    o classifica como ``resposta_inesperada``.
    """
    class _P(HTTPScraper):
        perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
            "p": RequestPolicy(timeout=5, retry_on_connection_error=True),
        }

    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    corpo = b"\x1f\x8b\x08\x00" + b"\xff" * 30
    resposta = (
        b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\n"
        b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(corpo) + corpo
    )

    with servidor_local(responder_com(resposta)) as servidor, pytest.raises(
        requests.exceptions.ContentDecodingError
    ) as erro:
        requisitar_pelo_raspador(_P())("GET", servidor.url, perfil="p")

    assert motivo_falha(erro.value) == "resposta_inesperada"
    assert len(servidor.pedidos) == 1
    sleep_spy.assert_not_called()


def _host_fora_do_ar() -> requests.ConnectionError:
    """Conexão recusada como o ``requests`` a entrega: ``MaxRetryError`` com ``NewConnectionError``."""
    erro = NewConnectionError(HTTPConnection("example.test"), "Connection refused")
    return requests.ConnectionError(MaxRetryError(HTTPConnectionPool("example.test"), URL, erro))


@pytest.mark.parametrize(
    ("exc", "esperado"),
    [
        (queda_do_keep_alive(), True),
        (queda_do_keep_alive(ConnectionResetError(54, "Connection reset by peer")), True),
        (queda_do_keep_alive(BrokenPipeError(32, "Broken pipe")), True),
        # Host fora do ar ou recusando conexão: não é a corrida do keep-alive.
        (_host_fora_do_ar(), False),
        (requests.ConnectTimeout(MaxRetryError(HTTPConnectionPool("example.test"), URL, ConnectTimeoutError())), False),
        (requests.ConnectionError("Remote end closed connection without response"), False),
        (requests.ConnectionError(), False),
        (requests.exceptions.ChunkedEncodingError(ProtocolError("Connection broken", ConnectionResetError())), False),
        (requests.ReadTimeout(), False),
    ],
)
def test_conexao_fechada_pelo_servidor(exc, esperado):
    assert conexao_fechada_pelo_servidor(exc) is esperado


_RESPOSTA_KEEP_ALIVE = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: keep-alive\r\n\r\n{}"


def _responder_e_fechar_o_reaproveitamento(conexao: ConexaoLocal) -> None:
    """Responde o 1º pedido e fecha sem responder o 2º, que sai pela mesma conexão keep-alive."""
    conexao.enviar(_RESPOSTA_KEEP_ALIVE)
    conexao.receber()


def test_corrida_do_keep_alive_real_e_repetida_na_hora(mocker):
    """O GET que sai pela conexão que o servidor fechou é repetido uma vez, por socket novo, sem espera.

    Com socket e sessão reais: prova o formato da exceção do urllib3 que
    :func:`conexao_fechada_pelo_servidor` reconhece, no perfil padrão, sem
    ``retry_on_connection_error``.
    """
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    probe = _Probe()
    atendimentos = _responder_e_fechar_o_reaproveitamento, responder_com(_RESPOSTA_KEEP_ALIVE)

    with servidor_local(*atendimentos) as servidor:
        requisitar_pelo_raspador(probe)("GET", servidor.url, timeout=5)
        resp = requisitar_pelo_raspador(probe)("GET", servidor.url, timeout=5)

    assert resp.json() == {}
    assert len(servidor.pedidos) == 3
    sleep_spy.assert_not_called()


@pytest.mark.parametrize("metodo", ["GET", "HEAD", "get"])
def test_conexao_fechada_repetida_uma_vez_em_get_e_head(probe, mocker, metodo):
    request = mocker.patch.object(probe.session, "request", side_effect=[queda_do_keep_alive(), resposta_falsa()])

    resp = requisitar_pelo_raspador(probe)(metodo, URL)

    assert resp.status_code == 200
    assert request.call_count == 2


@pytest.mark.parametrize(
    ("metodo", "efeitos", "chamadas"),
    [
        # POST que guarda estado na sessão não é repetido às cegas (#440).
        ("POST", [queda_do_keep_alive(), resposta_falsa()], 1),
        ("PUT", [queda_do_keep_alive(), resposta_falsa()], 1),
        ("DELETE", [queda_do_keep_alive(), resposta_falsa()], 1),
        # Host fora do ar segue a política, que no padrão não retenta.
        ("GET", [_host_fora_do_ar(), resposta_falsa()], 1),
        # A segunda queda seguida sobe sem ``retry_on_connection_error``.
        ("GET", [queda_do_keep_alive(), queda_do_keep_alive(), resposta_falsa()], 2),
    ],
    ids=["post", "put", "delete", "host-fora-do-ar", "segunda-queda"],
)
def test_queda_nao_repetida_sobe(probe, mocker, metodo, efeitos, chamadas):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    request = mocker.patch.object(probe.session, "request", side_effect=efeitos)

    with pytest.raises(requests.ConnectionError):
        requisitar_pelo_raspador(probe)(metodo, URL)

    assert request.call_count == chamadas
    sleep_spy.assert_not_called()


def test_segunda_queda_seguida_segue_a_politica_com_retry_de_conexao(mocker):
    """Com ``retry_on_connection_error``, a segunda queda gasta tentativa, com backoff; a seguinte repete de novo."""
    class _P(HTTPScraper):
        perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
            "p": RequestPolicy(max_retries=2, retry_on_connection_error=True),
        }

    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    probe = _P()
    quedas = [queda_do_keep_alive() for _ in range(3)]
    request = mocker.patch.object(probe.session, "request", side_effect=[*quedas, resposta_falsa()])

    resp = requisitar_pelo_raspador(probe)("GET", URL, perfil="p")

    assert resp.status_code == 200
    assert request.call_count == 4
    assert [c.args[0] for c in sleep_spy.call_args_list] == [2.0]


def test_repeticao_nao_gasta_tentativa_da_politica_de_status(probe, mocker):
    """Com ``max_retries=2``, a queda repetida e o 503 ficam na 1ª tentativa; a 2ª ainda sai."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    respostas = [queda_do_keep_alive(), resposta_falsa(status=503), resposta_falsa()]
    request = mocker.patch.object(probe.session, "request", side_effect=respostas)

    resp = requisitar_pelo_raspador(probe)("GET", URL, max_retries=2)

    assert resp.status_code == 200
    assert request.call_count == 3
    assert [c.args[0] for c in sleep_spy.call_args_list] == [2.0]


def test_network_retry_exhausted_reraises_original(probe_perfis, mocker):
    """Esgotado, relança o próprio timeout (motivo ``timeout``), não ``RetryExhaustedError``."""
    request = mocker.patch.object(probe_perfis.session, "request", side_effect=requests.ReadTimeout())

    with pytest.raises(requests.ReadTimeout):
        requisitar_pelo_raspador(probe_perfis)("GET", URL, perfil="documento")

    assert request.call_count == 4


def test_network_and_status_share_max_retries(probe_perfis, mocker):
    """Timeout e status retentável gastam do mesmo ``max_retries``."""
    indisponivel = resposta_falsa(status=503)
    request = mocker.patch.object(
        probe_perfis.session, "request",
        side_effect=[requests.ReadTimeout(), indisponivel, requests.ReadTimeout(), indisponivel],
    )

    with pytest.raises(RetryExhaustedError) as exc:
        requisitar_pelo_raspador(probe_perfis)("GET", URL, perfil="documento")

    assert exc.value.attempts == 4
    assert request.call_count == 4


class _ProbeBackoff(HTTPScraper):
    """Perfil com backoff fora do default, para distinguir perfil, default e fórmula."""

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "lento": RequestPolicy(base_backoff=3.0, retry_on_timeout=True),
    }


@responses.activate
def test_profile_base_backoff_used_for_status(mocker):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, status=503)
    responses.add(responses.GET, URL, status=503)
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(_ProbeBackoff())("GET", URL, perfil="lento")

    assert [c.args[0] for c in sleep_spy.call_args_list] == [3.0, 9.0]


def test_network_backoff_is_exponential_in_profile_base(mocker):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    probe = _ProbeBackoff()
    ok = resposta_falsa()
    mocker.patch.object(probe.session, "request", side_effect=[requests.ReadTimeout(), requests.ReadTimeout(), ok])

    requisitar_pelo_raspador(probe)("GET", URL, perfil="lento")

    assert [c.args[0] for c in sleep_spy.call_args_list] == [3.0, 9.0]


def test_politica_timeout_list_becomes_tuple():
    probe = _ProbeComPerfis(politica={"documento": {"timeout": [5, 30]}})
    assert perfis_efetivos(probe)["documento"].timeout == (5, 30)


def test_politica_non_mapping_adjustment_raises():
    with pytest.raises(ValueError, match=r"deve ser um dict de campos, recebido RequestPolicy"):
        _ProbeComPerfis(politica={"documento": RequestPolicy(timeout=1)})  # type: ignore[dict-item]  # política inválida de propósito


@responses.activate
def test_max_backoff_limita_o_retry_de_json_invalido(mocker):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, body="", status=200)
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(_ProbeBackoff(politica={"lento": {"max_backoff": 1.5, "expect_json": True}}))(
        "GET", URL, perfil="lento"
    )

    sleep_spy.assert_called_once_with(1.5)


@responses.activate
def test_profile_base_backoff_used_for_invalid_json(mocker):
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, body="", status=200)
    responses.add(responses.GET, URL, body="", status=200)
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    requisitar_pelo_raspador(_ProbeBackoff(politica={"lento": {"expect_json": True}}))("GET", URL, perfil="lento")

    assert [c.args[0] for c in sleep_spy.call_args_list] == [3.0, 9.0]


class _ProbeJson(HTTPScraper):
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {"api": RequestPolicy(expect_json=True)}


@responses.activate
def test_expect_json_vem_do_perfil(mocker):
    """O perfil cujas respostas são JSON declara ``expect_json`` uma vez, em vez de cada chamada."""
    sleep_spy = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(responses.GET, URL, body="", status=200)
    responses.add(responses.GET, URL, json={"ok": True}, status=200)

    resp = requisitar_pelo_raspador(_ProbeJson())("GET", URL, perfil="api")

    assert resp.json() == {"ok": True}
    sleep_spy.assert_called_once_with(2.0)


@responses.activate
def test_http_400_levanta_http_error_sem_nova_tentativa(probe):
    """400 é o primeiro status de erro: não volta como resposta nem é retentado."""
    responses.add(responses.GET, URL, status=400)

    with pytest.raises(requests.HTTPError):
        requisitar_pelo_raspador(probe)("GET", URL)
    assert len(responses.calls) == 1


# --- Headers por perfil ----------------------------------------------------


class _ProbeComHeaders(_ProbeComPerfis):
    """Perfil ``documento`` com headers próprios; ``listagem`` sem."""

    headers_por_perfil: ClassVar[Mapping[str, Mapping[str, str]]] = {
        "documento": {"User-Agent": "Navegador/1.0", "Accept": "text/html"},
    }


@responses.activate
def test_headers_do_perfil_vao_em_toda_tentativa_e_os_da_chamada_vencem(mocker):
    """O perfil põe os headers dele; a chamada vence chave a chave, sem distinguir maiúsculas, e ``None`` tira."""
    mocker.patch("juscraper.core.http.time.sleep")
    probe = _ProbeComHeaders()
    responses.add(responses.GET, URL, status=503)
    for _ in range(4):
        responses.add(responses.GET, URL, status=200)

    requisitar_pelo_raspador(probe)("GET", URL, perfil="documento")
    requisitar_pelo_raspador(probe)(
        "GET", URL, perfil="documento", headers={"accept": "application/json", "Referer": "https://example.test/"},
    )
    requisitar_pelo_raspador(probe)("GET", URL, perfil="documento", headers={"Accept": None})
    requisitar_pelo_raspador(probe)("GET", URL, perfil="listagem")

    primeira, nova_tentativa, da_chamada, sem_accept, sem_perfil = (c.request.headers for c in responses.calls)
    assert primeira["User-Agent"] == nova_tentativa["User-Agent"] == "Navegador/1.0"
    assert primeira["Accept"] == "text/html"
    assert (da_chamada["User-Agent"], da_chamada["Accept"]) == ("Navegador/1.0", "application/json")
    assert da_chamada["Referer"] == "https://example.test/"
    assert "Accept" not in sem_accept
    assert sem_perfil["User-Agent"] == USER_AGENT_DO_JUSCRAPER
    assert sem_perfil["Accept"] == "*/*"
    assert probe.session.headers["User-Agent"] == USER_AGENT_DO_JUSCRAPER
