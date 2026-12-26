"""O repasse das páginas (``BuscaComTeto.repassadas``): o portal sem ordem estável não perde nem repete decisões."""
from __future__ import annotations

import random
from dataclasses import replace

import pandas as pd
import pytest
from tqdm import tqdm

from juscraper.core.exceptions import ColetaParcialError
from juscraper.utils.divisao import OpcoesDaColeta, baixar_com_teto
from juscraper.utils.pagination import selecao_de_paginas
from tests.utils._divisao_por_data import (  # noqa: F401 - a fixture autouse do relógio da divisão
    _busca,
    _hoje,
    _na_pasta,
    _Portal,
    _um_por_dia,
)

# O aviso da divisão tem teste próprio em tests/utils/test_divisao_por_data.py; aqui é esperado.
pytestmark = pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning")


class _PortalInstavel(_Portal):
    """Cada pedido cai numa de duas réplicas que ordenam a janela de modo diferente: a página repete e perde itens."""

    def __init__(self, itens: list[dict], teto: int, semente: int = 1):
        super().__init__(itens, teto)
        self.sorteio = random.Random(semente)
        self.sempre_sem: int | None = None  # o id que nenhuma réplica devolve

    def buscar(self, inicio, fim, pagina):
        resposta = super().buscar(inicio, fim, pagina)
        na_janela = self._na_janela((inicio, fim))
        if self.sorteio.random() < 0.5:
            na_janela = na_janela[1:] + na_janela[:1]
        if self.sempre_sem is not None:
            na_janela = [item for item in na_janela if item["id"] != self.sempre_sem]
        corte = (pagina - 1) * 2
        return {**resposta, "itens": [dict(item) for item in na_janela[corte:corte + 2]]}


def _busca_repassando(portal: _Portal, repassadas: int = 4):
    return replace(_busca(portal), repassadas=repassadas)


def _em_memoria(portal: _Portal, **kwargs) -> list[int]:
    busca = _busca_repassando(portal)
    paginas = baixar_com_teto(busca, None, None, None, OpcoesDaColeta(auto_chunk=True, **kwargs))
    return [item["id"] for pagina in paginas for item in pagina["itens"]]


def _na_pasta_repassando(portal: _Portal, pasta, repassadas: int = 4) -> pd.DataFrame:
    busca = _busca_repassando(portal, repassadas)

    def baixar(retomada):
        return baixar_com_teto(busca, None, None, None, OpcoesDaColeta(auto_chunk=True, retomada=retomada))

    return _na_pasta(pasta, busca, baixar)


def _barras_abertas() -> set[tqdm]:
    return set(tqdm._instances)  # type: ignore[attr-defined]  # noqa: SLF001 - só ele lista as barras abertas


def _sem_repeticao_e_completo(ids: list[int], n: int) -> None:
    assert len(ids) == len(set(ids)), "decisão repetida"
    assert set(ids) == set(range(n)), "decisão faltando"


def test_portal_estavel_nao_ganha_passada_extra():
    portal = _Portal(_um_por_dia(20), teto=100)

    ids = _em_memoria(portal)

    assert len(portal.pedidos) == 10
    _sem_repeticao_e_completo(ids, 20)


def test_portal_sem_ordem_estavel_sai_completo_e_sem_repeticao_em_memoria():
    portal = _PortalInstavel(_um_por_dia(20), teto=100)

    ids = _em_memoria(portal)

    assert len(portal.pedidos) > 10  # a primeira passada perdeu decisões, e o repasse as buscou
    _sem_repeticao_e_completo(ids, 20)


def test_portal_sem_ordem_estavel_sai_completo_e_sem_repeticao_na_pasta(tmp_path):
    portal = _PortalInstavel(_um_por_dia(20), teto=100)

    df = _na_pasta_repassando(portal, tmp_path)

    assert len(portal.pedidos) > 10
    _sem_repeticao_e_completo(df["id"].tolist(), 20)


def test_retomada_no_meio_da_passada_extra_continua_dela(tmp_path, monkeypatch):
    portal = _PortalInstavel(_um_por_dia(20), teto=100)
    # A falha cai na primeira página 4 pedida depois da primeira passada: já dentro do repasse.
    original = portal.buscar
    pedidos_da_4 = []

    def buscar(inicio, fim, pagina):
        if pagina == 4:
            pedidos_da_4.append(1)
            if len(pedidos_da_4) == 2:
                raise ConnectionError("portal caiu")
        return original(inicio, fim, pagina)

    monkeypatch.setattr(portal, "buscar", buscar)
    with pytest.raises(ColetaParcialError):
        _na_pasta_repassando(portal, tmp_path)

    monkeypatch.setattr(portal, "buscar", original)
    df = _na_pasta_repassando(portal, tmp_path)

    _sem_repeticao_e_completo(df["id"].tolist(), 20)


