"""Contrato da retomada no ``cpopg`` do TRF6: cada CNJ vai para a pasta como a linha do ``cpopg``."""

from __future__ import annotations

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from tests.trf6._mock import POST_URL, busca, form

pytestmark = pytest.mark.usefixtures("fake_captcha_solver")

CNJ_CUMPRIMENTO = "00000000020994060000"
CNJ_NORMAL = "10052295520234063801"
CNJS = [CNJ_CUMPRIMENTO, CNJ_NORMAL]


def _consulta(sample: str) -> None:
    form()
    busca(f"cpopg/{sample}")


def _interromper(_request):
    raise KeyboardInterrupt


@responses.activate
def test_interrompido_retoma_sem_pedir_de_novo_e_da_o_mesmo_resultado(tmp_path) -> None:
    trf6 = jus.scraper("trf6", sleep_time=0)
    _consulta("detail_cumprimento_sentenca.html")
    form()
    responses.add_callback(responses.POST, POST_URL, callback=_interromper)
    pasta = tmp_path / "retomada"
    with pytest.raises(KeyboardInterrupt):
        trf6.cpopg(CNJS, retomada=pasta)
    assert trf6.cpopg_parse(str(pasta))["id_cnj"].tolist() == [CNJ_CUMPRIMENTO]

    responses.reset()
    _consulta("detail_normal.html")
    resultado = trf6.cpopg(CNJS, retomada=pasta)
    assert len(responses.calls) == 2  # formulário e busca do 2º CNJ

    _consulta("detail_cumprimento_sentenca.html")
    _consulta("detail_normal.html")
    sem_pasta = trf6.cpopg(CNJS)
    pd.testing.assert_frame_equal(resultado, sem_pasta, check_dtype=False)
    assert resultado["processo"].tolist()[1] == "1005229-55.2023.4.06.3801"


@responses.activate
def test_outra_lista_e_recusada_antes_de_pedir(tmp_path) -> None:
    trf6 = jus.scraper("trf6", sleep_time=0)
    _consulta("detail_cumprimento_sentenca.html")
    _consulta("detail_normal.html")
    pasta = tmp_path / "retomada"
    trf6.cpopg(CNJS, retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="id_cnj"):
        trf6.cpopg(CNJS[::-1], retomada=pasta)
    assert not responses.calls
