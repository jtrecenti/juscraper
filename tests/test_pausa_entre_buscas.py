"""A pausa entre chamadas seguidas de busca vale por raspador, em todo ``cjsg`` e ``cjpg``.

Uma busca de uma página é, em quase todo portal, um pedido só: com um intervalo novo a cada chamada, um laço de buscas
curtas sai sem pausa nenhuma. O intervalo é o da instância (``HTTPScraper.intervalo_entre_pedidos``).
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
import responses

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.courts.tjto.download import BASE_URL as TJTO_URL
from juscraper.courts.tse.download import INTERVALO_BUSCA
from tests._cjsg_samples_contract import CENARIOS, PORTAIS
from tests._esaj._portal_cjpg import PortalFalso
from tests._helpers import classe_da_sigla, load_sample, trocar_o_chrome_dos_tokens
from tests.stf._collection_helpers import Source, make_rows
from tests.stm import _cjsg as stm
from tests.tjes._cjsg_contract import TAMANHO_DOS_SAMPLES as TAMANHO_TJES
from tests.tjes._cjsg_contract import _add_page as pagina_tjes
from tests.tjgo import _helpers as tjgo
from tests.tjmg import _decisoes_contract as decisoes_tjmg
from tests.tjmg._helpers import add_sessao
from tests.tjmt._cjsg_contract import _add_page as pagina_tjmt
from tests.tjpe import _helpers as tjpe
from tests.tjrr import _helpers as tjrr
from tests.tjrr._cjsg_contract import add_post_initial
from tests.trf3._cjsg_contract import SEMESTRE, _semestre
from tests.trf3._cjsg_mock import add_search

TERMO = "dano moral"
#: Maior que a soma das outras esperas do relógio parado (o intervalo entre tokens do CAPTCHA), que não a substituem.
SLEEP_TIME = 100

pytestmark = pytest.mark.usefixtures("txtcaptcha_falso")


@dataclass(frozen=True)
class Busca:
    """Uma busca de uma página: ``registrar`` põe as respostas do portal, que servem às duas chamadas.

    ``pausa`` é a espera entre elas: o ``sleep_time``, salvo no portal com ritmo próprio.
    """

    registrar: Callable[[], object]
    argumentos: dict[str, Any] = field(default_factory=dict)
    pesquisa: str = TERMO
    pausa: float = SLEEP_TIME


def _do_cenario(sigla: str) -> Busca:
    """A busca de página única de ``tests/_cjsg_samples_contract.py``."""
    portal = PORTAIS[sigla]
    _, (sample,), _ = CENARIOS["unica"]

    def registrar() -> None:
        portal.inicio(portal.unica)
        portal.pagina(portal.unica, 1, f"cjsg/{sample}.{portal.extensao}")

    return Busca(registrar, portal.argumentos, portal.unica)


def _cjpg_do_esaj(sigla: str) -> Busca:
    return Busca(lambda: PortalFalso(sigla, [{1: list(range(10))}] * 2, total=10))


def _decisoes_do_tjmg(base: str, sample: str) -> Callable[[], None]:
    def registrar() -> None:
        add_sessao()
        decisoes_tjmg.add_pagina(base, 1, sample)

    return registrar


def _tjrr() -> None:
    tjrr.add_get_initial()
    add_post_initial("cjsg/step_02_search.html")


def _tse() -> None:
    pagina = json.loads(load_sample("tse", "cjsg/results_normal_page_01.json"))
    responses.post(re.compile(r"https://sjur-pesquisa-api\.tse\.jus\.br/tse/.*/pesquisa$"), json=pagina)


BUSCAS: dict[tuple[str, str], Busca] = {
    **{(sigla, "cjsg"): _do_cenario(sigla) for sigla in PORTAIS},
    ("stm", "cjsg"): Busca(lambda: stm.add_page(TERMO, 1, "results_normal_page_01.html")),
    ("tjgo", "cjsg"): Busca(
        lambda: tjgo.responder("results_normal_page_01.html"), {"tamanho_pagina": tjgo.TAMANHO_DOS_SAMPLES}
    ),
    ("tjmt", "cjsg"): Busca(
        lambda: pagina_tjmt(TERMO, 1, "cjsg/results_normal_page_01.json", tamanho_pagina=1), {"tamanho_pagina": 1}
    ),
    ("tjpe", "cjsg"): Busca(lambda: tjpe.registrar_busca(tjpe.sample("results_normal_page_01")), tjpe.JANELA),
    ("tjrr", "cjsg"): Busca(_tjrr),
    ("trf3", "cjsg"): Busca(lambda: add_search(_semestre(TERMO), "results_normal_page_01.html"), SEMESTRE),
    ("tse", "cjsg"): Busca(_tse, pausa=INTERVALO_BUSCA),
    ("stf", "listar_decisoes"): Busca(lambda: Source(make_rows(1)).install()),
    ("tjes", "cjpg"): Busca(
        lambda: pagina_tjes(TERMO, 1, "cjpg/results_normal_page_01.json", core="pje1g"),
        {"tamanho_pagina": TAMANHO_TJES},
    ),
    ("tjmg", "cjpg"): Busca(_decisoes_do_tjmg("sentencas", "cjpg/sentencas_page_01.html")),
    ("tjms", "cjpg"): _cjpg_do_esaj("tjms"),
    ("tjsp", "cjpg"): _cjpg_do_esaj("tjsp"),
    ("tjto", "cjpg"): Busca(
        lambda: responses.post(
            TJTO_URL,
            body=load_sample("tjto", "cjpg/results_normal_page_01.html"),
            content_type="text/html; charset=utf-8",
        )
    ),
}


@pytest.fixture(autouse=True)
def portal_falso(mocker) -> Iterator[None]:
    """Sem Chrome; só os pedidos registrados passam."""
    trocar_o_chrome_dos_tokens(mocker)
    with responses.mock:
        yield


def test_todo_cjsg_e_todo_cjpg_estao_na_lista():
    """O raspador novo entra em ``BUSCAS``, e o teste abaixo confere a pausa dele."""
    com_busca = {
        (sigla, metodo) for sigla in _SCRAPERS for metodo in ("cjsg", "cjpg")
        if callable(getattr(classe_da_sigla(sigla), metodo, None))
    }
    assert com_busca - BUSCAS.keys() == set()


@pytest.mark.parametrize(("sigla", "metodo"), BUSCAS, ids=[" ".join(chave) for chave in BUSCAS])
def test_buscas_seguidas_de_uma_pagina_esperam_o_sleep_time(sigla, metodo, pausas, tmp_path, mocker):
    """O primeiro pedido da segunda busca sai a ``sleep_time`` ou mais do último pedido da primeira."""
    busca = BUSCAS[sigla, metodo]
    busca.registrar()
    ate_o_pedido: list[float] = []  # o que já se esperou quando cada resposta chega

    def anotar(resposta: Any) -> Any:
        ate_o_pedido.append(sum(pausas))
        return resposta

    mocker.patch.object(responses.mock, "response_callback", anotar)
    raspador = jus.scraper(sigla, sleep_time=SLEEP_TIME)
    if hasattr(raspador, "set_download_path"):
        raspador.set_download_path(str(tmp_path))
    buscar = getattr(raspador, metodo)

    buscar(busca.pesquisa, paginas=1, **busca.argumentos)
    da_primeira = len(ate_o_pedido)
    buscar(busca.pesquisa, paginas=1, **busca.argumentos)

    assert 0 < da_primeira < len(ate_o_pedido)
    assert ate_o_pedido[da_primeira] - ate_o_pedido[da_primeira - 1] >= busca.pausa
