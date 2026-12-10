"""Intervalo mínimo entre pedidos, comum ao eSAJ e ao TSE."""
import copy
import pickle
import threading
import time

import pytest

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.core.intervalo import IntervaloEntrePedidos
from tests._helpers import relogio_do_intervalo


def test_primeiro_pedido_nao_espera(mocker):
    pausas = relogio_do_intervalo(mocker, 100.0)

    with IntervaloEntrePedidos().pedido(10):
        pass

    assert pausas == []


def test_espera_so_o_que_falta_desde_o_fim_do_pedido_anterior(mocker):
    # Fim do primeiro em 100; o segundo chega em 103 e termina em 110.
    pausas = relogio_do_intervalo(mocker, 100.0, 103.0, 110.0)
    intervalo = IntervaloEntrePedidos()

    with intervalo.pedido(10):
        pass
    with intervalo.pedido(10):
        pass

    assert pausas == [7.0]


def test_intervalo_ja_cumprido_nao_espera(mocker):
    pausas = relogio_do_intervalo(mocker, 100.0, 111.0, 112.0)
    intervalo = IntervaloEntrePedidos()

    with intervalo.pedido(10):
        pass
    with intervalo.pedido(10):
        pass

    assert pausas == []


def test_pedido_que_falha_tambem_conta(mocker):
    pausas = relogio_do_intervalo(mocker, 50.0, 51.0, 60.0)
    intervalo = IntervaloEntrePedidos()

    def pedido_que_falha() -> None:
        with intervalo.pedido(4):
            raise RuntimeError("falhou")

    with pytest.raises(RuntimeError):
        pedido_que_falha()
    with intervalo.pedido(4):
        pass

    assert pausas == [3.0]


def test_intervalo_zero_nao_espera(mocker):
    pausas = relogio_do_intervalo(mocker, 100.0, 100.0)
    intervalo = IntervaloEntrePedidos()

    with intervalo.pedido(0):
        pass
    with intervalo.pedido(0):
        pass

    assert pausas == []


def test_cada_pedido_usa_o_proprio_intervalo(mocker):
    pausas = relogio_do_intervalo(mocker, 100.0, 101.0, 102.0)
    intervalo = IntervaloEntrePedidos()

    with intervalo.pedido(10):
        pass
    with intervalo.pedido(2):
        pass

    assert pausas == [1.0]


def test_pedido_marcado_conta_como_o_anterior(mocker):
    # A página 1, feita fora do objeto, chega em 100; a 2 começa em 101.
    pausas = relogio_do_intervalo(mocker, 100.0, 101.0, 102.0)
    intervalo = IntervaloEntrePedidos()

    intervalo.marcar_pedido()
    with intervalo.pedido(4):
        pass

    assert pausas == [3.0]


def test_pedido_aninhado_nao_espera_de_novo(mocker):
    # O de fora espera até 104; o de dentro começa em 104 e acha o anterior em 100.
    pausas = relogio_do_intervalo(mocker, 100.0, 101.0, 104.0, 105.0, 106.0)
    intervalo = IntervaloEntrePedidos()

    intervalo.marcar_pedido()
    with intervalo.pedido(4), intervalo.pedido(4):
        pass

    assert pausas == [3.0]


def test_threads_fazem_um_pedido_por_vez():
    intervalo = IntervaloEntrePedidos()
    dentro = 0
    maximo = 0

    def pedido() -> None:
        nonlocal dentro, maximo
        with intervalo.pedido(0):
            dentro += 1
            maximo = max(maximo, dentro)
            time.sleep(0.01)
            dentro -= 1

    threads = [threading.Thread(target=pedido) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert maximo == 1


def _por_pickle(objeto):
    return pickle.loads(pickle.dumps(objeto))


@pytest.mark.parametrize("copiar", [copy.deepcopy, _por_pickle], ids=["deepcopy", "pickle"])
def test_copia_espera_desde_o_mesmo_pedido(mocker, copiar):
    # O pedido do original acaba em 100; o da cópia começa em 103 e espera os 7 s que faltam.
    pausas = relogio_do_intervalo(mocker, 100.0, 103.0, 110.0)
    intervalo = IntervaloEntrePedidos()
    with intervalo.pedido(10):
        pass

    copia = copiar(intervalo)
    with copia.pedido(10):
        pass

    assert pausas == [7.0]


@pytest.mark.parametrize("sigla", sorted(_SCRAPERS))
def test_raspador_aceita_pickle_e_deepcopy(sigla):
    """O intervalo de todo raspador HTTP vai sem a trava: o raspador vai a um worker de ``multiprocessing``."""
    raspador = jus.scraper(sigla)

    for copia in (_por_pickle(raspador), copy.deepcopy(raspador)):
        assert type(copia) is type(raspador)
