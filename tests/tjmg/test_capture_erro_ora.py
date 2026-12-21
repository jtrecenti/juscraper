"""O gancho de gravação do script de captura do TJMG só grava ``erro_ora.html`` com HTTP 200 e ``ORA-20000``.

A outra resposta aceitável da busca sem data ("muitos resultados" ou a lista)
não é gravada como ``erro_ora.html``; o ``main`` avisa e o sample fica como está.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests
import responses

from juscraper.courts.tjmg.download import SEARCH_URL
from tests._helpers import load_sample_bytes
from tests.fixtures.capture import tjmg

DEST = Path("cjsg")


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr(tjmg, "dump", mock)
    return mock


def _busca_sem_data(sample: str, status: int) -> bytes:
    """Passa pelo gancho, no cenário ``erro_ora``, a resposta da busca com ``sample`` e ``status``."""
    corpo = load_sample_bytes("tjmg", f"cjsg/{sample}")
    responses.get(SEARCH_URL, body=corpo, status=status)
    gancho = tjmg.gancho_de_gravacao(DEST, {"scenario": "erro_ora"}, set(), {})
    gancho(requests.get(SEARCH_URL, timeout=1))
    return corpo


@responses.activate
def test_erro_do_banco_grava_o_sample(dump: MagicMock) -> None:
    corpo = _busca_sem_data("erro_ora.html", 200)
    dump.assert_called_once_with(DEST / "erro_ora.html", corpo)


@pytest.mark.parametrize(
    ("sample", "status"),
    [
        ("muitos_resultados.html", 200),
        ("results_normal_page_01.html", 200),
        ("erro_ora.html", 403),
        ("erro_ora.html", 500),
    ],
    ids=["muitos-resultados", "lista", "http-403", "http-500"],
)
@responses.activate
def test_outra_resposta_nao_grava(dump: MagicMock, sample: str, status: int) -> None:
    _busca_sem_data(sample, status)
    dump.assert_not_called()
