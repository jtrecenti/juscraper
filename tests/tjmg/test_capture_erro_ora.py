"""``eh_erro_ora`` do script de captura do TJMG: o gancho só grava ``erro_ora.html`` com HTTP 200 e ``ORA-20000``.

O gancho fica dentro do ``main``, que roda a busca ao vivo com o captcha; o
teste confere a decisão que ele toma sobre cada resposta.
"""
from __future__ import annotations

import pytest
import requests
import responses

from juscraper.courts.tjmg.download import SEARCH_URL
from tests._helpers import load_sample_bytes
from tests.fixtures.capture.tjmg import eh_erro_ora


def _resposta(sample: str, status: int) -> requests.Response:
    responses.get(SEARCH_URL, body=load_sample_bytes("tjmg", f"cjsg/{sample}"), status=status)
    return requests.get(SEARCH_URL, timeout=1)


@responses.activate
def test_erro_do_banco_com_http_200_e_gravado() -> None:
    assert eh_erro_ora(_resposta("erro_ora.html", 200))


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
def test_outra_resposta_nao_e_gravada(sample: str, status: int) -> None:
    assert not eh_erro_ora(_resposta(sample, status))
