"""``capturar_inteiro_teor`` do script de captura do TSE: cada resposta é conferida antes de gravar."""
from __future__ import annotations

import re
from unittest.mock import MagicMock

import pytest
import requests
import responses

from juscraper.courts.tse.download import inteiro_teor_url
from tests._helpers import load_sample_bytes
from tests.fixtures.capture import tse

PDF, ENVELOPE, INEXISTENTE = (codigo for _, codigo, _ in tse.INTEIRO_TEOR)


def _sample(nome: str) -> bytes:
    return load_sample_bytes("tse", f"inteiro_teor/{nome}")


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    monkeypatch.setattr(tse.time, "sleep", lambda _segundos: None)
    mock = MagicMock()
    monkeypatch.setattr(tse, "dump", mock)
    return mock


def _gravados(dump: MagicMock) -> list[str]:
    return [chamada.args[0].name for chamada in dump.call_args_list]


@responses.activate
def test_grava_os_quatro_cenarios(dump: MagicMock) -> None:
    responses.get(inteiro_teor_url(PDF), body=_sample("pdf_puro.bin"))
    responses.get(inteiro_teor_url(ENVELOPE), body=_sample("envelope_multipart.bin"))
    responses.get(inteiro_teor_url(ENVELOPE), body=_sample("excesso_requisicoes.txt"))
    responses.get(inteiro_teor_url(INEXISTENTE), body=_sample("codigo_inexistente.txt"))
    tse.capturar_inteiro_teor(requests.Session())
    assert _gravados(dump) == [nome for nome, *_ in tse.INTEIRO_TEOR] + ["excesso_requisicoes.txt"]


@pytest.mark.parametrize("resposta", ["pdf_puro.bin", "excesso_requisicoes.txt"])
@responses.activate
def test_codigo_inexistente_com_outra_resposta_interrompe(dump: MagicMock, resposta: str) -> None:
    responses.get(inteiro_teor_url(PDF), body=_sample("pdf_puro.bin"))
    responses.get(inteiro_teor_url(ENVELOPE), body=_sample("envelope_multipart.bin"))
    responses.get(inteiro_teor_url(INEXISTENTE), body=_sample(resposta))
    with pytest.raises(SystemExit, match=re.escape("codigo_inexistente.txt não foi regravado")):
        tse.capturar_inteiro_teor(requests.Session())
    assert _gravados(dump) == ["pdf_puro.bin", "envelope_multipart.bin"]


@responses.activate
def test_pdf_com_outra_resposta_interrompe(dump: MagicMock) -> None:
    responses.get(inteiro_teor_url(PDF), body=_sample("excesso_requisicoes.txt"))
    with pytest.raises(SystemExit, match=re.escape("pdf_puro.bin não foi regravado")):
        tse.capturar_inteiro_teor(requests.Session())
    dump.assert_not_called()
