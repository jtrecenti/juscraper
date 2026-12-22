"""Regressão: ``sleep_time`` do construtor chega ao ``time.sleep`` do manager.

Antes da #250 esta onda, o ``cjsg_download_manager`` do TJSC tinha um
``time.sleep(1)`` literal dentro da closure ``_get_page``, ignorando o
``self.sleep_time`` herdado de ``HTTPScraper``. Este teste garante que
o valor do construtor chega ao ``time.sleep`` real, evitando regressão
em refatorações futuras (ex.: esquecer ``sleep_time=self.sleep_time``
no ``cjsg_download``).
"""
import responses

import juscraper as jus
from tests._helpers import relogio_do_intervalo
from tests.tjsc._cjsg import add_page

SLEEP_VALUE = 0.42


@responses.activate
def test_cjsg_respeita_sleep_time_do_construtor(mocker):
    """Valor passado em ``jus.scraper(..., sleep_time=X)`` aparece em ``time.sleep``."""
    pausas = relogio_do_intervalo(mocker)
    add_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_page("dano moral", 2, "cjsg/results_normal_page_02.html")

    jus.scraper("tjsc", sleep_time=SLEEP_VALUE).cjsg(
        "dano moral", paginas=range(1, 3),
    )

    assert pausas == [SLEEP_VALUE]
