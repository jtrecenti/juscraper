"""Contrato da ``retomada=`` no cjsg do TJGO: a busca abre na página 1 (``pagina_1``) antes do laço comum."""
import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjgo.download import SEARCH_URL
from tests.tjgo._helpers import TAMANHO_DOS_SAMPLES, paginas_pedidas, responder, tokens_enviados

pytestmark = pytest.mark.usefixtures("pausas", "tokens")

PESQUISA = "dano moral"
PAGINAS = range(1, 3)
PAGINA_1 = "results_normal_page_01.html"
PAGINA_2 = "results_normal_page_02.html"


@responses.activate
def test_retomada_com_pagina_1_aberta_antes_do_laco(tmp_path):
    """A página 1, gravada na sessão que falhou, é aberta de novo pela busca (com token) e não se repete."""
    tjgo = jus.scraper("tjgo", sleep_time=0)
    responder(PAGINA_1, PAGINA_2)
    sem_retomada = tjgo.cjsg(PESQUISA, paginas=PAGINAS, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    responses.reset()

    responder(PAGINA_1)
    responses.post(SEARCH_URL, status=404)
    with pytest.raises(ColetaParcialError) as erro:
        tjgo.cjsg(PESQUISA, paginas=PAGINAS, retomada=tmp_path, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    assert len(erro.value.resultado) > 0
    responses.reset()

    responder(PAGINA_1, PAGINA_2)
    df = tjgo.cjsg(PESQUISA, paginas=PAGINAS, retomada=tmp_path, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert paginas_pedidas() == [1, 2]
    # As três coletas usam o Chrome do raspador: a página 1 leva o terceiro token, e a 2 vai sem token.
    assert tokens_enviados() == ["token-3", ""]
    pd.testing.assert_frame_equal(df, sem_retomada)
