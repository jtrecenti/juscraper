"""Deteccao do desafio do AWS WAF, renovacao do cookie e mensagens do helper compartilhado.

A obtencao do cookie com um Playwright falso e exercitada em
``tests/stf/test_waf.py``, pelo invólucro do STF. A renovacao no fluxo de cada
portal fica em ``tests/stf/`` e ``tests/tjpe/``.
"""
from __future__ import annotations

import pytest
import requests
import responses

from juscraper.core.exceptions import ExtraAusenteError, WafChallengeError
from juscraper.core.http import HTTPScraper
from juscraper.core.waf import WAF_COOKIE, eh_desafio_waf, obter_waf_token, requisitar_com_renovacao

URL = "https://example.test/api"
# A marca depois de um ``<head>`` de 5 KB: fora do recorte de 4096 bytes da versao anterior.
DESAFIO_LONGO = (
    b"<html><head>" + b"<meta name='x' content='y'>" * 200 + b"</head><script>window.gokuProps = {}</script>"
)


def _resposta(status: int, corpo: bytes = b"", headers: dict | None = None) -> requests.Response:
    resp = requests.Response()
    resp.status_code = status
    resp._content = corpo  # pylint: disable=protected-access
    resp.headers.update(headers or {})
    return resp


@pytest.mark.parametrize(
    ("status", "corpo", "headers", "esperado"),
    [
        (202, b"", {"x-amzn-waf-action": "challenge"}, True),
        (405, b"", {"x-amzn-waf-action": "challenge"}, True),
        (202, b"<script>window.gokuProps = {}</script>", {}, True),
        (202, b"<script>window.awsWafCookieDomainList = []</script>", {}, True),
        (202, DESAFIO_LONGO, {}, True),
        (202, b"<html>aceito</html>", {}, False),
        (200, b"<script>window.gokuProps = {}</script>", {}, False),
        (200, b"<html>formulario</html>", {}, False),
    ],
    # Id explícito: com o escape de ids desligado (scripts/mutacao.py), o pytest
    # não monta o id a partir de bytes.
    ids=[
        "202 com cabecalho do WAF",
        "405 com cabecalho do WAF",
        "202 com gokuProps",
        "202 com awsWafCookieDomainList",
        "202 com a marca depois de 4 KB",
        "202 sem marca do WAF",
        "200 com gokuProps",
        "200 sem marca do WAF",
    ],
)
def test_eh_desafio_waf(status, corpo, headers, esperado):
    assert eh_desafio_waf(_resposta(status, corpo, headers)) is esperado


def test_sem_playwright_cita_o_tribunal_e_o_extra(extra_ausente):
    extra_ausente("playwright.sync_api")

    with pytest.raises(ExtraAusenteError) as caught:
        obter_waf_token("https://exemplo.invalid/", tribunal="TJPE")

    assert (caught.value.pacote, caught.value.extra, caught.value.tribunal) == ("playwright", "waf", "TJPE")
    assert str(caught.value) == (
        f"TJPE: a obtenção do cookie {WAF_COOKIE} precisa do pacote opcional `playwright`. "
        "Instale o extra que o traz: `pip install 'juscraper[waf]'`. Depois, rode `playwright install chromium`."
    )


def test_alternativa_entra_na_mensagem(extra_ausente):
    extra_ausente("playwright.sync_api")

    with pytest.raises(ExtraAusenteError, match=r"chromium`\. Ou passe um cookie\.$"):
        obter_waf_token("https://exemplo.invalid/", tribunal="STF", alternativa="Ou passe um cookie.")


class _Probe(HTTPScraper):
    """Raspador minimo; ``renovar`` grava o cookie como STF e TJPE."""

    def __init__(self) -> None:
        super().__init__("TJX")
        self.renovacoes = 0

    def renovar(self) -> None:
        self.renovacoes += 1
        self.session.cookies.set(WAF_COOKIE, f"token-{self.renovacoes}")


@pytest.fixture
def probe(mocker):
    mocker.patch("juscraper.core.http.time.sleep")
    return _Probe()


def _buscar(probe: _Probe, on_response=None, renovar=None) -> requests.Response:
    # ``expect_json=True`` prova que o desafio sai antes da conferencia do corpo,
    # que repetiria o 202 de HTML sem cookie novo.
    return requisitar_com_renovacao(
        probe._request_with_retry,
        "GET",
        URL,
        renovar=renovar or probe.renovar,
        tribunal="TJX",
        on_response=on_response,
        expect_json=True,
    )


