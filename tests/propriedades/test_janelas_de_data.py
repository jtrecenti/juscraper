"""Propriedades da divisão de uma busca em janelas de data."""
from __future__ import annotations

from datetime import date, timedelta
from itertools import pairwise
from typing import Any

import pandas as pd
import pytest
from hypothesis import assume, example, given
from hypothesis import strategies as st

from juscraper.utils.divisao_por_data import (
    BuscaComTeto,
    _sem_repetidos,
    fechar_janela,
    hoje,
)
from juscraper.utils.janelas_de_data import partir_ao_meio, partir_em
from juscraper.utils.params import iter_date_windows, validate_intervalo_datas

_DATAS = st.dates(min_value=date(1990, 1, 1), max_value=date(2035, 12, 31))
_FORMATOS = st.sampled_from(["%d/%m/%Y", "%Y-%m-%d"])
_UM_DIA = timedelta(days=1)


@given(
    _DATAS,
    st.integers(min_value=0, max_value=3000),
    st.integers(min_value=0, max_value=400),
    st.one_of(st.none(), st.integers(min_value=1, max_value=3)),
    _FORMATOS,
)
@example(date(2024, 2, 29), 800, 366, 1, "%d/%m/%Y")
@example(date(2023, 3, 1), 366, 366, 1, "%d/%m/%Y")
def test_janelas_cobrem_o_intervalo_sem_buraco_e_cabem_no_limite(
    inicio: date, dias: int, max_dias: int, max_anos: int | None, formato: str
) -> None:
    """As janelas cobrem o pedido do início ao fim, sem buraco nem dia repetido, e cada uma cabe no limite.

    Corrigido em 533d52a1: as janelas de 366 dias do auto-chunk do eSAJ
    passavam do ano de calendário, o servidor recusava cada uma e só a última
    chegava ao DataFrame. Toda janela emitida tem de passar pela mesma regra
    que ``validate_intervalo_datas`` aplica antes da requisição (b027dbe1).
    """
    fim = inicio + timedelta(days=dias)
    janelas = list(
        iter_date_windows(
            inicio.strftime(formato), fim.strftime(formato), max_dias=max_dias, max_anos=max_anos, formato=formato
        )
    )
    lidas = [(_ler(a, formato), _ler(b, formato)) for a, b in janelas]
    assert lidas[0][0] == inicio
    assert lidas[-1][1] == fim
    for (_, fim_anterior), (comeco, _) in pairwise(lidas):
        assert comeco == fim_anterior + _UM_DIA
    for a, b in janelas:
        validate_intervalo_datas(a, b, max_dias=max_dias, max_anos=max_anos, formato=formato)


def _ler(texto: str | None, formato: str) -> date:
    assert texto is not None
    return pd.to_datetime(texto, format=formato).date()


@given(st.one_of(st.none(), _DATAS), st.one_of(st.none(), _DATAS))
def test_limite_aberto_volta_numa_janela_so(inicio: date | None, fim: date | None) -> None:
    """Com um limite aberto, a busca vai inteira, como pedida: quem decide o alcance é o servidor."""
    assume(inicio is None or fim is None)
    texto = (inicio.isoformat() if inicio else None, fim.isoformat() if fim else None)
    assert list(iter_date_windows(*texto, formato="%Y-%m-%d")) == [texto]


@given(_DATAS, st.integers(min_value=1, max_value=20000))
def test_partir_ao_meio_cobre_a_janela_com_duas_metades_menores(inicio: date, dias: int) -> None:
    """As duas metades são contíguas, sem dia em comum, a mais antiga primeiro, e cada uma menor que a janela.

    É a regra da divisão por data com a contagem parada (TJPA, TJPE,
    ComunicaCNJ e o Falcão em 10000), da pasta de retomada dividida antes do
    corte proporcional e da coleta integral do STF; metades menores garantem
    que a divisão chega ao dia único e termina.
    """
    fim = inicio + timedelta(days=dias)
    (a, b), (c, d) = partir_ao_meio(inicio, fim)
    assert (a, d) == (inicio, fim)
    assert a <= b < c <= d
    assert c == b + _UM_DIA
    assert b - a < fim - inicio
    assert d - c < fim - inicio


