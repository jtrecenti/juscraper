"""Lote do TRF6 ``cpopg``: limites padrão de captcha, pausa entre CNJs, parser que recusa e avisos de polos."""

from __future__ import annotations

import warnings
from types import SimpleNamespace

import pytest
import responses

import juscraper as jus
from juscraper.core import intervalo
from juscraper.courts.trf6 import client
from tests.trf6._mock import CNJS, busca, form, sem_faixa_dupla

pytestmark = pytest.mark.usefixtures("fake_captcha_solver")


def _consulta(sample: str) -> None:
    """Registra o formulário e a resposta da busca a partir de um sample."""
    form()
    busca(f"cpopg/{sample}")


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
    # relógio parado: a espera inteira, sem tempo entre as consultas
    monkeypatch.setattr(intervalo, "time", SimpleNamespace(sleep=pausas.append, monotonic=lambda: 0.0))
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
    html = sem_faixa_dupla("AUTOR")

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        df = jus.scraper("trf6").cpopg_parse([html], ["10052295520234063801"])

    assert avisos == []
    assert df.iloc[0]["polo_ativo"]
    assert df.iloc[0]["polo_passivo"] == []


def test_cpopg_parse_avisa_processo_sem_polos() -> None:
    html = sem_faixa_dupla("EXEQUENTE")

    with pytest.warns(UserWarning, match=r"^TRF6Scraper\.cpopg_parse: 1 processo\(s\) sem polo ativo nem passivo"):
        jus.scraper("trf6").cpopg_parse([html], ["10052295520234063801"])