DESAFIOS = {
    "cabecalho": {"body": b"", "headers": {"x-amzn-waf-action": "challenge"}},
    "corpo": {"body": b"<script>window.gokuProps = {}</script>"},
    "corpo depois de 4 KB": {"body": DESAFIO_LONGO},
}


@pytest.mark.parametrize("desafio", DESAFIOS.values(), ids=DESAFIOS.keys())
@responses.activate
def test_desafio_renova_o_cookie_e_repete(probe, desafio):
    responses.add(responses.GET, URL, status=202, **desafio)
    responses.add(responses.GET, URL, json={"ok": True})

    resp = _buscar(probe)

    assert resp.json() == {"ok": True}
    assert probe.renovacoes == 1
    assert len(responses.calls) == 2
    assert "Cookie" not in responses.calls[0].request.headers
    assert responses.calls[1].request.headers["Cookie"] == f"{WAF_COOKIE}=token-1"


@responses.activate
def test_sem_desafio_nao_renova(probe):
    responses.add(responses.GET, URL, json={"ok": True})

    assert _buscar(probe).json() == {"ok": True}
    assert probe.renovacoes == 0
    assert len(responses.calls) == 1


@responses.activate
def test_desafio_repetido_levanta_waf_challenge_error(probe):
    responses.add(responses.GET, URL, status=202, headers={"x-amzn-waf-action": "challenge"})

    with pytest.raises(WafChallengeError, match="desafiou de novo") as info:
        _buscar(probe)

    assert info.value.tribunal == "TJX"
    assert info.value.url == URL
    assert probe.renovacoes == 1
    assert len(responses.calls) == 2


@responses.activate
def test_falha_ao_obter_o_cookie_levanta_waf_challenge_error_com_o_motivo(probe):
    responses.add(responses.GET, URL, status=202, headers={"x-amzn-waf-action": "challenge"})

    def renovar():
        raise RuntimeError("cookie nao emitido em 60s")

    with pytest.raises(WafChallengeError, match="cookie nao emitido em 60s") as info:
        _buscar(probe, renovar=renovar)

    assert isinstance(info.value.__cause__, RuntimeError)
    assert len(responses.calls) == 1


@responses.activate
def test_sem_playwright_o_extra_ausente_sobe_como_esta(probe):
    responses.add(responses.GET, URL, status=202, headers={"x-amzn-waf-action": "challenge"})
    erro = ExtraAusenteError("playwright", "waf", uso="a obtenção do cookie", tribunal="TJX")

    def renovar():
        raise erro

    with pytest.raises(ExtraAusenteError) as info:
        _buscar(probe, renovar=renovar)

    assert info.value is erro


@responses.activate
def test_instalacao_quebrada_sobe_como_esta_sem_virar_bloqueio(probe):
    """O ``ImportError`` que não é de extra (dependência do Playwright quebrada) não vira ``WafChallengeError``."""
    responses.add(responses.GET, URL, status=202, headers={"x-amzn-waf-action": "challenge"})
    erro = ModuleNotFoundError("No module named 'greenlet'", name="greenlet")

    def renovar():
        raise erro

    with pytest.raises(ImportError) as info:
        _buscar(probe, renovar=renovar)

    assert info.value is erro


@responses.activate
def test_gancho_do_raspador_roda_depois_da_conferencia_do_desafio(probe):
    """O gancho existente ve as respostas que nao sao desafio, e o desafio nao chega a ele."""
    vistas = []
    responses.add(responses.GET, URL, status=202, headers={"x-amzn-waf-action": "challenge"})
    responses.add(responses.GET, URL, json={"ok": True})

    _buscar(probe, on_response=lambda resp: vistas.append(resp.status_code))

    assert vistas == [200]


@responses.activate
def test_erro_do_gancho_do_raspador_sobe_sem_renovar(probe):
    responses.add(responses.GET, URL, status=403, json={"detail": "limite"})

    def recusar(resp):
        if resp.status_code == 403:
            raise ValueError("limite da API")

    with pytest.raises(ValueError, match="limite da API"):
        _buscar(probe, on_response=recusar)

    assert probe.renovacoes == 0
    assert len(responses.calls) == 1