@given(_DATAS, st.integers(min_value=1, max_value=20000), st.integers(min_value=2, max_value=500))
def test_partir_em_cobre_a_janela_com_partes_de_mesmo_tamanho(inicio: date, dias: int, partes: int) -> None:
    """As partes do corte proporcional são contíguas, sem dia em comum, a mais antiga primeiro, nenhuma vazia.

    Os tamanhos diferem em um dia, no máximo, e com menos dias que partes sai
    uma por dia: cada parte é menor que a janela, e a divisão termina.
    """
    fim = inicio + timedelta(days=dias)
    janelas = partir_em(inicio, fim, partes)
    assert len(janelas) == min(partes, dias + 1)
    assert (janelas[0][0], janelas[-1][1]) == (inicio, fim)
    assert all(comeco <= final for comeco, final in janelas)
    for (_, fim_anterior), (comeco, _) in pairwise(janelas):
        assert comeco == fim_anterior + _UM_DIA
    tamanhos = {(final - comeco).days for comeco, final in janelas}
    assert max(tamanhos) - min(tamanhos) <= 1


@given(_DATAS, st.integers(min_value=0, max_value=400))
def test_partir_ao_meio_recusa_o_dia_unico_e_a_janela_invertida(fim: date, dias: int) -> None:
    """O dia único não se parte, e a janela invertida também não: quem chama decide o que fazer com ela."""
    with pytest.raises(ValueError, match="não pode ser partida"):
        partir_ao_meio(fim + timedelta(days=dias), fim)


@given(st.one_of(st.none(), _DATAS), st.one_of(st.none(), _DATAS), _DATAS)
def test_fechar_janela_nunca_inverte(inicio: date | None, fim: date | None, piso: date) -> None:
    """A janela fechada começa no início pedido (ou no piso), termina no fim pedido (ou hoje) e nunca inverte.

    Corrigido em 2ed3ae2f (#836): no ComunicaCNJ, só o fim pedido, antes do
    piso, gerava uma janela que começava no piso e terminava antes dele.
    """
    # Início pedido no futuro sem fim inverteria com hoje, mas essa busca tem total 0 e nunca é dividida.
    assume(inicio is None or inicio <= (fim or hoje()))
    comeco, final = fechar_janela((inicio, fim), piso)
    assert comeco <= final
    assert final == (fim or hoje())
    if inicio is not None:
        assert comeco == inicio


_CHAVES = st.one_of(st.none(), st.just(""), st.integers(min_value=0, max_value=6))
_JANELAS = st.lists(st.lists(st.lists(_CHAVES, max_size=4), max_size=3), max_size=4)


def _busca() -> BuscaComTeto[list[dict[str, Any]]]:
    def _nao_chamar(*_: object) -> Any:
        raise AssertionError("_sem_repetidos não faz requisição")

    return BuscaComTeto(
        tribunal="TESTE",
        rotulo="data_julgamento",
        teto=100,
        por_pagina=10,
        piso=date(1990, 1, 1),
        buscar=_nao_chamar,
        contar_resultados=_nao_chamar,
        itens=lambda pagina: pagina,
        chave=lambda item: item["chave"],
        parse=_nao_chamar,
        sleep_time=0,
    )


@given(_JANELAS)
def test_sem_repetidos_so_tira_o_que_ja_veio_em_janela_anterior(chaves_por_janela: list[list[list[Any]]]) -> None:
    """Sai só o item cuja chave já veio em outra janela; item sem chave e repetição na mesma janela ficam.

    Corrigido em f82c8a39 e 2ed3ae2f: a chave do TJBA se repetia entre decisões
    diferentes e apagava decisões, e no ComunicaCNJ o item sem chave contava
    como repetido entre janelas.
    """
    janelas = [
        [[{"chave": chave, "id": (j, p, i)} for i, chave in enumerate(pagina)] for p, pagina in enumerate(janela)]
        for j, janela in enumerate(chaves_por_janela)
    ]
    esperado: list[tuple[int, int, int]] = []
    vistas: set[Any] = set()
    for janela in janelas:
        itens = [item for pagina in janela for item in pagina]
        esperado += [item["id"] for item in itens if item["chave"] not in vistas]
        vistas |= {item["chave"] for item in itens} - {None, ""}
    paginas = _sem_repetidos(_busca(), janelas)
    assert [item["id"] for pagina in paginas for item in pagina] == esperado