def test_coleta_completa_na_pasta_nao_pede_nada_de_novo(tmp_path):
    _na_pasta_repassando(_PortalInstavel(_um_por_dia(20), teto=100), tmp_path)
    portal = _PortalInstavel(_um_por_dia(20), teto=100)

    df = _na_pasta_repassando(portal, tmp_path)

    assert portal.pedidos == []
    _sem_repeticao_e_completo(df["id"].tolist(), 20)


def test_falha_na_passada_extra_traz_o_que_foi_baixado_em_memoria(monkeypatch):
    portal = _PortalInstavel(_um_por_dia(20), teto=100)
    original = portal.buscar
    pedidos = []

    def buscar(inicio, fim, pagina):
        pedidos.append(pagina)
        if len(pedidos) == 12:
            raise ConnectionError("portal caiu")
        return original(inicio, fim, pagina)

    monkeypatch.setattr(portal, "buscar", buscar)
    with pytest.raises(ColetaParcialError, match="a passada 2 pelas páginas parou na página 2") as erro:
        _em_memoria(portal)

    assert len(erro.value.resultado) >= 10


@pytest.mark.parametrize("pedido_que_falha", [3, 12], ids=["primeira-passada", "passada-extra"])
def test_falha_no_meio_fecha_as_barras_de_progresso(monkeypatch, pedido_que_falha):
    """Nenhuma barra fica aberta presa ao traceback (o porquê está em ``tests/test_barras_de_progresso.py``)."""
    portal = _PortalInstavel(_um_por_dia(20), teto=100)
    original = portal.buscar
    pedidos = []

    def buscar(inicio, fim, pagina):
        pedidos.append(pagina)
        if len(pedidos) == pedido_que_falha:
            raise ConnectionError("portal caiu")
        return original(inicio, fim, pagina)

    monkeypatch.setattr(portal, "buscar", buscar)
    antes = _barras_abertas()
    with pytest.raises(ColetaParcialError) as erro:  # ``erro`` segura o traceback, e com ele as barras ainda abertas
        _em_memoria(portal)

    assert len(erro.value.resultado) > 0
    assert _barras_abertas() - antes == set()


def test_decisao_que_nenhuma_replica_devolve_fica_de_fora_com_aviso():
    portal = _PortalInstavel(_um_por_dia(20), teto=100)
    portal.sempre_sem = 7

    with pytest.warns(UserWarning, match=r"passada\(s\) pelas páginas trouxeram 19 distintos"):
        ids = _em_memoria(portal)

    assert len(ids) == len(set(ids)) == 19


@pytest.mark.filterwarnings("error:.*trouxeram 19 distintos:UserWarning")
def test_aviso_do_que_faltou_virado_erro_nao_diz_que_uma_pagina_falhou():
    portal = _PortalInstavel(_um_por_dia(20), teto=100)
    portal.sempre_sem = 7

    with pytest.raises(ColetaParcialError, match="as passadas pelas páginas acabaram") as erro:
        _em_memoria(portal)

    assert "parou na página" not in str(erro.value)
    assert len(erro.value.resultado) == 19


def test_pagina_pedida_explicitamente_nao_repassa():
    portal = _PortalInstavel(_um_por_dia(20), teto=100)
    busca = _busca_repassando(portal)

    baixar_com_teto(busca, selecao_de_paginas([1, 2]), None, None, OpcoesDaColeta(auto_chunk=True))

    assert len(portal.pedidos) == 2


def test_divisao_por_data_tambem_repassa_cada_janela():
    portal = _PortalInstavel(_um_por_dia(40), teto=12)

    ids = _em_memoria(portal)

    _sem_repeticao_e_completo(ids, 40)


def test_retomada_da_divisao_tambem_repassa_cada_janela(tmp_path):
    portal = _PortalInstavel(_um_por_dia(40), teto=12)

    df = _na_pasta_repassando(portal, tmp_path)

    _sem_repeticao_e_completo(df["id"].tolist(), 40)


class _PortalQueContaAMais(_Portal):
    """Informa um resultado a mais do que serve."""

    def buscar(self, inicio, fim, pagina):
        resposta = super().buscar(inicio, fim, pagina)
        return {**resposta, "total": resposta["total"] + 1}


