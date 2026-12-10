"""Lote do ``cpopg`` da família ``_trf``: conta das renovações, pausas, pedidos de cada processo e validação.

Os cenários usam as respostas reais do TRF5 (``tests/trf5/samples/cpopg/``)
e os mocks de ``tests/trf5/test_cpopg_contract.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import Mock, call

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts._trf import base as trf_base
from juscraper.courts._trf.download import extract_ca_token
from tests._helpers import chamadas_para, load_sample, load_sample_bytes, params_enviados
from tests._trf._samples import cpopg_html
from tests._trf.test_pecas_cpopg import CNJ, OUTRO_CNJ
from tests.trf5.test_cpopg_contract import CNJ_PAGINADO, DETAIL_URL, _buscas, _pedidos
from tests.trf5.test_cpopg_pecas_contract import _busca, _detalhe_paginado, _formulario


@responses.activate
def test_consulta_que_da_certo_sem_renovar_tambem_zera_a_conta() -> None:
    """A consulta lida na sessão aberta, sem renovação, recomeça a conta das renovações que falham.

    O 1º CNJ sai lido de primeira e o 2º gasta uma renovação que volta
    expirada: com o teto padrão (2), a conta fica em 1 e o 3º CNJ é
    consultado e sai lido.
    """
    _buscas("one_result", "sessao_expirada", "sessao_expirada", "one_result")

    with pytest.warns(UserWarning, match=f"processo {OUTRO_CNJ}: resposta_inesperada"):
        df = jus.scraper("trf5", sleep_time=0).cpopg([CNJ, OUTRO_CNJ, CNJ])

    assert list(df["motivo_falha"]) == [None, "resposta_inesperada", None]
    assert df.iloc[2]["processo"] == "0058457-31.2025.4.05.8000"
    cnj_1 = ["formulario", "busca", "detalhe"]  # lido de primeira
    cnj_2 = ["busca", "formulario", "busca"]  # a renovação volta expirada
    cnj_3 = ["busca", "detalhe"]  # lido na sessão aberta pela renovação
    assert _pedidos() == [*cnj_1, *cnj_2, *cnj_3]


@responses.activate
def test_renovacao_da_sessao_pausa_sleep_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """A renovação da sessão expirada espera ``sleep_time`` antes de abrir a sessão nova; é a única pausa do CNJ."""
    sleep = Mock()
    monkeypatch.setattr("time.sleep", sleep)
    monkeypatch.setattr("juscraper.core.intervalo.time.monotonic", lambda: 0.0)  # a espera inteira
    _buscas("sessao_expirada", "one_result")

    df = jus.scraper("trf5", sleep_time=0.25).cpopg(CNJ)

    assert df.iloc[0]["motivo_falha"] is None
    assert _pedidos() == ["formulario", "busca", "formulario", "busca", "detalhe"]
    assert sleep.call_args_list == [call(0.25)]


@responses.activate
def test_detalhe_e_paginas_do_processo_levam_o_ca_da_busca() -> None:
    """O detalhe é pedido com o ``ca`` do processo achado na busca.

    A página 2 do paginador o cita no ``Referer``, como o navegador.
    """
    _formulario()
    _busca()
    _detalhe_paginado(load_sample_bytes("trf5", "cpopg/detail_paginated.html"))
    ca = extract_ca_token(load_sample("trf5", "cpopg/search_one_result.html"))
    assert ca

    df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO)

    assert len(df.iloc[0]["movimentacoes"]) == 24
    detalhe, pagina_2 = chamadas_para(DETAIL_URL)
    assert detalhe.method == "GET"
    assert params_enviados(detalhe)["ca"] == ca
    assert pagina_2.method == "POST"
    assert pagina_2.headers["Referer"] == f"{DETAIL_URL}?ca={ca}"


def test_cpopg_parse_com_detalhe_ilegivel_avisa_citando_o_metodo(monkeypatch: pytest.MonkeyPatch) -> None:
    """O detalhe que o parser recusa vira linha só com ``id_cnj``, num aviso do ``cpopg_parse``, e o lote segue."""
    detalhe = cpopg_html("trf5", "detail_normal.html")
    real = trf_base.parse_detail

    def parse_que_recusa_o_primeiro(html: str) -> dict[str, object]:
        if html == "ilegível":
            raise ValueError("HTML inesperado")
        return real(html)

    monkeypatch.setattr(trf_base, "parse_detail", parse_que_recusa_o_primeiro)

    with pytest.warns(UserWarning, match=r"^TRF5Scraper\.cpopg_parse: ") as avisos:
        df = jus.scraper("trf5", sleep_time=0).cpopg_parse(["ilegível", detalhe], [OUTRO_CNJ, CNJ])

    (aviso,) = avisos
    assert str(aviso.message) == (
        f"TRF5Scraper.cpopg_parse: 1 consulta(s) de processo falharam. Falhas: processo {OUTRO_CNJ}: "
        "resposta_inesperada. As linhas correspondentes saem com o conteúdo None."
    )
    assert list(df["id_cnj"]) == [OUTRO_CNJ, CNJ]
    assert df.iloc[0]["processo"] is None
    assert df.iloc[1]["processo"] == "0058457-31.2025.4.05.8000"
    assert "motivo_falha" not in df.columns


@pytest.mark.parametrize(
    "pedido",
    [
        pytest.param({"download_pecas": "talvez"}, id="download_pecas"),
        pytest.param({"download_pecas": True, "diretorio": 123}, id="diretorio-com-pecas"),
        pytest.param({"diretorio": 123}, id="diretorio-sem-pecas"),
    ],
)
@responses.activate
def test_cpopg_valida_os_parametros_das_pecas_antes_de_consultar(pedido: dict[str, Any], tmp_path: Path) -> None:
    """``download_pecas`` que não é booleano e ``diretorio`` que não é texto levantam antes de qualquer requisição."""
    scraper = jus.scraper("trf5", sleep_time=0, download_path=str(tmp_path))

    with pytest.raises(ValidationError):
        scraper.cpopg(CNJ, **pedido)

    assert len(responses.calls) == 0


def test_kwarg_desconhecido_parecido_sugere_o_nome_certo() -> None:
    """O erro de kwarg desconhecido sugere o parâmetro do ``cpopg`` com nome parecido."""
    with pytest.raises(TypeError, match=r"'download_peca' \(você quis dizer 'download_pecas'\?\)"):
        jus.scraper("trf5", sleep_time=0).cpopg(CNJ, download_peca=True)
