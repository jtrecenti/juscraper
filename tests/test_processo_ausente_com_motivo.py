"""O processo que a consulta pública não devolve sai ``nao_encontrado``, com aviso, no PJe e no eproc do TRF6 (#1444).

Saía com ``motivo_falha`` ``None``, o valor do processo lido, e sem aviso.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import responses

import juscraper as jus
from juscraper.courts.trf1.client import API_URL_1G, API_URL_2G
from juscraper.courts.trf3.client import BASE_URL_1G, BASE_URL_2G
from juscraper.courts.trf6 import download as trf6_download
from juscraper.utils import consulta_em_lote
from tests._helpers import load_sample
from tests.tjpe import _cpopg_contract as tjpe
from tests.trf5._cpopg import _buscas
from tests.trf6 import _mock as trf6

pytestmark = pytest.mark.usefixtures("pausas")


def _api(url: str) -> None:
    """A busca da API do PJe sem resultado."""
    corpo = load_sample("trf1", "cpopg/sem_resultado_busca.json")
    responses.add(responses.GET, re.compile(re.escape(f"{url}/v1/processos")), body=corpo)


def _trf5() -> None:
    _buscas("no_results")


def _tjpe() -> None:
    tjpe.registrar_form()
    tjpe.registrar_busca("cpopg/search_no_results.html")


def _trf6() -> None:
    trf6.form()
    trf6.busca("cpopg/search_no_results.html")


class Caso(NamedTuple):
    """Um método que consulta processo, um número que não existe e as respostas do portal para ele."""

    sigla: str
    metodo: str
    numero: str
    registrar: Callable[[], None]


CASOS = [
    pytest.param(Caso("trf1", "cpopg", "0000000-00.2099.4.01.0000", partial(_api, API_URL_1G)), id="trf1-cpopg"),
    pytest.param(Caso("trf1", "cposg", "0000000-00.2099.4.01.0000", partial(_api, API_URL_2G)), id="trf1-cposg"),
    pytest.param(Caso("trf3", "cpopg", "0000000-00.2099.4.03.0000", partial(_api, BASE_URL_1G)), id="trf3-cpopg"),
    pytest.param(Caso("trf3", "cposg", "0000000-00.2099.4.03.0000", partial(_api, BASE_URL_2G)), id="trf3-cposg"),
    pytest.param(Caso("trf5", "cpopg", "0000000-00.2099.4.05.0000", _trf5), id="trf5-cpopg"),
    pytest.param(Caso("trf6", "cpopg", "0000000-00.2099.4.06.0000", _trf6), id="trf6-cpopg"),
    pytest.param(Caso("tjpe", "cpopg", "0000000-00.2099.8.17.0000", _tjpe), id="tjpe-cpopg"),
]


@pytest.fixture(autouse=True)
def _captcha(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(trf6_download, "solve_captcha", lambda _b64: trf6.FAKE_CAPTCHA)


def _aviso(caso: Caso) -> Any:
    return pytest.warns(
        UserWarning,
        match=rf"^{caso.sigla.upper()}Scraper\.{caso.metodo}: .*: nao_encontrado\. .*(sob sigilo|segredo de justiça)",
    )


@pytest.mark.parametrize("caso", CASOS)
@responses.activate
def test_sai_com_motivo_e_aviso_no_raspador_e_na_consulta_de_varios(caso: Caso) -> None:
    caso.registrar()
    with _aviso(caso):
        df = getattr(jus.scraper(caso.sigla), caso.metodo)(caso.numero)
    caso.registrar()
    with _aviso(caso):
        varios = getattr(jus, caso.metodo)([caso.numero])

    assert df["motivo_falha"].tolist() == ["nao_encontrado"]
    assert varios["processos"]["motivo_falha"].tolist() == ["nao_encontrado"]


@pytest.mark.parametrize("caso", CASOS)
@responses.activate
def test_pasta_antiga_sai_com_o_motivo_sem_novo_pedido(
    caso: Caso, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A versão 0.7.0 gravava o ausente sem motivo: a ausência é resposta definitiva, e a pasta só muda na leitura."""
    raspador = jus.scraper(caso.sigla)
    caso.registrar()
    with monkeypatch.context() as antes, _aviso(caso):
        antes.setattr(consulta_em_lote, "MOTIVO_NAO_ENCONTRADO", None)
        getattr(raspador, caso.metodo)(caso.numero, retomada=tmp_path)
    responses.calls.reset()

    with _aviso(caso):
        df = getattr(raspador, caso.metodo)(caso.numero, retomada=tmp_path)
    lida = getattr(raspador, f"{caso.metodo}_parse")(tmp_path)

    assert [tabela["motivo_falha"].tolist() for tabela in (df, lida)] == [["nao_encontrado"]] * 2
    assert not responses.calls
