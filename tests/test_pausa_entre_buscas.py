"""A pausa entre chamadas seguidas de busca vale por raspador, em todo ``cjsg`` e ``cjpg``.

Uma busca de uma página é, em quase todo portal, um pedido só: com um intervalo novo a cada chamada, um laço de buscas
curtas sai sem pausa nenhuma. O intervalo é o da instância (``HTTPScraper.intervalo_entre_pedidos``).
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
import responses

import juscraper as jus
from juscraper.courts.tse.download import INTERVALO_BUSCA
from tests._buscas_de_uma_pagina import cjpg_do_tjto, com_o_metodo, decisoes_do_tjmg, tse
from tests._cjsg_samples_contract import CENARIOS, PORTAIS
from tests._eproc.trf import adicionar_pagina
from tests._esaj._portal_cjpg import PortalFalso
from tests._helpers import trocar_o_chrome_dos_tokens
from tests.stf._collection_helpers import Source, make_rows
from tests.stm import _cjsg as stm
from tests.tjes._cjsg_contract import TAMANHO_DOS_SAMPLES as TAMANHO_TJES
from tests.tjes._cjsg_contract import _add_page as pagina_tjes
from tests.tjgo import _helpers as tjgo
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


def _eproc_dos_trfs(sigla: str, sample: str = "cjsg/results_normal_page_01.html") -> Busca:
    return Busca(lambda: adicionar_pagina(sigla, TERMO, 1, sample))


def _tjrr() -> None:
    tjrr.add_get_initial()
    add_post_initial("cjsg/step_02_search.html")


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
    ("tse", "cjsg"): Busca(tse, pausa=INTERVALO_BUSCA),
    ("trf2", "cjsg"): _eproc_dos_trfs("trf2"),
    ("trf4", "cjsg"): _eproc_dos_trfs("trf4"),
    ("trf4", "cjpg"): _eproc_dos_trfs("trf4", "cjpg/sentencas.html"),
    ("stf", "listar_decisoes"): Busca(lambda: Source(make_rows(1)).install()),
    ("tjes", "cjpg"): Busca(
        lambda: pagina_tjes(TERMO, 1, "cjpg/results_normal_page_01.json", core="pje1g"),
        {"tamanho_pagina": TAMANHO_TJES},
    ),
    ("tjmg", "cjpg"): Busca(decisoes_do_tjmg("sentencas", "cjpg/sentencas_page_01.html")),
    ("tjms", "cjpg"): _cjpg_do_esaj("tjms"),
    ("tjsp", "cjpg"): _cjpg_do_esaj("tjsp"),
    ("tjto", "cjpg"): Busca(cjpg_do_tjto),
}


@pytest.fixture(autouse=True)
def portal_falso(mocker) -> Iterator[None]:
    """Sem Chrome; só os pedidos registrados passam."""
    trocar_o_chrome_dos_tokens(mocker)
    with responses.mock:
        yield


def test_todo_cjsg_e_todo_cjpg_estao_na_lista():
    """O raspador novo entra em ``BUSCAS``, e o teste abaixo confere a pausa dele."""
    assert set(com_o_metodo()) - BUSCAS.keys() == set()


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


def test_tjmg_pasta_de_retomada_completa_volta_sem_espera(pausas, tmp_path):
    """A chamada que não faz pedido não espera o anterior, nem conta como um."""
    BUSCAS["tjmg", "cjpg"].registrar()
    tjmg = jus.scraper("tjmg", sleep_time=SLEEP_TIME)
    tjmg.cjpg(TERMO, paginas=1, retomada=tmp_path / "coleta")
    pedidos = len(responses.calls)

    tjmg.cjpg(TERMO, paginas=1, retomada=tmp_path / "coleta")

    assert (len(responses.calls), pausas) == (pedidos, [])
