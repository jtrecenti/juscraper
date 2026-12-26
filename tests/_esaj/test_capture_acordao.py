"""``capture_acordao_samples`` grava as páginas do processo, e a ``gravacao_conjunta`` grava tudo ou nada."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
import responses

from juscraper.courts.tjam.client import TJAMScraper
from tests._helpers import registrar_rota_acordao
from tests._samples import ler_sample, samples_em
from tests.fixtures.capture import _util
from tests.fixtures.capture._util import REPO_ROOT, apagar_ao_gravar, capture_acordao_samples, dump, gravacao_conjunta

TESTS = REPO_ROOT / "tests"
CENARIO = "modal_incidentes"
CNJ = "0627605-27.2013.8.04.0001"
JULGAMENTO = "26/05/2025"


@pytest.fixture
def escrever(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """A gravação do arquivo pelo ``dump``."""
    mock = MagicMock()
    monkeypatch.setattr(_util, "escrever", mock)
    return mock


@responses.activate
def test_grava_as_paginas_do_processo_como_vieram(
    escrever: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _segundos: None)
    monkeypatch.setattr(_util, "samples_dir_for", lambda _tribunal, _endpoint: tmp_path)
    registrar_rota_acordao("tjam", CENARIO, TJAMScraper.BASE_URL, TJAMScraper.CPOSG_PATH)

    capture_acordao_samples("tjam", [(CENARIO, CNJ, JULGAMENTO)])

    gravados = {caminho.name: conteudo for (caminho, conteudo), _ in escrever.call_args_list}
    originais = {sample.name: sample for sample in samples_em(TESTS / "tjam" / "samples" / "acordao" / CENARIO)}
    for nome in ("show_P00008GJO0000.html", "pasta_P00008GJO0000_74.html"):
        assert gravados[nome] == ler_sample(originais[nome])


def _gravar_e_falhar(pasta: Path) -> None:
    with gravacao_conjunta():
        dump(pasta / "a.html", b"a")
        raise RuntimeError("falhou")


def test_falha_no_bloco_nao_grava_nada(escrever: MagicMock, tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="falhou"):
        _gravar_e_falhar(tmp_path)

    escrever.assert_not_called()


def _capturar_dentro_de_outro_bloco(antigo: Path, *, falhar: bool) -> None:
    """Um script que regrava o cenário dentro de um bloco de fora, e um passo depois dele que pode falhar."""
    with gravacao_conjunta():
        with gravacao_conjunta():
            apagar_ao_gravar([antigo])
        assert antigo.exists()
        if falhar:
            raise RuntimeError("falhou")


def test_samples_antigos_so_saem_quando_o_bloco_de_fora_grava(tmp_path: Path) -> None:
    antigo = tmp_path / "search.html"
    antigo.write_text("antigo", encoding="utf-8")

    with pytest.raises(RuntimeError, match="falhou"):
        _capturar_dentro_de_outro_bloco(antigo, falhar=True)
    assert antigo.exists()

    _capturar_dentro_de_outro_bloco(antigo, falhar=False)
    assert not antigo.exists()
