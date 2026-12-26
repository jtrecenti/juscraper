"""O repasse das páginas (``BuscaComTeto.repassadas``): o portal sem ordem estável não perde nem repete decisões."""
from __future__ import annotations

import random
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta

import pandas as pd
import pytest
from tqdm import tqdm

from juscraper.core.exceptions import ColetaParcialError
from juscraper.utils.divisao import OpcoesDaColeta, baixar_com_teto
from juscraper.utils.pagination import selecao_de_paginas
from tests.utils._divisao_por_data import (  # noqa: F401 - a fixture autouse do relógio da divisão
    HOJE,
    PISO,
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


class _PortalQueErraUmaVez(_Portal):
    """A página 2 traz, só no primeiro pedido, um item da 1 no lugar de um dela."""

    def buscar(self, inicio, fim, pagina):
        resposta = super().buscar(inicio, fim, pagina)
        if pagina == 2 and len(self.pedidos) == 2:
            resposta["itens"][0] = self._na_janela((inicio, fim))[0]
        return {**resposta, "itens": [dict(item) for item in resposta["itens"]]}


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


def test_a_passada_extra_para_quando_o_total_se_completa():
    """A falta está na página 2 de 10: a passada extra a pede e não segue até a última."""
    portal = _PortalQueErraUmaVez(_um_por_dia(20), teto=100)

    ids = _em_memoria(portal)

    _sem_repeticao_e_completo(ids, 20)
    assert [pagina for _, _, pagina in portal.pedidos] == [*range(1, 11), 1, 2]


def test_pasta_com_a_passada_extra_interrompida_pelo_total_esta_completa(tmp_path):
    _na_pasta_repassando(_PortalQueErraUmaVez(_um_por_dia(20), teto=100), tmp_path)
    portal = _Portal(_um_por_dia(20), teto=100)

    df = _na_pasta_repassando(portal, tmp_path)

    assert portal.pedidos == []
    _sem_repeticao_e_completo(df["id"].tolist(), 20)


class _PortalQueNaoCorta(_Portal):
    """Lista a busca inteira, do mais recente ao mais antigo, com os sem data no fim, como o TJSC."""

    def __init__(self, itens: list[dict]):
        super().__init__(itens, teto=10_000)
        self.erra_em: list[tuple[date, int]] = []  # o início da janela e a página que repete a anterior, uma vez cada

    def buscar(self, inicio, fim, pagina):
        resposta = super().buscar(inicio, fim, pagina)
        chave = (date.fromisoformat(inicio) if inicio else date.min, pagina)
        if chave in self.erra_em:
            self.erra_em.remove(chave)
            anterior = self._na_janela((inicio, fim))[(pagina - 1) * 2 - 1]
            resposta["itens"][0] = anterior
        return {**resposta, "itens": [dict(item) for item in resposta["itens"]]}


def _busca_que_nao_corta(portal: _PortalQueNaoCorta):
    return replace(_busca_repassando(portal), teto=8, acima_do_teto="tudo")


def _dividida(portal: _PortalQueNaoCorta, *, pasta=None, paginas=None) -> list[int]:
    busca = _busca_que_nao_corta(portal)

    def baixar(retomada=None):
        return baixar_com_teto(busca, paginas, None, None, OpcoesDaColeta(auto_chunk=True, retomada=retomada))

    if pasta is not None:
        return _na_pasta(pasta, busca, baixar)["id"].tolist()
    return [item["id"] for pagina in baixar() for item in pagina["itens"]]


def _sem_data(n: int, a_partir: int) -> list[dict]:
    return [{"id": a_partir + i, "data": None} for i in range(n)]


@pytest.mark.parametrize("na_pasta", [False, True], ids=["memoria", "pasta"])
def test_a_falta_numa_janela_nao_repete_as_outras(tmp_path, na_pasta):
    itens = _um_por_dia(20)
    sem_falta = _PortalQueNaoCorta(itens)
    _dividida(sem_falta)
    inicio = min(inicio for inicio, _, pagina in sem_falta.pedidos if inicio and pagina == 2)
    portal = _PortalQueNaoCorta(itens)
    portal.erra_em = [(inicio, 2)]

    ids = _dividida(portal, pasta=tmp_path if na_pasta else None)

    _sem_repeticao_e_completo(ids, 20)
    a_mais = Counter(portal.pedidos) - Counter(sem_falta.pedidos)
    assert [(janela, pagina) for janela, _, pagina in a_mais] == [(inicio, 1), (inicio, 2)]


@pytest.mark.parametrize("na_pasta", [False, True], ids=["memoria", "pasta"])
def test_os_sem_data_e_os_de_antes_do_piso_saem_das_ultimas_paginas(tmp_path, na_pasta, recwarn):
    antigo = {"id": 20, "data": PISO - timedelta(days=5000)}
    itens = [*_um_por_dia(20), antigo, *_sem_data(4, 21)]
    portal = _PortalQueNaoCorta(itens)
    pasta = tmp_path if na_pasta else None

    ids = _dividida(portal, pasta=pasta)

    _sem_repeticao_e_completo(ids, 25)
    # Além da página 1, que abre a busca, só as três últimas, com os cinco que faltavam.
    assert [pagina for inicio, _, pagina in portal.pedidos if inicio is None] == [1, 11, 12, 13]
    assert not [aviso for aviso in recwarn if "TJXX" in str(aviso.message)]
    if na_pasta:
        pedidos = len(portal.pedidos)
        _sem_repeticao_e_completo(_dividida(portal, pasta=pasta), 25)
        assert len(portal.pedidos) == pedidos


def test_os_sem_data_nao_se_perdem_quando_o_portal_indexa_durante_a_coleta():
    """Os três novos fazem a soma das janelas chegar ao total do começo, que contava os três sem data."""
    portal = _PortalQueNaoCorta([*_um_por_dia(20), *_sem_data(3, 20)])
    original = portal.buscar

    def buscar(inicio, fim, pagina):
        resposta = original(inicio, fim, pagina)
        if len(portal.pedidos) == 1:
            portal.itens = [*({"id": 100 + i, "data": HOJE} for i in range(3)), *portal.itens]
        return resposta

    busca = replace(_busca_que_nao_corta(portal), buscar=buscar)
    paginas = baixar_com_teto(busca, None, None, None, OpcoesDaColeta(auto_chunk=True))

    ids = [item["id"] for pagina in paginas for item in pagina["itens"]]
    assert sorted(ids) == [*range(23), 100, 101, 102]


def test_com_data_inicial_o_fim_da_busca_nao_e_pedido():
    portal = _PortalQueNaoCorta(_um_por_dia(20))
    busca = _busca_que_nao_corta(portal)

    baixar_com_teto(busca, None, PISO.isoformat(), HOJE.isoformat(), OpcoesDaColeta(auto_chunk=True))

    assert [pedido for pedido in portal.pedidos if pedido[:2] == (PISO, HOJE)] == [(PISO, HOJE, 1)]


def test_o_fim_da_busca_tambem_e_repassado():
    portal = _PortalQueNaoCorta([*_um_por_dia(20), *_sem_data(6, 20)])
    portal.erra_em = [(date.min, 12)]

    ids = _dividida(portal)

    _sem_repeticao_e_completo(ids, 26)
    assert [pagina for inicio, _, pagina in portal.pedidos if inicio is None] == [1, 11, 12, 13, 11, 12]


def test_o_que_nem_o_fim_da_busca_traz_sai_no_aviso():
    """O registro com data futura vem no começo da busca, e não no fim: nenhuma janela o alcança."""
    futuro = {"id": 99, "data": HOJE + timedelta(days=30)}
    portal = _PortalQueNaoCorta([futuro, *_um_por_dia(20), *_sem_data(3, 20)])

    with pytest.warns(UserWarning, match=r"informou 24 resultados.* somaram 20, e as últimas páginas dela, mais 3\. A"):
        ids = _dividida(portal)

    _sem_repeticao_e_completo(ids, 23)


@pytest.mark.parametrize("na_pasta", [False, True], ids=["memoria", "pasta"])
def test_falha_no_fim_da_busca_guarda_as_janelas_e_diz_as_paginas(tmp_path, na_pasta):
    itens = [*_um_por_dia(20), *_sem_data(6, 20)]
    portal = _PortalQueNaoCorta(itens)
    portal.falhar_em = (None, None, 12)
    texto = "da página 11 à 13" if na_pasta else r"paginas=range\(11, 14\)"

    with pytest.raises(ColetaParcialError, match=texto) as erro:
        _dividida(portal, pasta=tmp_path if na_pasta else None)

    assert len(erro.value.resultado) == 22
    if na_pasta:
        portal.falhar_em, portal.pedidos = None, []
        _sem_repeticao_e_completo(_dividida(portal, pasta=tmp_path), 26)
        # A página 11, que dá o total do pedaço, e as que faltavam dele.
        assert portal.pedidos == [(None, None, 11), (None, None, 12), (None, None, 13)]


def test_falha_na_janela_com_data_inicial_nao_fala_dos_sem_data():
    portal = _PortalQueNaoCorta(_um_por_dia(20))
    busca = _busca_que_nao_corta(portal)
    periodo = (PISO.isoformat(), HOJE.isoformat())
    opcoes: OpcoesDaColeta[dict] = OpcoesDaColeta(auto_chunk=True)
    baixar_com_teto(busca, None, *periodo, opcoes)
    portal.falhar_em = next(pedido for pedido in portal.pedidos if pedido[2] == 2)

    with pytest.raises(ColetaParcialError) as erro:
        baixar_com_teto(busca, None, *periodo, opcoes)

    assert "sem essa data" not in str(erro.value)


def test_falha_na_janela_diz_que_o_intervalo_nao_traz_os_sem_data():
    portal = _PortalQueNaoCorta([*_um_por_dia(20), *_sem_data(2, 20)])
    primeira, fim, _ = next(pedido for pedido in _pedidos_da_divisao(portal) if pedido[0] and pedido[2] == 2)
    portal.falhar_em = (primeira, fim, 2)

    with pytest.raises(ColetaParcialError, match="Os resultados sem essa data ou anteriores a 2024-01-01 não estão"):
        _dividida(portal)


def _pedidos_da_divisao(portal: _PortalQueNaoCorta) -> list[tuple]:
    """Os pedidos da coleta sem falha; o ``portal`` volta sem nenhum."""
    _dividida(portal)
    pedidos, portal.pedidos = portal.pedidos, []
    return pedidos


def test_o_dia_acima_do_limite_sai_inteiro_e_sem_aviso(recwarn):
    portal = _PortalQueNaoCorta(_no_mesmo_dia(15))

    ids = _dividida(portal)

    _sem_repeticao_e_completo(ids, 15)
    assert not [aviso for aviso in recwarn if "TJXX" in str(aviso.message)]


def test_a_busca_ate_o_limite_segue_no_laco_comum():
    portal = _PortalQueNaoCorta(_um_por_dia(8))

    _sem_repeticao_e_completo(_dividida(portal), 8)

    assert portal.pedidos == [(None, None, pagina) for pagina in range(1, 5)]


def test_a_pasta_comecada_sem_divisao_segue_sem_ela(tmp_path):
    """A pasta da versão que não dividia guarda páginas da busca inteira, que a divisão jogaria fora."""
    portal = _PortalQueNaoCorta(_um_por_dia(20))
    portal.falhar_em = (None, None, 4)
    sem_divisao = replace(_busca_que_nao_corta(portal), teto=1000)
    with pytest.raises(ColetaParcialError):
        _na_pasta(tmp_path, sem_divisao, lambda retomada: baixar_com_teto(
            sem_divisao, None, None, None, OpcoesDaColeta(auto_chunk=True, retomada=retomada)
        ))
    portal.falhar_em, portal.pedidos = None, []

    ids = _dividida(portal, pasta=tmp_path)

    _sem_repeticao_e_completo(ids, 20)
    assert portal.pedidos == [(None, None, pagina) for pagina in (1, *range(4, 11))]


def test_a_pasta_sem_divisao_com_outro_total_recomeca_dividida(tmp_path):
    """As páginas de outro total sairiam do resultado também no laço comum."""
    portal = _PortalQueNaoCorta(_um_por_dia(7))
    portal.falhar_em = (None, None, 3)
    with pytest.raises(ColetaParcialError):
        _dividida(portal, pasta=tmp_path)
    portal = _PortalQueNaoCorta(_um_por_dia(20))

    with pytest.warns(UserWarning, match=r"a busca mudou de total desde a sessão .* As 2 página\(s\) gravadas saem"):
        ids = _dividida(portal, pasta=tmp_path)

    _sem_repeticao_e_completo(ids, 20)
    assert any(inicio for inicio, _, _ in portal.pedidos)


def test_paginas_explicitas_passam_do_limite_sem_erro():
    portal = _PortalQueNaoCorta(_um_por_dia(20))
    busca = _busca_que_nao_corta(portal)

    baixar_com_teto(busca, selecao_de_paginas([9, 10]), None, None, OpcoesDaColeta(auto_chunk=True))

    assert portal.pedidos == [(None, None, 9), (None, None, 10)]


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
