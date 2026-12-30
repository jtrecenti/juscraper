"""O ``sleep_time`` do construtor chega a quem faz as requisições (refs #250, #801 e #847).

TJBA, TJES, TJMT, TJPA, TJPB e TJPE fixavam 1 s no download, TJTO, TJRO,
TJPI, TJSC, TJRR e TJRN tinham ``time.sleep(1)`` literal no laço de páginas, e
TJPR, TJRS e TJDFT não pausavam. Aqui ficam a pausa do ``cjsg`` de cada
portal, com os cenários de :mod:`tests.test_cjsg_samples_contract`, e as
regras que valem para todos os raspadores: o TJPE criava a consulta pública do
``cpopg`` sem repassar o ``sleep_time``, e o TJDFT nem o aceitava. O padrão
de cada raspador fica em :func:`test_default_do_sleep_time`. Ficam nos
contratos deles a pausa dos meios do TJPE
(``tests/tjpe/test_cjsg_meios_contract.py``), a do lote de inteiros teores do
STM e a contagem de pausas do TJPA com a página 1 fora de ordem; os gates (sem
``time.sleep`` literal, o ``sleep_time`` repassado aos internos), em
``test_sleep_time_configuravel_gates.py``.
"""
from functools import partial
from typing import Any

import pytest
import responses

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.core.http import HTTPScraper
from tests._cjsg_samples_contract import PORTAIS, rodar
from tests._contrato_paginas_explicitas import ARGUMENTOS, registrar_busca
from tests.tjmt._cjsg_contract import TAMANHO_DOS_SAMPLES
from tests.tjmt._cjsg_contract import _add_page as _add_pagina_tjmt
from tests.tjrr._cjsg_contract import add_post_initial
from tests.tjrr._helpers import add_get_initial, add_page_2_ajax
from tests.trf3._cjsg_contract import SEMESTRE, _semestre
from tests.trf3._cjsg_mock import add_page, add_search

SLEEP_TIME = 0.25


def _tjmt(**construtor: Any) -> None:
    _add_pagina_tjmt("dano moral", 1, "cjsg/results_normal_page_01.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)
    _add_pagina_tjmt("dano moral", 2, "cjsg/single_page.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)
    jus.scraper("tjmt", **construtor).cjsg("dano moral", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)


def _tjrr(**construtor: Any) -> None:
    add_get_initial()
    add_post_initial("cjsg/step_02_search.html")
    add_page_2_ajax()
    jus.scraper("tjrr", **construtor).cjsg("dano moral", paginas=range(1, 3))


def _trf3(**construtor: Any) -> None:
    add_search(_semestre("medicamento"), "results_normal_page_01.html")
    add_page(2, "results_normal_page_02.html")
    jus.scraper("trf3", **construtor).cjsg("medicamento", paginas=range(1, 3), **SEMESTRE)


# Busca de duas páginas no ``cjsg`` de cada portal, e quantas pausas ela faz.
# No TJMT, uma antes do GET da página 2 (a API responde a página 1 sem token
# nem visita prévia); no TJRR, uma antes da busca, depois do formulário, e
# uma antes de cada POST AJAX da página 2, o de acórdãos e o de monocráticas (#319); no TRF3, uma antes da página 2.
BUSCAS = {sigla: (partial(rodar, sigla, "paginado"), portal.pausas) for sigla, portal in PORTAIS.items()} | {
    "tjmt": (_tjmt, 1),
    "tjrr": (_tjrr, 3),
    "trf3": (_trf3, 1),
}


@pytest.mark.parametrize("sigla", list(BUSCAS))
@pytest.mark.usefixtures("txtcaptcha_falso")  # o TJMG resolve um captcha antes da busca
@responses.activate
def test_cjsg_pausa_o_sleep_time_entre_os_pedidos(sigla, pausas):
    """Toda pausa é o ``sleep_time`` do construtor: sobra de literal ou pausa a menos falham."""
    buscar, n_pausas = BUSCAS[sigla]

    buscar(sleep_time=SLEEP_TIME)

    assert pausas == [SLEEP_TIME] * n_pausas


@pytest.mark.parametrize("sigla", list(BUSCAS))
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cjsg_com_sleep_time_zero_nao_pausa(sigla, pausas):
    buscar, _ = BUSCAS[sigla]

    buscar(sleep_time=0)

    assert pausas == []


@pytest.mark.parametrize(("sigla", "n_pausas"), [("tjba", 1), ("tjes", 1), ("tjpa", 1), ("tjpb", 2), ("tjrs", 1)])
@responses.activate
def test_cjsg_download_sem_a_pagina_1_pausa_so_entre_os_pedidos(sigla, n_pausas, pausas):
    """``paginas=[2, 3]``: uma pausa entre os dois pedidos (no TJPB, também depois do token), e nenhuma antes.

    Antes, 1 s fixo no download (TJRS: nenhuma pausa) (refs #801).
    """
    registrar_busca(sigla)

    jus.scraper(sigla, sleep_time=SLEEP_TIME).cjsg_download("dano moral", paginas=[2, 3], **ARGUMENTOS[sigla])

    assert pausas == [SLEEP_TIME] * n_pausas


# O ``sleep_time`` padrão dos raspadores que não usam 1 s.
SLEEP_TIME_PADRAO = {"tjsp": 0.5, "tse": 10.0, "datajud": 0.5, "jusbr": 0.5, "pdpj": 0.5, "comunica_cnj": 0.5}


@pytest.mark.parametrize("sigla", list(_SCRAPERS))
def test_default_do_sleep_time(sigla):
    """Com :func:`test_cjsg_pausa_o_sleep_time_entre_os_pedidos`, a pausa padrão de cada portal."""
    assert jus.scraper(sigla).sleep_time == SLEEP_TIME_PADRAO.get(sigla, 1.0)


@pytest.mark.parametrize("sigla", list(_SCRAPERS))
def test_sleep_time_chega_aos_raspadores_internos(sigla):
    """O raspador e os raspadores guardados nele, como a consulta pública do TJPE, ficam com o ``sleep_time`` dado.

    Antes, o TJPE criava a consulta pública com o default de 1 s, e o TJDFT
    recusava ``sleep_time``. Quem delega cria o raspador interno no
    construtor: criado na primeira consulta, ele escaparia desta checagem.
    """
    scraper = jus.scraper(sigla, sleep_time=SLEEP_TIME)
    internos = [v for v in vars(scraper).values() if isinstance(v, HTTPScraper)]

    assert [s.sleep_time for s in (scraper, *internos)] == [SLEEP_TIME] * (1 + len(internos))
