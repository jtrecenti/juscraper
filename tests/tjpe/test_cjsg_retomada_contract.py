"""Contrato da ``retomada=`` no cjsg do TJPE: a busca dos dois meios e a dividida por data, interrompidas e retomadas.

Os portais de mentira são os de ``test_cjsg_meios_contract.py`` (a busca dos
físicos e depois a dos eletrônicos, duas páginas cada) e de
``test_cjsg_teto_contract.py`` (a escolha no teto de 12 a 13/01/2010, partida
em dois dias: o 13 com 4 acórdãos numa página, o 12 sem documento). Cada
sessão registra os pedidos que espera, na ordem (``OrderedRegistry``, que
consome cada um ao responder): o pedido a mais, ou o que sobrar, reprova o teste.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pandas as pd
import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from tests._pyarrow import requer_pyarrow
from tests.tjpe.test_cjsg_contract import BOTAO_ACORDAOS, BOTAO_MONOCRATICAS, CONSULTA_URL, RESULTADO_URL
from tests.tjpe.test_cjsg_meios_contract import _add_busca
from tests.tjpe.test_cjsg_teto_contract import _add_busca_com_datas, _add_lista, _cjsg

pytestmark = [
    requer_pyarrow,
    pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning", "ignore:.*somaram:UserWarning"),
]


@pytest.fixture(autouse=True)
def _portal(mocker):
    mocker.patch("time.sleep")
    with responses.mock:
        yield


@contextmanager
def _sessao() -> Iterator[responses.RequestsMock]:
    """Os pedidos de uma sessão, registrados no bloco na ordem esperada; ao sair, todos têm de ter sido feitos."""
    responses.mock.reset()
    responses.mock._set_registry(OrderedRegistry)  # noqa: SLF001 - o registro ordenado entre sessões, como em activate
    yield responses.mock
    assert responses.mock.registered() == []


def _meios(tmp_path=None, **kwargs) -> pd.DataFrame:
    return jus.scraper("tjpe").cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path, **kwargs)


def test_meios_interrompidos_no_segundo_retomam_sem_pedir_as_paginas_do_primeiro(tmp_path):
    with _sessao():
        _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
        _add_busca("ELETRONICO", "eletronico_resultado.html", "eletronico_pagina_02.xml")
        sem_retomada = _meios()

    with _sessao() as rsps:
        _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
        _add_busca("ELETRONICO", "eletronico_resultado.html")
        rsps.add(responses.POST, RESULTADO_URL, status=404)
        with pytest.raises(ColetaParcialError, match="mesma retomada=") as erro:
            _meios(tmp_path)
    assert list(erro.value.resultado["meio_tramitacao"]) == ["FISICO"] * 10 + ["ELETRONICO"] * 5

    # Os físicos, completos, só abrem a busca (o total de agora); dos eletrônicos, só falta a página 2.
    with _sessao() as rsps:
        _add_busca("FISICO", "simples_resultado.html")
        _add_busca("ELETRONICO", "eletronico_resultado.html", "eletronico_pagina_02.xml")
        df = _meios(tmp_path)
        assert len(rsps.calls) == 7

    pd.testing.assert_frame_equal(df, sem_retomada)


def test_falha_ao_abrir_o_segundo_meio_levanta_com_a_pasta(tmp_path):
    with _sessao() as rsps:
        _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
        rsps.add(responses.GET, CONSULTA_URL, status=404)
        with pytest.raises(ColetaParcialError, match="Parou na busca com meio_tramitacao='ELETRONICO'") as erro:
            _meios(tmp_path)

    assert list(erro.value.resultado["meio_tramitacao"]) == ["FISICO"] * 10


def _teto(sessao_da_janela_12) -> None:
    """A busca no teto e a janela do dia 13, com a lista; ``sessao_da_janela_12`` registra a do dia 12."""
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
    _add_busca_com_datas("13/01/2010", "13/01/2010", "cjsg/escolha_janela.html")
    _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")
    sessao_da_janela_12()


def _janela_12() -> None:
    _add_busca_com_datas("12/01/2010", "12/01/2010", "cjsg/no_results_todos.html")


def test_divisao_interrompida_retoma_sem_abrir_a_janela_completa(tmp_path):
    with _sessao():
        _teto(_janela_12)
        sem_retomada = _cjsg()

    # O dia 13 vai para a pasta; a busca do dia 12 cai ao abrir.
    with _sessao() as rsps:
        _teto(lambda: rsps.add(responses.GET, CONSULTA_URL, status=404))
        parou = r"mesma retomada=.*Parou na janela de data_julgamento de 2010-01-12"
        with pytest.raises(ColetaParcialError, match=parou):
            _cjsg(retomada=tmp_path)

    # A retomada abre a busca original (o total de agora) e a janela do dia 12; a do 13 não é aberta de novo.
    with _sessao() as rsps:
        _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
        _janela_12()
        df = _cjsg(retomada=tmp_path)
        assert len(rsps.calls) == 4

    pd.testing.assert_frame_equal(df, sem_retomada)

    # Completa, só a busca original.
    with _sessao() as rsps:
        _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
        pd.testing.assert_frame_equal(_cjsg(retomada=tmp_path), sem_retomada)
        assert len(rsps.calls) == 2


def _inventario(retomada=None) -> pd.DataFrame:
    return jus.scraper("tjpe").cjsg(
        "inventário",
        data_julgamento_inicio="14/01/2025",
        data_julgamento_fim="15/01/2025",
        meio_tramitacao="ELETRONICO",
        tipo_decisao="todos",
        retomada=retomada,
    )


def _divisao_de_inventario(botao: str | None, janela_14=None) -> None:
    """Uma divisão do cenário de ``test_todos_no_teto_sem_acordao_nas_janelas_refaz_com_as_monocraticas``."""
    _add_busca_com_datas("14/01/2025", "15/01/2025", "cjsg/escolha_teto.html", meio="ELETRONICO")
    _add_busca_com_datas("15/01/2025", "15/01/2025", "cjsg/um_documento_escolha.html", meio="ELETRONICO")
    if botao:
        _add_lista(botao, "cjsg/um_documento_resultado.html")
    if janela_14 is None:
        _add_busca_com_datas("14/01/2025", "14/01/2025", "cjsg/no_results_todos.html", meio="ELETRONICO")
    else:
        janela_14()


def test_todos_sem_acordao_retoma_cada_divisao_na_sua_parte(tmp_path):
    """Em ``"todos"``, a divisão dos acórdãos e a das monocráticas visitam as mesmas janelas, cada uma na sua parte.

    A retomada não refaz a dos acórdãos, já completa e vazia, e continua a das
    monocráticas na janela que faltou.
    """
    with _sessao():
        _divisao_de_inventario(None)
        _divisao_de_inventario(BOTAO_MONOCRATICAS)
        sem_retomada = _inventario()
    assert len(sem_retomada) == 1

    with _sessao() as rsps:
        _divisao_de_inventario(None)
        _divisao_de_inventario(BOTAO_MONOCRATICAS, lambda: rsps.add(responses.GET, CONSULTA_URL, status=404))
        with pytest.raises(ColetaParcialError, match="Parou na janela de data_julgamento de 2025-01-14"):
            _inventario(tmp_path)

    # A busca original, para ler o total de agora, e a janela do dia 14 das monocráticas; mais nada.
    with _sessao() as rsps:
        _add_busca_com_datas("14/01/2025", "15/01/2025", "cjsg/escolha_teto.html", meio="ELETRONICO")
        _add_busca_com_datas("14/01/2025", "14/01/2025", "cjsg/no_results_todos.html", meio="ELETRONICO")
        df = _inventario(tmp_path)
        assert len(rsps.calls) == 4

    pd.testing.assert_frame_equal(df, sem_retomada)


def test_parametro_diferente_na_mesma_pasta_levanta_antes_da_busca(tmp_path):
    with _sessao():
        _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
        _meios(tmp_path, meio_tramitacao="FISICO")

    with _sessao(), pytest.raises(ValueError, match="tipo_decisao"):
        _meios(tmp_path, meio_tramitacao="FISICO", tipo_decisao="todos")


def test_busca_que_passa_do_teto_na_retomada_levanta_sem_dividir(tmp_path):
    """A busca baixada sem divisão que agora chega ao teto não é dividida: baixaria de novo o que a pasta tem."""
    with _sessao():
        _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_janela.html")
        _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")
        assert len(_cjsg(retomada=tmp_path)) == 4

    with _sessao() as rsps:
        _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
        with pytest.raises(ValueError, match="passou do teto"):
            _cjsg(retomada=tmp_path)
        assert len(rsps.calls) == 2
