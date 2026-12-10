"""Regressão: ``sleep_time`` do construtor chega ao ``time.sleep`` do manager.

Antes da #250 esta onda, o ``cjsg_download_manager`` do TJPI tinha um
``time.sleep(1)`` literal dentro da closure ``_get_page``, ignorando o
``self.sleep_time`` herdado de ``HTTPScraper``. Este teste garante que
o valor do construtor chega ao ``time.sleep`` real, evitando regressão
em refatorações futuras (ex.: esquecer ``sleep_time=self.sleep_time``
no ``cjsg_download``).
"""
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts.tjpi.download import BASE_URL, build_cjsg_params
from juscraper.courts.tjpi.schemas import InputCJSGTJPI
from tests._helpers import load_sample, relogio_do_intervalo

SLEEP_VALUE = 0.42


def _add_page(pesquisa: str, pagina: int, sample_path: str) -> None:
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("tjpi", sample_path),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_cjsg_params(InputCJSGTJPI(pesquisa=pesquisa), page=pagina))],
    )


@responses.activate
def test_cjsg_respeita_sleep_time_do_construtor(mocker):
    """Valor passado em ``jus.scraper(..., sleep_time=X)`` aparece em ``time.sleep``."""
    pausas = relogio_do_intervalo(mocker)
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.html")

    jus.scraper("tjpi", sleep_time=SLEEP_VALUE).cjsg(
        "dano moral", paginas=range(1, 3),
    )

    assert pausas == [SLEEP_VALUE]
