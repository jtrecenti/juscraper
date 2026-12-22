"""O que o STM manda ao portal e ao eproc: o perfil HTTP de cada pedido, os formulários e o intervalo entre pedidos.

O perfil se vê pelo ``timeout`` ajustado com ``politica=``: o pedido que sai
sem o perfil dele leva o prazo padrão, e não o ajustado.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts.stm.download import build_modal_params
from juscraper.courts.stm.listar_sessoes_parse import EPROC_URL
from juscraper.courts.stm.modais import MODAL_URL
from juscraper.courts.stm.sessoes_download import ACAO_PAUTA, ACAO_SESSOES
from tests._helpers import corpo_form_enviado, load_sample, load_sample_bytes, params_enviados, timeout_enviado
from tests.stm._cjsg import add_page
from tests.stm._inteiro_teor_contract import URL_EPROC, _pdf
from tests.stm._modais_contract import ID, _modal
from tests.stm._movimentacoes_contract import COM_DOCUMENTO, COMPLEMENTO_E_DOCUMENTO
from tests.stm._movimentacoes_contract import _add as _add_movimentacoes
from tests.stm._processos_contract import AER_FISICO, _add_aer
from tests.stm._sessoes_contract import OUTRA_SESSAO, SESSAO_GRANDE, _add_pauta, _add_sessoes, _json

pytestmark = pytest.mark.usefixtures("pausas")  # o relógio do intervalo parado, sem dormir


def _cjsg() -> None:
    add_page('"corrupção ativa"', 1, "results_normal_page_02.html")


def _processos() -> None:
    _add_aer(1)
    _add_aer(2)


def _sessoes() -> None:
    _add_sessoes(1, _json("sessoes/primeiro_trimestre_2024.json"))


def _pauta() -> None:
    _add_pauta(SESSAO_GRANDE, 0, _json("pautas/pauta_38_processos.json"))


# Perfil, como registrar a resposta e a chamada que a pede.
_CASOS: list[tuple[str, Callable[[], None], Callable[[Any, Any], Any]]] = [
    ("cjsg", _cjsg, lambda stm, _: stm.cjsg('"corrupção ativa"', paginas=1)),
    ("processos", _processos, lambda stm, _: stm.listar_processos(**AER_FISICO)),
    ("modais", lambda: _modal(ID, "notas", "notas.html"), lambda stm, _: stm.baixar_modais([ID], tipos=["notas"])),
    (
        "movimentacoes",
        lambda: _add_movimentacoes(COM_DOCUMENTO, "com_documento.html"),
        lambda stm, _: stm.movimentacoes(COM_DOCUMENTO),
    ),
    ("sessoes", _sessoes, lambda stm, _: stm.listar_sessoes()),
    ("sessoes", _pauta, lambda stm, _: stm.pautas(SESSAO_GRANDE)),
    ("inteiro_teor", lambda: _pdf(URL_EPROC), lambda stm, pasta: stm.baixar_inteiro_teor(URL_EPROC, pasta)),
]


@responses.activate
@pytest.mark.parametrize(
    ("perfil", "registrar", "chamar"),
    _CASOS,
    ids=["cjsg", "processos", "modais", "movimentacoes", "sessoes", "pautas", "inteiro_teor"],
)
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
    responses.add(
        responses.GET,
        MODAL_URL,
        body=load_sample_bytes("stm", "modais/notas.html"),
        headers={"Content-Type": "text/html"},
        match=[query_param_matcher(build_modal_params("jurisprudencia", ID, "notas"))],
    )

    df = jus.scraper("stm", sleep_time=0).baixar_modais([ID], tipos=["notas"])

    assert df["html"].iloc[0] == load_sample("stm", "modais/notas.html")


@responses.activate
def test_lotes_esperam_o_sleep_time_entre_os_pedidos(pausas):
    """Entre as pautas, entre as movimentações e entre os modais de dois itens, a mesma espera."""
    pauta = _json("pautas/pauta_38_processos.json")
    _add_pauta(SESSAO_GRANDE, 0, pauta)
    _add_pauta(OUTRA_SESSAO, 0, pauta)
    _add_movimentacoes(COM_DOCUMENTO, "com_documento.html")
    _add_movimentacoes(COMPLEMENTO_E_DOCUMENTO, "complemento_e_documento.html")
    _modal(ID, "notas", "notas.html")
    _modal(ID, "thesaurus", "thesaurus.html")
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
    pauta = _json("pautas/pauta_38_processos.json")
    primeiro = dict(pauta, data=pauta["data"][:20])
    segundo = dict(pauta, data=pauta["data"][20:])
    _add_pauta(SESSAO_GRANDE, 0, primeiro)
    _add_pauta(SESSAO_GRANDE, 20, segundo)

    df = jus.scraper("stm", sleep_time=3).pautas(SESSAO_GRANDE)

    assert len(df) == 38
    assert [corpo_form_enviado(chamada.request)["start"] for chamada in responses.calls] == ["0", "20"]
    assert pausas == [3]


def test_cjsg_sem_pesquisa_e_recusado_antes_do_pedido():
    with pytest.raises(TypeError, match="pesquisa"):
        jus.scraper("stm").cjsg()


@responses.activate
def test_listar_processos_pede_so_as_paginas_pedidas():
    _add_aer(1)

    df = jus.scraper("stm", sleep_time=0).listar_processos(**AER_FISICO, paginas=1)

    assert [params_enviados(chamada.request)["start"] for chamada in responses.calls] == ["0"]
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
