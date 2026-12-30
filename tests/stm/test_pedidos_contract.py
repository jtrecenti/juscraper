"""O que o STM manda ao portal e ao eproc: o perfil HTTP de cada pedido, os formulários e o intervalo entre pedidos.

O perfil se vê pelo ``timeout`` ajustado com ``politica=``: o pedido que sai
sem o perfil dele leva o prazo padrão, e não o ajustado.
"""
from __future__ import annotations

import pytest
import responses

import juscraper as jus
from juscraper.courts.stm.listar_sessoes_parse import EPROC_URL
from juscraper.courts.stm.sessoes_download import ACAO_PAUTA, ACAO_SESSOES
from tests._baixar_um import baixar_um
from tests._helpers import corpo_form_enviado, load_sample, params_enviados, timeout_enviado
from tests._listas_de_opcoes import buscas_feitas, registrar_listas
from tests.stm._cjsg import add_page
from tests.stm._inteiro_teor_contract import URL_EPROC, registrar_pdf
from tests.stm._modais_contract import ID, registrar_modal
from tests.stm._movimentacoes_contract import COM_DOCUMENTO, COMPLEMENTO_E_DOCUMENTO
from tests.stm._movimentacoes_contract import registrar_movimentacoes as _add_movimentacoes
from tests.stm._processos_contract import AER_FISICO, add_aer
from tests.stm._sessoes_contract import OUTRA_SESSAO, SESSAO_GRANDE, add_pauta, add_sessoes, amostra_json

pytestmark = pytest.mark.usefixtures("pausas")  # o relógio do intervalo parado, sem dormir


def _cjsg() -> None:
    add_page('"corrupção ativa"', 1, "results_normal_page_02.html")


def _processos() -> None:
    registrar_listas("stm")
    add_aer(1)
    add_aer(2)


def _sessoes() -> None:
    add_sessoes(1, amostra_json("sessoes/primeiro_trimestre_2024.json"))


def _pauta() -> None:
    add_pauta(SESSAO_GRANDE, 0, amostra_json("pautas/pauta_38_processos.json"))


# Perfil, como registrar a resposta e a chamada que a pede.
_CASOS = [
    pytest.param("cjsg", _cjsg, lambda stm, _: stm.cjsg('"corrupção ativa"', paginas=1), id="cjsg"),
    pytest.param("processos", _processos, lambda stm, _: stm.listar_processos(**AER_FISICO), id="processos"),
    pytest.param(
        "modais",
        lambda: registrar_modal(ID, "notas", "notas.html"),
        lambda stm, _: stm.baixar_modais([ID], tipos=["notas"]),
        id="modais",
    ),
    pytest.param(
        "movimentacoes",
        lambda: _add_movimentacoes(COM_DOCUMENTO, "com_documento.html"),
        lambda stm, _: stm.movimentacoes(COM_DOCUMENTO),
        id="movimentacoes",
    ),
    pytest.param("sessoes", _sessoes, lambda stm, _: stm.listar_sessoes(), id="sessoes"),
    pytest.param("sessoes", _pauta, lambda stm, _: stm.pautas(SESSAO_GRANDE), id="pautas"),
    pytest.param(
        "inteiro_teor",
        lambda: registrar_pdf(URL_EPROC),
        lambda stm, pasta: baixar_um(stm.baixar_inteiros_teores, pasta, url_inteiro_teor=URL_EPROC),
        id="inteiro_teor",
    ),
]


@responses.activate
@pytest.mark.parametrize(("perfil", "registrar", "chamar"), _CASOS)
def test_cada_pedido_vai_com_o_prazo_ajustado_do_seu_perfil(perfil, registrar, chamar, tmp_path):
    registrar()
    stm = jus.scraper("stm", sleep_time=0, politica={perfil: {"timeout": 7}})

    chamar(stm, tmp_path)

    assert responses.calls
    assert [timeout_enviado(chamada.request) for chamada in responses.calls] == [7] * len(responses.calls)


