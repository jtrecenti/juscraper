"""Lote do TRF6 ``cpopg``: limites padrão de captcha, pausa entre CNJs, parser que recusa e avisos de polos."""

from __future__ import annotations

import warnings

import pytest
import responses

import juscraper as jus
from juscraper.core import failures
from juscraper.courts.trf6 import client, download
from tests._helpers import load_sample_bytes

URL = "https://eproc1g.trf6.jus.br/eproc/externo_controlador.php"
CNJS = ["00000000020994060000", "00000000030994060000", "00000000040994060000", "10052295520234063801"]


def _consulta(sample: str) -> None:
    """Registra o formulário e a resposta da busca a partir de um sample."""
    responses.add(responses.GET, URL, body=load_sample_bytes("trf6", "cpopg/form_initial.html"))
    responses.add(responses.POST, URL, body=load_sample_bytes("trf6", f"cpopg/{sample}"))


def _detalhe(sample: str) -> str:
    return load_sample_bytes("trf6", f"cpopg/{sample}").decode("latin-1")


@pytest.fixture(autouse=True)
def _captcha_fixo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(download, "solve_captcha", lambda _b64: "abc1")


@responses.activate
def test_padrao_tres_captchas_por_cnj_e_tres_cnjs_seguidos() -> None:
    """Sem ajuste, cada CNJ tenta 3 captchas, e o lote para após 3 CNJs com captcha esgotado."""
    for _ in range(9):
        _consulta("search_bad_captcha.html")

    with pytest.warns(UserWarning, match="4 consulta.*captcha_esgotado"):
        df = jus.scraper("trf6", sleep_time=0).cpopg(CNJS)

    assert list(df["motivo_falha"]) == ["captcha_esgotado"] * 4
    assert len(responses.calls) == 3 * 3 * 2  # 3 CNJs x 3 captchas x (formulário + busca)


@responses.activate
@pytest.mark.parametrize(("kwargs", "pausa"), [({}, 1.0), ({"sleep_time": 0.25}, 0.25)])
def test_pausa_sleep_time_entre_cnjs(monkeypatch: pytest.MonkeyPatch, kwargs: dict[str, float], pausa: float) -> None:
    pausas: list[float] = []
    monkeypatch.setattr(failures.time, "sleep", pausas.append)
    for _ in range(3):
        _consulta("detail_normal.html")

    jus.scraper("trf6", **kwargs).cpopg(["10052295520234063801"] * 3)

    assert pausas == [pausa, pausa]


@responses.activate
def test_cpopg_html_que_o_parser_recusa_vira_linha_e_o_lote_segue(monkeypatch: pytest.MonkeyPatch) -> None:
    original = client.parse_detail

    def parse_que_recusa(html: str) -> dict[str, object]:
        if "Cumprimento de Sentença" in html:
            raise ValueError("layout novo")
        return original(html)

    monkeypatch.setattr(client, "parse_detail", parse_que_recusa)
    _consulta("detail_cumprimento_sentenca.html")
    _consulta("detail_normal.html")

    with pytest.warns(
        UserWarning, match=r"TRF6Scraper\.cpopg: 1 consulta.*processo 00000000020994060000: resposta_inesperada"
    ):
        df = jus.scraper("trf6", sleep_time=0).cpopg(["00000000020994060000", "10052295520234063801"])

    assert list(df["motivo_falha"]) == ["resposta_inesperada", None]
    assert df.iloc[1]["processo"] == "1005229-55.2023.4.06.3801"


def test_so_polo_ativo_nao_avisa_sem_polos() -> None:
    """Um processo com polo ativo e sem polo passivo tem polo: não entra no aviso."""
    html = _detalhe("detail_cumprimento_sentenca.html").replace(
        '<th class="infraTh" width="50%">EXEQUENTE</th><th class="infraTh" width="50%">EXECUTADO</th>',
        '<th class="infraTh" colspan="2">AUTOR</th>',
    )

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        df = jus.scraper("trf6").cpopg_parse([html], ["10052295520234063801"])

    assert avisos == []
    assert df.iloc[0]["polo_ativo"]
    assert df.iloc[0]["polo_passivo"] == []


def test_cpopg_parse_avisa_processo_sem_polos() -> None:
    html = _detalhe("detail_cumprimento_sentenca.html").replace(
        '<th class="infraTh" width="50%">EXEQUENTE</th><th class="infraTh" width="50%">EXECUTADO</th>',
        '<th class="infraTh" colspan="2">EXEQUENTE</th>',
    )

    with pytest.warns(UserWarning, match=r"^TRF6Scraper\.cpopg_parse: 1 processo\(s\) sem polo ativo nem passivo"):
        jus.scraper("trf6").cpopg_parse([html], ["10052295520234063801"])
