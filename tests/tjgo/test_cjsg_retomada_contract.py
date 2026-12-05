"""Contrato da ``retomada=`` no cjsg do TJGO: a busca abre na página 1 (``pagina_1``) antes do laço comum."""
import json
from urllib.parse import parse_qs

import pandas as pd
import pytest
import responses
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjgo.download import SEARCH_URL, build_cjsg_payload
from juscraper.courts.tjgo.schemas import InputCJSGTJGO
from tests._helpers import corpo_enviado, load_sample_bytes
from tests._pyarrow import requer_pyarrow

pytestmark = requer_pyarrow

PESQUISA = "dano moral"
PAGINAS = range(1, 3)


def _add_get_prime() -> None:
    responses.add(responses.GET, SEARCH_URL, body=b"", status=200)


def _add_post(pagina: int, *, falha: bool = False) -> None:
    kwargs = (
        {"status": 404}
        if falha
        else {"body": load_sample_bytes("tjgo", f"cjsg/results_normal_page_{pagina:02d}.html")}
    )
    responses.add(
        responses.POST,
        SEARCH_URL,
        content_type="text/html; charset=iso-8859-1",
        match=[
            urlencoded_params_matcher(build_cjsg_payload(InputCJSGTJGO(pesquisa=PESQUISA), pagina), allow_blank=True),
        ],
        **kwargs,
    )


def _paginas_pedidas() -> list[int]:
    """As páginas (1-based) dos POSTs da busca, pelo deslocamento ``PosicaoPaginaAtual``."""
    return [
        int(parse_qs(corpo_enviado(call.request))["PosicaoPaginaAtual"][0]) + 1
        for call in responses.calls
        if call.request.method == "POST"
    ]


@responses.activate
def test_retomada_com_pagina_1_aberta_antes_do_laco(mocker, tmp_path):
    """A página 1, gravada na sessão que falhou, é aberta de novo pela busca mas não é regravada."""
    mocker.patch("time.sleep")
    tjgo = jus.scraper("tjgo", sleep_time=0)
    _add_get_prime()
    _add_post(1)
    _add_post(2)
    sem_retomada = tjgo.cjsg(PESQUISA, paginas=PAGINAS)
    responses.reset()

    _add_get_prime()
    _add_post(1)
    _add_post(2, falha=True)
    with pytest.raises(ColetaParcialError) as erro:
        tjgo.cjsg(PESQUISA, paginas=PAGINAS, retomada=tmp_path)
    assert len(erro.value.resultado) > 0
    responses.reset()

    _add_get_prime()
    _add_post(1)
    _add_post(2)
    df = tjgo.cjsg(PESQUISA, paginas=PAGINAS, retomada=tmp_path)

    assert _paginas_pedidas() == [1, 2]
    gravadas = [json.loads(linha)["pagina"] for linha in (tmp_path / "indice.jsonl").read_text().splitlines()]
    assert gravadas == [1, 2]
    pd.testing.assert_frame_equal(df, sem_retomada)
