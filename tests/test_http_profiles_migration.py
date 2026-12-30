"""Contratos dos timeouts que os raspadores passam ao core HTTP."""

import importlib

import pytest
import responses

from juscraper.courts.tjes.client import TJESScraper
from juscraper.courts.tjpe.client import TJPEScraper
from juscraper.courts.tjpr.client import TJPRScraper
from tests._helpers import perfis_efetivos, timeout_enviado
from tests.tjes._cjsg_contract import BASE as TJES_BASE
from tests.tjpe._cpopg_contract import CNJ, registrar_busca, registrar_form
from tests.tjpr._helpers import add_ementa_completa, add_home, add_search_page


@pytest.mark.parametrize(
    ("modulo", "classe", "perfil", "timeout"),
    [
        ('courts.stf', 'STFScraper', 'cjsg', 60),
        ('courts.tjba', 'TJBAScraper', 'cjsg', 60),
        ('courts.tjdft', 'TJDFTScraper', 'cjsg', 10),
        ('courts.tjes', 'TJESScraper', 'cjsg', 60),
        ('courts.tjgo', 'TJGOScraper', 'cjsg', 90),
        ('courts.tjgo', 'TJGOScraper', 'acordao', 90),
        ('courts.tjmt', 'TJMTScraper', 'busca', 60),
        ('courts.tjpa', 'TJPAScraper', 'cjsg', 30),
        ('courts.tjpb', 'TJPBScraper', 'classes', 30),
        ('courts.tjpb', 'TJPBScraper', 'cjsg', 30),
        ('courts.tjpb', 'TJPBScraper', 'acordao', 60),
        ('courts.tjpe', 'TJPEScraper', 'cjsg', 30),
        ('courts.tjpe', 'TJPEScraper', 'cpopg', 30),
        ('courts.tjpi', 'TJPIScraper', 'cjsg', 30),
        ('courts.tjpi', 'TJPIScraper', 'acordao', 60),
        ('courts.tjpr', 'TJPRScraper', 'cjsg', 60),
        ('courts.tjpr', 'TJPRScraper', 'ementa', 30),
        ('courts.tjpr', 'TJPRScraper', 'inteiro_teor', 60),
        ('courts.tjrj', 'TJRJScraper', 'formulario', 30),
        ('courts.tjrj', 'TJRJScraper', 'cjsg', 60),
        ('courts.tjrn', 'TJRNScraper', 'cjsg', 30),
        ('courts.tjro', 'TJROScraper', 'cjsg', 60),
        ('courts.tjrr', 'TJRRScraper', 'formulario', 30),
        ('courts.tjrr', 'TJRRScraper', 'cjsg', 60),
        ('courts.tjsc', 'TJSCScraper', 'cjsg', 120),
        ('courts.trf2', 'TRF2Scraper', 'cjsg', 120),
        ('courts.trf2', 'TRF2Scraper', 'acordao', 60),
        ('courts.trf4', 'TRF4Scraper', 'cjsg', 120),
        ('courts.trf4', 'TRF4Scraper', 'acordao', 60),
        ('courts.tjto', 'TJTOScraper', 'ementa', 30),
        ('courts.tjto', 'TJTOScraper', 'cjsg', 60),
        ('aggregators.cnj', 'CNJScraper', 'listagem', 60.0),
        ('aggregators.cnj', 'CNJScraper', 'documento', 120.0),
        ('aggregators.comunica_cnj', 'ComunicaCNJScraper', 'listagem', 60.0),
        ('aggregators.falcao', 'FalcaoScraper', 'listagem', 30.0),
        ('courts.trf1', 'TRF1Scraper', 'api', (10.0, 60.0)),
        ('courts.trf1', 'TRF1Scraper', 'documento', (10.0, 120.0)),
        ('courts.trf5', 'TRF5Scraper', 'cpopg', 30),
        ('courts.tjac', 'TJACScraper', 'cjsg', 30),
        ('courts.tjac', 'TJACScraper', 'documento', 60),
        ('courts.tjac', 'TJACScraper', 'arvore', 60),
    ],
)
def test_timeout_esta_no_perfil_ajustavel(modulo, classe, perfil, timeout):
    scraper_cls = getattr(importlib.import_module(f"juscraper.{modulo}.client"), classe)
    scraper = scraper_cls(politica={perfil: {"timeout": 7}})
    assert scraper_cls.perfis_http[perfil].timeout == timeout
    assert perfis_efetivos(scraper)[perfil].timeout == 7


def test_json_obrigatorio_esta_nos_perfis_de_busca():
    for modulo, classe, perfil in (
        ("courts.tjes", "TJESScraper", "cjsg"),
        ("courts.tjmt", "TJMTScraper", "busca"),
        ("aggregators.falcao", "FalcaoScraper", "listagem"),
    ):
        scraper_cls = getattr(importlib.import_module(f"juscraper.{modulo}.client"), classe)
        assert scraper_cls.perfis_http[perfil].expect_json is True


@responses.activate
def test_tjes_requisicao_usa_timeout_ajustado():
    responses.add(responses.GET, TJES_BASE, json={"docs": [], "total": 0, "total_pages": 0})

    brutos = TJESScraper(politica={"cjsg": {"timeout": 7}}).cjsg_download("teste", paginas=[1])
    assert brutos == [{"docs": [], "total": 0, "total_pages": 0}]
    assert [timeout_enviado(chamada.request) for chamada in responses.calls] == [7]


@responses.activate
def test_tjpe_repassa_politica_ao_cliente_cpopg():
    """O ``cpopg`` delega a outro cliente, que recebe a ``politica`` do raspador público."""
    registrar_form()
    registrar_busca("cpopg/search_no_results.html")

    with pytest.warns(UserWarning, match="nao_encontrado"):
        TJPEScraper(sleep_time=0, politica={"cpopg": {"timeout": 7}}).cpopg(CNJ)
    assert {timeout_enviado(chamada.request) for chamada in responses.calls} == {7}


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_tjpr_requisicoes_usam_os_timeouts_ajustados():
    """Home e busca saem pelo perfil ``cjsg``; as ementas da página, pelo ``inteiro_teor``; a individual, ``ementa``."""
    add_home()
    add_search_page("teste", 1, "cjsg/results_normal_page_01.html")
    add_ementa_completa(cidh=True)
    scraper = TJPRScraper(politica={"cjsg": {"timeout": 7}, "inteiro_teor": {"timeout": 6}, "ementa": {"timeout": 5}})

    brutos = scraper.cjsg_download("teste", paginas=1)
    assert [timeout_enviado(chamada.request) for chamada in responses.calls] == [7, 7, 6]

    responses.calls.reset()
    scraper.cjsg_parse(brutos, incluir_corte_idh=True)
    assert {timeout_enviado(chamada.request) for chamada in responses.calls} == {5}