def test_passada_sem_item_novo_encerra_o_repasse_com_aviso():
    portal = _PortalQueContaAMais(_um_por_dia(19), teto=100)

    with pytest.warns(UserWarning, match=r"3 passada\(s\) pelas páginas trouxeram 19 distintos\. Os outros 1 podem"):
        ids = _em_memoria(portal)

    assert len(portal.pedidos) == 30  # a primeira passada e duas extras, as duas sem decisão nova
    _sem_repeticao_e_completo(ids, 19)


def test_pasta_completa_com_o_portal_que_conta_a_mais_nao_pede_nada_de_novo(tmp_path):
    with pytest.warns(UserWarning, match="passada"):
        _na_pasta_repassando(_PortalQueContaAMais(_um_por_dia(19), teto=100), tmp_path)
    portal = _PortalQueContaAMais(_um_por_dia(19), teto=100)

    df = _na_pasta_repassando(portal, tmp_path)

    assert portal.pedidos == []
    _sem_repeticao_e_completo(df["id"].tolist(), 19)


def test_retomada_depois_de_passadas_ganhas_continua_as_que_faltam(tmp_path, monkeypatch):
    """A pasta com a primeira passada e duas extras com ganho, sem a terceira, não conta as gravadas como sem ganho."""
    portal = _PortalInstavel(_um_por_dia(60), teto=1000, semente=5)
    original = portal.buscar
    pedidos: list[int] = []

    def buscar(inicio, fim, pagina):
        pedidos.append(pagina)
        if len(pedidos) == 3 * 30 + 1:  # a primeira página da quarta passada: as três anteriores já estão na pasta
            raise ConnectionError("portal caiu")
        return original(inicio, fim, pagina)

    monkeypatch.setattr(portal, "buscar", buscar)
    try:
        _na_pasta_repassando(portal, tmp_path)
    except ColetaParcialError:
        pass
    else:  # o sorteio fechou antes de três passadas: nada a retomar
        return
    monkeypatch.setattr(portal, "buscar", original)

    df = _na_pasta_repassando(portal, tmp_path)

    _sem_repeticao_e_completo(df["id"].tolist(), 60)


def _em_dobro(itens: list[dict]) -> list[dict]:
    """Cada item e a cópia dele, lado a lado: caem na mesma página de 2, como as decisões do SAJ no TJBA."""
    return [copia for item in itens for copia in (item, dict(item))]


def _no_mesmo_dia(n: int) -> list[dict]:
    """``n`` itens de um dia só: a ordem da janela é a da lista."""
    dia = _um_por_dia(1)[0]
    return [{**dia, "id": numero} for numero in range(n)]


@pytest.mark.parametrize("na_pasta", [False, True], ids=["memoria", "pasta"])
def test_copia_na_mesma_pagina_explica_o_total_sem_passada_extra_nem_aviso(tmp_path, recwarn, na_pasta):
    portal = _Portal(_em_dobro(_no_mesmo_dia(10)), teto=100)

    ids = _na_pasta_repassando(portal, tmp_path)["id"].tolist() if na_pasta else _em_memoria(portal)

    assert len(portal.pedidos) == 10
    _sem_repeticao_e_completo(ids, 10)
    assert not [aviso for aviso in recwarn if "distintos" in str(aviso.message)]
    if na_pasta:  # a pasta completa pelas cópias não pede nada de novo
        _na_pasta_repassando(portal, tmp_path)
        assert len(portal.pedidos) == 10


def test_copia_em_outra_pagina_e_dita_como_uma_das_duas_causas():
    itens = _no_mesmo_dia(10)
    # As cópias andam uma casa: nenhuma página traz um par, e nenhuma repete outra página inteira.
    portal = _Portal([*itens, *itens[1:], itens[0]], teto=100)

    with pytest.warns(UserWarning, match=r"10 distintos\. Os outros 10 podem ser cópias.* ou resultados que ficaram"):
        ids = _em_memoria(portal)

    assert len(portal.pedidos) == 30
    _sem_repeticao_e_completo(ids, 10)


def test_copia_na_mesma_pagina_nao_esconde_a_decisao_que_falta():
    """Quatro pares, uma decisão sem cópia e outra que o portal conta e não entrega: o aviso conta só esta."""
    itens = _no_mesmo_dia(5)
    portal = _PortalQueContaAMais([*_em_dobro(itens[:4]), itens[4]], teto=100)

    with pytest.warns(UserWarning, match=r"5 distintos e 4 cópia\(s\) deles na mesma página\. Os outros 1 podem"):
        ids = _em_memoria(portal)

    assert len(portal.pedidos) == 15
    _sem_repeticao_e_completo(ids, 5)