@responses.activate
def test_formulario_da_lista_de_sessoes_e_da_pauta_como_os_da_tela_do_eproc():
    """Os campos vazios da tela vão também: o matcher do ``responses`` não os vê."""
    _sessoes()
    _pauta()
    stm = jus.scraper("stm", sleep_time=0)

    stm.listar_sessoes()
    stm.pautas(SESSAO_GRANDE)

    sessoes, pauta = (chamada.request for chamada in responses.calls)
    assert sessoes.url == f"{EPROC_URL}?acao={ACAO_SESSOES.replace('/', '%2F')}"
    assert corpo_form_enviado(sessoes) == {
        "selOrgao": "",
        "txtDataInicial": "",
        "txtDataFinal": "",
        "selTipoSessaoJulgamento": "",
        "hdnInfraTipoPagina": "1",
        "draw": "1",
        "start": "0",
        "length": "100",
    }
    assert pauta.url == f"{EPROC_URL}?acao={ACAO_PAUTA.replace('/', '%2F')}"
    assert corpo_form_enviado(pauta) == {
        "idSessao": SESSAO_GRANDE, "txtNumProcesso": "", "draw": "1", "start": "0", "length": "100"
    }
    assert sessoes.headers["X-Requested-With"] == pauta.headers["X-Requested-With"] == "XMLHttpRequest"


@responses.activate
def test_modal_sem_charset_e_lido_em_utf8():
    """Sem ``charset``, o ``requests`` leria o modal em latin-1; o portal manda UTF-8."""
    registrar_modal(ID, "notas", "notas.html", content_type="text/html")

    df = jus.scraper("stm", sleep_time=0).baixar_modais([ID], tipos=["notas"])

    assert df["html"].iloc[0] == load_sample("stm", "modais/notas.html")


@responses.activate
def test_lotes_esperam_o_sleep_time_entre_os_pedidos(pausas):
    """Entre as pautas, entre as movimentações e entre os modais de dois itens, a mesma espera."""
    pauta = amostra_json("pautas/pauta_38_processos.json")
    add_pauta(SESSAO_GRANDE, 0, pauta)
    add_pauta(OUTRA_SESSAO, 0, pauta)
    _add_movimentacoes(COM_DOCUMENTO, "com_documento.html")
    _add_movimentacoes(COMPLEMENTO_E_DOCUMENTO, "complemento_e_documento.html")
    registrar_modal(ID, "notas", "notas.html")
    registrar_modal(ID, "thesaurus", "thesaurus.html")
    stm = jus.scraper("stm", sleep_time=3)

    stm.pautas([SESSAO_GRANDE, OUTRA_SESSAO])
    assert pausas == [3]
    stm.movimentacoes([COM_DOCUMENTO, COMPLEMENTO_E_DOCUMENTO])
    assert pausas == [3, 3]
    stm.baixar_modais([ID], tipos=["notas", "thesaurus"])
    assert pausas == [3, 3, 3]


@responses.activate
def test_trechos_da_pauta_esperam_o_sleep_time(pausas):
    """A pauta que veio com menos processos que o ``recordsTotal`` pede o trecho seguinte depois da espera."""
    pauta = amostra_json("pautas/pauta_38_processos.json")
    primeiro = dict(pauta, data=pauta["data"][:20])
    segundo = dict(pauta, data=pauta["data"][20:])
    add_pauta(SESSAO_GRANDE, 0, primeiro)
    add_pauta(SESSAO_GRANDE, 20, segundo)

    df = jus.scraper("stm", sleep_time=3).pautas(SESSAO_GRANDE)

    assert len(df) == 38
    assert [corpo_form_enviado(chamada.request)["start"] for chamada in responses.calls] == ["0", "20"]
    assert pausas == [3]


def test_cjsg_sem_pesquisa_e_recusado_antes_do_pedido():
    with pytest.raises(TypeError, match="pesquisa"):
        jus.scraper("stm").cjsg()


@responses.activate
def test_listar_processos_pede_so_as_paginas_pedidas():
    registrar_listas("stm")
    add_aer(1)

    df = jus.scraper("stm", sleep_time=0).listar_processos(**AER_FISICO, paginas=1)

    assert [params_enviados(pedido)["start"] for pedido in buscas_feitas()] == ["0"]
    assert len(df) == 200


@responses.activate
def test_cjsg_com_retomada_completa_volta_da_pasta_sem_pedido(tmp_path):
    _cjsg()
    stm = jus.scraper("stm", sleep_time=0)
    primeira = stm.cjsg('"corrupção ativa"', paginas=1, retomada=tmp_path)
    responses.reset()

    segunda = stm.cjsg('"corrupção ativa"', paginas=1, retomada=tmp_path)

    assert len(responses.calls) == 0
    assert len(segunda) == len(primeira) == 100
    assert segunda["id_documento"].tolist() == primeira["id_documento"].tolist()
