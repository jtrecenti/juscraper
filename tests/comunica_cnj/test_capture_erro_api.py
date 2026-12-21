"""``capture_erro_api`` do script de captura do ComunicaCNJ: só o corpo de erro com HTTP 500 é gravado."""
from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests
import responses

from juscraper.aggregators.comunica_cnj.download import BASE_URL
from tests._helpers import load_sample_bytes, params_enviados
from tests.fixtures.capture import comunica_cnj

ERRO = load_sample_bytes("comunica_cnj", "listar_comunicacoes/erro_api.json")
DEST = Path("listar_comunicacoes")
# O tipo com que a API respondeu o corpo de erro em 21/12/2026.
TIPO = "text/html; charset=UTF-8"


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr(comunica_cnj, "dump", mock)
    return mock


@responses.activate
def test_corpo_de_erro_grava_o_sample(dump: MagicMock) -> None:
    responses.get(BASE_URL, body=ERRO, status=500, content_type=TIPO)
    comunica_cnj.capture_erro_api(requests.Session(), DEST)
    assert params_enviados(responses.calls[0].request)["pagina"] == "150"
    (destino, corpo), _ = dump.call_args
    assert destino == DEST / "erro_api.json"
    assert json.loads(corpo) == json.loads(ERRO)


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (load_sample_bytes("comunica_cnj", "listar_comunicacoes/no_results.json"), 500),
        (b"[]", 500),
        (b"<html>manutencao</html>", 500),
        (ERRO, 200),
        (ERRO, 403),
    ],
    ids=["sem-marcador", "json-sem-objeto", "nao-json", "http-200", "http-403"],
)
@responses.activate
def test_outra_resposta_interrompe_sem_gravar(dump: MagicMock, body: bytes, status: int) -> None:
    responses.get(BASE_URL, body=body, status=status, content_type=TIPO)
    with pytest.raises(SystemExit, match=re.escape("erro_api.json nao foi gravado")):
        comunica_cnj.capture_erro_api(requests.Session(), DEST)
    dump.assert_not_called()
