"""Regressão: ``sleep_time`` do construtor chega ao ``time.sleep`` do manager.

Antes da #250 esta onda, o ``cjsg_download_manager`` do TJRR tinha três
``time.sleep(1)`` literais (um entre ``_search`` e ``_paginate`` inicial,
mais um por iteração de página), ignorando o ``self.sleep_time``
herdado de ``HTTPScraper``. Este teste garante que o valor do
construtor chega ao ``time.sleep`` real, evitando regressão em
refatorações futuras do pipeline ``client.py`` → manager.
"""
from __future__ import annotations

import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from tests._helpers import relogio_do_intervalo
from tests.tjrr._helpers import SEM_SAMPLES, add_get_initial, add_page_2_ajax, add_post_initial

SLEEP_VALUE = 0.42

pytestmark = SEM_SAMPLES


@responses.activate(registry=OrderedRegistry)
def test_cjsg_respeita_sleep_time_do_construtor(mocker):
    """Valor passado em ``jus.scraper(..., sleep_time=X)`` aparece em ``time.sleep``."""
    pausas = relogio_do_intervalo(mocker)
    add_get_initial()
    add_post_initial("cjsg/step_02_search.html")
    add_page_2_ajax()

    jus.scraper("tjrr", sleep_time=SLEEP_VALUE).cjsg(
        "dano moral", paginas=range(1, 3),
    )

    # Uma pausa antes de cada POST AJAX: acórdãos e monocráticas (#319).
    assert pausas == [SLEEP_VALUE, SLEEP_VALUE]
