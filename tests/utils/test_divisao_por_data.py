"""Testes de ``baixar_dividindo_por_data``: divisão por data da busca que passa do teto do portal."""
from __future__ import annotations

import functools
import json
import re
import warnings
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError, PastaRecusadaError
from juscraper.utils.busca_com_teto import descrever_contagem
from juscraper.utils.divisao_por_data import (
    BuscaComTeto,
    ListaDoIndice,
    RespostaInesperadaDaDivisaoError,
    baixar_com_teto,
    baixar_dividindo_por_data,
    leitores_json,
)
from juscraper.utils.janelas_de_data import partir_ao_meio, partir_em
from juscraper.utils.pagination import RespostaJson, Retomada, selecao_de_paginas, tabela_da_retomada
from tests._helpers import com_nota

HOJE = date(2024, 12, 31)
PISO = date(2024, 1, 1)
POR_PAGINA = 2

# O aviso da primeira divisão tem teste próprio; nos demais é esperado.
pytestmark = pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning")


def _data(valor: str | None) -> date | None:
    return date.fromisoformat(valor) if valor else None


class _Portal:
    """Portal de mentira: filtra por data com limites inclusivos, pagina e informa o total inteiro.

    Como o TJBA e o TJRO, recusa a página além do ``teto``. Cada item é
    ``{"id", "data"}``; ``data=None`` é o registro sem a data do filtro, que
    só aparece na busca sem limite nenhum.
    """

    def __init__(self, itens: list[dict], teto: int):
        self.itens = itens
        self.teto = teto
        self.pedidos: list[tuple[date | None, date | None, int]] = []
        self.falhar_em: tuple[date | None, date | None, int] | None = None
        self.nota: str | None = None
        self.ignora_datas = False
        # Onde a contagem para (``BuscaComTeto.teto_da_contagem``): no teto, como no ComunicaCNJ, ou acima
        # dele, como no Falcão. ``None`` traz o total inteiro.
        self.teto_da_contagem: int | None = None

    def buscar(self, inicio: str | None, fim: str | None, pagina: int) -> dict:
        janela = (_data(inicio), _data(fim))
        self.pedidos.append((*janela, pagina))
        if (*janela, pagina) == self.falhar_em:
            raise com_nota(ConnectionError("portal caiu"), self.nota)
        assert pagina * POR_PAGINA <= self.teto or pagina == 1, "pedido além do teto do portal"
        if self.ignora_datas:
            janela = (None, None)
        na_janela = [
            item for item in self.itens
            if janela == (None, None)
            or (item["data"] is not None and (janela[0] or date.min) <= item["data"] <= (janela[1] or date.max))
        ]
        corte = (pagina - 1) * POR_PAGINA
        total = len(na_janela) if self.teto_da_contagem is None else min(len(na_janela), self.teto_da_contagem)
        return {"total": total, "itens": na_janela[corte:corte + POR_PAGINA]}


def _baixar(
    portal: _Portal, inicio: date | None = None, fim: date | None = None, sleep_time: float = 0.0
) -> list[dict]:
    return baixar_dividindo_por_data(
        _busca(portal, sleep_time), inicio.isoformat() if inicio else None, fim.isoformat() if fim else None
    )


def _busca(portal: _Portal, sleep_time: float = 0.0, nota_da_divisao: str = "") -> BuscaComTeto[dict]:
    return BuscaComTeto(
        tribunal="TJXX",
        rotulo="data_julgamento",
        teto=portal.teto,
        por_pagina=POR_PAGINA,
        piso=PISO,
        buscar=portal.buscar,
        contar_resultados=lambda pagina: pagina.get("total"),
        itens=lambda pagina: pagina.get("itens"),
        chave=lambda item: item["id"],
        parse=lambda paginas: pd.DataFrame([item for pagina in paginas for item in pagina["itens"]]),
        sleep_time=sleep_time,
        teto_da_contagem=portal.teto_da_contagem,
        data_do_item=None if portal.teto_da_contagem is None else (lambda item: item["data"]),
        nota_da_divisao=nota_da_divisao,
    )


def _ids(paginas: list[dict]) -> list[int]:
    return [item["id"] for pagina in paginas for item in pagina["itens"]]


def _um_por_dia(n: int) -> list[dict]:
    """``n`` itens, um por dia a partir de ``PISO``, na ordem do mais recente para o mais antigo."""
    return [{"id": i, "data": PISO + timedelta(days=i)} for i in reversed(range(n))]


@pytest.fixture(autouse=True)
def _hoje(mocker):
    mocker.patch("juscraper.utils.divisao_por_data.hoje", return_value=HOJE)


def test_busca_que_cabe_no_teto_sai_numa_janela_so_com_os_limites_de_quem_chamou(recwarn):
    portal = _Portal(_um_por_dia(5), teto=6)

    paginas = _baixar(portal)

    assert _ids(paginas) == [4, 3, 2, 1, 0]
    assert portal.pedidos == [(None, None, 1), (None, None, 2), (None, None, 3)]
    assert not recwarn.list


def test_busca_vazia_devolve_a_pagina_vazia():
    portal = _Portal([], teto=6)

    assert _baixar(portal) == [{"total": 0, "itens": []}]


def test_busca_acima_do_teto_e_dividida_ate_caber_e_devolve_tudo():
    portal = _Portal(_um_por_dia(25), teto=6)

    with pytest.warns(UserWarning, match="a busca tem 25 resultados") as avisos:
        paginas = _baixar(portal)

    # Um aviso só, na primeira divisão, com o tamanho da coleta e a dica de retomada, sem nota do portal.
    assert [str(aviso.message) for aviso in avisos] == [
        "TJXX: a busca tem 25 resultados, e o portal só entrega os 6 primeiros. Ela será dividida por "
        "data_julgamento e baixada inteira, em cerca de 13 requisições. Para baixar só até o teto, passe "
        "auto_chunk=False. Com retomada=<pasta>, a coleta interrompida continua na chamada repetida com a mesma "
        "pasta, sem pedir de novo as páginas recebidas."
    ]

    # Da janela mais recente para a mais antiga, e dentro de cada uma na ordem do portal.
    assert _ids(paginas) == list(reversed(range(25)))
    # Os limites abertos viram o piso e hoje, já cortados de uma vez em ceil(25 / (0,8 * 6)) = 6 partes de
    # mesmo tamanho em dias (366 / 6 = 61), sem dia em comum entre elas: a mais recente começa em 01/11.
    assert portal.pedidos[:2] == [(None, None, 1), (date(2024, 11, 1), HOJE, 1)]
    assert min(pedido[0] for pedido in portal.pedidos[1:]) == PISO  # type: ignore[type-var]


def test_contagem_que_para_no_teto_divide_a_janela_no_teto_e_devolve_tudo():
    """ComunicaCNJ: a contagem 6 com teto 6 pode ser 6 ou mais, e as janelas somam além do dobro dela."""
    portal = _Portal(_um_por_dia(25), teto=6)
    portal.teto_da_contagem = portal.teto

    with pytest.warns(UserWarning, match="a busca tem pelo menos 6 resultados") as avisos:
        paginas = _baixar(portal)

    assert "em pelo menos 3 requisições" in str(avisos[0].message)
    assert _ids(paginas) == list(reversed(range(25)))


def test_contagem_no_teto_num_dia_so_avisa_pelo_menos():
    cheio = PISO + timedelta(days=40)
    portal = _Portal([{"id": i, "data": cheio} for i in range(100, 109)], teto=6)
    portal.teto_da_contagem = portal.teto

    with pytest.warns(UserWarning, match=rf"em 1 dia, .*: {cheio} \(pelo menos 6\)\. .*se houver") as avisos:
        paginas = _baixar(portal)

    assert str(avisos[-1].message) == (
        f"TJXX: em 1 dia, a contagem chega aos 6 resultados que o portal entrega de uma busca: {cheio} (pelo "
        "menos 6). Os demais desse dia, se houver, não foram baixados: a contagem parou no teto e não diz quantos "
        "são. Restrinja a busca por outro filtro para alcançá-los."
    )

    assert _ids(paginas) == [100, 101, 102, 103, 104, 105]


def test_contagem_que_para_acima_do_teto_divide_e_diz_pelo_menos_so_quando_parou():
    """Falcão: entrega 6 e conta até 20. A contagem parada diz "pelo menos"; abaixo dela, é o total real."""
    portal = _Portal(_um_por_dia(25), teto=6)
    portal.teto_da_contagem = 20
    nota = " O portal bloqueia o IP."

    with pytest.warns(UserWarning, match="a busca tem pelo menos 20 resultados") as avisos:
        paginas = baixar_dividindo_por_data(_busca(portal, nota_da_divisao=nota), None, None)

    assert [str(aviso.message) for aviso in avisos] == [
        "TJXX: a busca tem pelo menos 20 resultados, e o portal só entrega os 6 primeiros. Ela será dividida por "
        "data_julgamento e baixada inteira, em pelo menos 10 requisições. A contagem parou e não diz o total: um "
        "termo amplo pode render o teto em cada dia do intervalo, numa coleta muito longa. Para baixar só até o "
        "teto, passe auto_chunk=False. O portal bloqueia o IP. Com retomada=<pasta>, a coleta interrompida continua "
        "na chamada repetida com a mesma pasta, sem pedir de novo as páginas recebidas."
    ]
    assert _ids(paginas) == list(reversed(range(25)))

    portal = _Portal(_um_por_dia(10), teto=6)
    portal.teto_da_contagem = 20
    with pytest.warns(UserWarning, match="a busca tem 10 resultados") as avisos:
        paginas = _baixar(portal)
    assert "em cerca de 5 requisições. Para baixar" in str(avisos[0].message)
    assert _ids(paginas) == list(reversed(range(10)))


def test_limites_de_quem_chamou_sao_o_ponto_de_partida_da_divisao():
    portal = _Portal(_um_por_dia(25), teto=6)
    inicio, fim = PISO + timedelta(days=3), PISO + timedelta(days=20)

    paginas = _baixar(portal, inicio, fim)

    assert _ids(paginas) == list(reversed(range(3, 21)))
    assert portal.pedidos[0] == (inicio, fim, 1)
    assert all(inicio <= pedido[0] <= pedido[1] <= fim for pedido in portal.pedidos)  # type: ignore[operator]


def test_limite_aberto_de_um_lado_so_e_fechado_no_piso_ou_em_hoje():
    portal = _Portal(_um_por_dia(25), teto=6)

    paginas = _baixar(portal, PISO + timedelta(days=10), None)

    assert _ids(paginas) == list(reversed(range(10, 25)))
    assert portal.pedidos[1][1] == HOJE
    assert min(pedido[0] for pedido in portal.pedidos) == PISO + timedelta(days=10)  # type: ignore[type-var]


def test_registro_sem_a_data_do_filtro_fica_de_fora_com_aviso():
    itens = [*_um_por_dia(10), {"id": 100, "data": None}, {"id": 101, "data": PISO - timedelta(days=1)}]
    portal = _Portal(itens, teto=6)

    with pytest.warns(UserWarning, match=r"informou 12 resultados, e as janelas de data_julgamento somaram 10"):
        paginas = _baixar(portal)

    assert sorted(_ids(paginas)) == list(range(10))


def test_dia_que_sozinho_passa_do_teto_vem_ate_o_teto_com_aviso():
    cheio = PISO + timedelta(days=40)
    itens = [{"id": i, "data": cheio} for i in range(100, 109)] + _um_por_dia(4)
    portal = _Portal(itens, teto=6)

    with pytest.warns(UserWarning, match=rf"passam dos 6 primeiros .*: {cheio} \(9\)\. .*de fora 3 ") as avisos:
        paginas = _baixar(portal)

    assert len(avisos) == 2  # o da primeira divisão e o do dia
    assert _ids(paginas) == [100, 101, 102, 103, 104, 105, 3, 2, 1, 0]
    assert (cheio, cheio, 4) not in portal.pedidos


def _dias_cheios(n_dias: int) -> list[dict]:
    """9 itens em cada um de ``n_dias`` dias seguidos, a partir de ``PISO``."""
    return [{"id": 100 * d + i, "data": PISO + timedelta(days=d)} for d in range(n_dias) for i in range(9)]


def test_varios_dias_acima_do_teto_dao_um_aviso_so_ao_fim():
    """Um aviso por dia soltaria centenas num termo amplo: sai um, com 10 dias, "e mais N" e o que faltou."""
    dias = [PISO + timedelta(days=d) for d in range(12)]
    portal = _Portal(_dias_cheios(12), teto=6)

    with pytest.warns(UserWarning, match="^TJXX: ") as avisos:
        paginas = _baixar(portal)

    assert len(avisos) == 2  # o da primeira divisão e o dos dias
    listados = ", ".join(f"{dia} (9)" for dia in dias[:10])
    assert str(avisos[1].message) == (
        f"TJXX: em 12 dias, os resultados passam dos 6 primeiros que o portal entrega de uma busca: {listados} e "
        "mais 2 dias. Os demais desses dias não foram baixados: ficaram de fora 36 resultados. Restrinja a busca "
        "por outro filtro para alcançá-los."
    )
    assert len(_ids(paginas)) == 12 * 6


def test_dias_acima_do_teto_com_a_contagem_parada_dizem_pelo_menos():
    """Como o Falcão: o dia contado em 20 tem pelo menos 14 fora do alcance; o contado em 9, exatamente 3."""
    contado_em_20 = [{"id": i, "data": PISO} for i in range(25)]
    contado_em_9 = [{"id": 100 + i, "data": PISO + timedelta(days=1)} for i in range(9)]
    portal = _Portal(contado_em_20 + contado_em_9, teto=6)
    portal.teto_da_contagem = 20

    with pytest.warns(UserWarning, match="^TJXX: ") as avisos:
        _baixar(portal)

    assert str(avisos[-1].message) == (
        f"TJXX: em 2 dias, os resultados passam dos 6 primeiros que o portal entrega de uma busca: {PISO} (pelo "
        f"menos 20), {PISO + timedelta(days=1)} (9). Os demais desses dias não foram baixados: ficaram de fora pelo "
        "menos 17 resultados. Restrinja a busca por outro filtro para alcançá-los."
    )


_CHEIO = PISO + timedelta(days=40)


def _portal_que_cai_depois_do_dia_cheio() -> _Portal:
    """O dia ``_CHEIO`` passa do teto de 6 e é baixado; a primeira janela mais antiga que ele cai."""
    portal = _Portal([{"id": i, "data": _CHEIO} for i in range(100, 109)] + _um_por_dia(4), teto=6)
    buscar = portal.buscar

    def cai_antes_do_dia_cheio(inicio: str | None, fim: str | None, pagina: int) -> dict:
        if fim is not None and date.fromisoformat(fim) < _CHEIO:
            raise ConnectionError("portal caiu")
        return buscar(inicio, fim, pagina)

    portal.buscar = cai_antes_do_dia_cheio  # type: ignore[method-assign]
    return portal


def test_coleta_parcial_avisa_os_dias_acima_do_teto_antes_do_erro():
    portal = _portal_que_cai_depois_do_dia_cheio()
    with pytest.warns(UserWarning, match="^TJXX: ") as avisos, pytest.raises(ColetaParcialError) as erro:
        _baixar(portal)

    assert f"em 1 dia, os resultados passam dos 6 primeiros que o portal entrega de uma busca: {_CHEIO} (9)" in str(
        avisos[-1].message
    )
    assert _ids([{"itens": erro.value.resultado.to_dict("records")}]) == list(range(100, 106))


@pytest.mark.filterwarnings("ignore:.*Ela será dividida:UserWarning")
def test_com_avisos_como_erro_a_coleta_parcial_levanta_o_erro_e_nao_o_aviso_dos_dias():
    """Com ``-W error`` (como nesta suíte), o aviso dos dias não toma o lugar do erro, que traz o parcial."""
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(_portal_que_cai_depois_do_dia_cheio())

    assert len(erro.value.resultado) == 6


class _PortalSemListaAcimaDoTeto(_Portal):
    """Como o TJMG: acima do teto, o portal só dá a contagem, sem lista nenhuma."""

    def buscar(self, inicio: str | None, fim: str | None, pagina: int) -> dict:
        resposta = super().buscar(inicio, fim, pagina)
        if resposta["total"] > self.teto:
            del resposta["itens"]
        return resposta


def test_sem_lista_acima_do_teto_o_dia_cheio_fica_de_fora_com_avisos():
    cheio = PISO + timedelta(days=40)
    portal = _PortalSemListaAcimaDoTeto([{"id": i, "data": cheio} for i in range(100, 109)] + _um_por_dia(4), teto=6)

    with pytest.warns(UserWarning, match="^TJXX: ") as avisos:
        paginas = baixar_dividindo_por_data(replace(_busca(portal), lista_acima_do_teto=False), None, None)

    assert [str(aviso.message) for aviso in avisos] == [
        "TJXX: a busca tem 13 resultados, e o portal não lista a busca com mais de 6. Ela será dividida por "
        "data_julgamento e baixada inteira, em cerca de 7 requisições. Para não dividir, restrinja a busca; com "
        "auto_chunk=False, a busca acima do teto levanta. Com retomada=<pasta>, a coleta interrompida continua na "
        "chamada repetida com a mesma pasta, sem pedir de novo as páginas recebidas.",
        f"TJXX: em 1 dia, os resultados passam de 6, o máximo com que o portal lista uma busca: {cheio} (9). "
        "Nenhum resultado desse dia foi baixado: ficaram de fora 9 resultados. Restrinja a busca por outro filtro "
        "para alcançá-los.",
        "TJXX: a busca informou 13 resultados, e as janelas de data_julgamento somaram 4. A diferença não foi "
        "baixada: é registro sem essa data, com data fora do intervalo dividido, ou que saiu do índice do portal "
        "durante a coleta.",
    ]
    assert _ids(paginas) == [3, 2, 1, 0]
    assert [pedido for pedido in portal.pedidos if pedido[:2] == (cheio, cheio)] == [(cheio, cheio, 1)]


def test_sem_lista_acima_do_teto_a_busca_de_um_dia_cheio_volta_vazia():
    cheio = PISO + timedelta(days=40)
    portal = _PortalSemListaAcimaDoTeto([{"id": i, "data": cheio} for i in range(9)], teto=6)
    busca = replace(_busca(portal), lista_acima_do_teto=False)

    with pytest.warns(UserWarning, match=rf"em 1 dia, .*: {cheio} \(9\)") as avisos:
        assert baixar_dividindo_por_data(busca, cheio.isoformat(), cheio.isoformat()) == []

    assert len(avisos) == 1
    assert portal.pedidos == [(cheio, cheio, 1)]


def test_janela_com_indice_de_listas_baixa_cada_lista_sem_a_pagina_do_indice():
    """Como a busca categorizada do TJMG: a janela com item da lista "b" vem só com a contagem de cada lista."""
    itens: list[dict[str, Any]] = [
        {"id": i, "data": PISO + timedelta(days=i), "lista": "b" if i == 2 else "a"} for i in reversed(range(10))
    ]
    portal = _Portal(itens, teto=6)
    pedidos_de_lista: list[tuple[str, int]] = []

    def na_janela(inicio: str | None, fim: str | None) -> list[dict]:
        return [item for item in itens if (_data(inicio) or date.min) <= item["data"] <= (_data(fim) or date.max)]

    def buscar(inicio: str | None, fim: str | None, pagina: int) -> dict:
        janela = na_janela(inicio, fim)
        if len(janela) <= portal.teto and any(item["lista"] == "b" for item in janela):
            return {"total": len(janela), "janela": (inicio, fim)}
        return portal.buscar(inicio, fim, pagina)

    def buscar_lista(janela: tuple[str | None, str | None], lista: str, pagina: int) -> dict:
        pedidos_de_lista.append((lista, pagina))
        selecionados = [item for item in na_janela(*janela) if item["lista"] == lista]
        corte = (pagina - 1) * POR_PAGINA
        return {"total": len(selecionados), "itens": selecionados[corte:corte + POR_PAGINA]}

    def listas_da_janela(pagina: dict) -> list | None:
        if "janela" not in pagina:
            return None
        return [functools.partial(buscar_lista, pagina["janela"], lista) for lista in ("a", "b")]

    paginas = baixar_dividindo_por_data(
        replace(_busca(portal), buscar=buscar, listas_da_janela=listas_da_janela), None, None
    )

    assert sorted(_ids(paginas)) == list(range(10))
    assert all("itens" in pagina for pagina in paginas)
    assert ("b", 1) in pedidos_de_lista
    # A lista "a" da janela do índice tem várias páginas, pedidas em ordem a partir da 1.
    paginas_de_a = [pagina for lista, pagina in pedidos_de_lista if lista == "a"]
    assert len(paginas_de_a) > 1
    assert paginas_de_a == list(range(1, len(paginas_de_a) + 1))


def test_item_repetido_entre_janelas_sai_uma_vez_e_o_repetido_na_mesma_janela_fica():
    class _PortalQueRepete(_Portal):
        """Devolve também o item da véspera do início da janela, e o item 99 duas vezes na página do item 0.

        O item 0, o mais antigo, sai na última página da janela, a única que
        pode vir com outro tamanho; se outra janela o traz como véspera, o 99
        dela é repetido entre janelas e sai.
        """

        def buscar(self, inicio, fim, pagina):
            resposta = super().buscar(inicio, fim, pagina)
            dia = _data(inicio)
            vespera = [item for item in self.itens if dia and item["data"] == dia - timedelta(days=1)]
            if any(item["data"] == dia for item in resposta["itens"]):
                resposta["itens"].extend(dict(item) for item in vespera)
            if 0 in [item["id"] for item in resposta["itens"]]:
                resposta["itens"].extend({"id": 99, "data": PISO} for _ in range(2))
            return resposta

    portal = _PortalQueRepete(_um_por_dia(25), teto=6)

    ids = _ids(_baixar(portal))

    assert sorted(ids) == [*range(25), 99, 99]


# A página 2 de uma janela do meio da coleta de ``_um_por_dia(25)``: as mais recentes já vieram, e a 1 dela também.
_FALHA_NO_MEIO = (date(2024, 1, 12), date(2024, 1, 15), 2)


def test_falha_depois_da_divisao_preserva_o_que_foi_baixado():
    portal = _Portal(_um_por_dia(25), teto=6)
    _baixar(portal)
    falha = _FALHA_NO_MEIO
    assert falha in portal.pedidos
    portal = _Portal(_um_por_dia(25), teto=6)
    portal.falhar_em = falha

    with pytest.raises(ColetaParcialError, match=rf"Falta o intervalo de {PISO} a {falha[1]}") as erro:
        _baixar(portal)

    assert isinstance(erro.value.__cause__, ConnectionError)
    assert erro.value.falhas == [(str(falha[0]), str(falha[1]), erro.value.__cause__)]
    baixados = erro.value.resultado["id"].tolist()
    # Tudo o que é mais recente que a janela que falhou, mais a página já lida dela.
    assert baixados == sorted(baixados, reverse=True)
    assert (erro.value.resultado["data"] > falha[1]).sum() > 0
    assert (erro.value.resultado["data"] <= falha[1]).sum() == POR_PAGINA
    assert portal.pedidos[-1] == falha


def test_nota_da_falha_da_janela_entra_na_mensagem():
    """A nota do erro da janela sai na mensagem, que o ``{exc!r}`` não mostrava."""
    portal = _Portal(_um_por_dia(25), teto=6)
    _baixar(portal)
    assert _FALHA_NO_MEIO in portal.pedidos
    portal.falhar_em = _FALHA_NO_MEIO
    portal.pedidos = []
    portal.nota = "Antes do 401, 2 download(s) falharam."

    with pytest.raises(ColetaParcialError, match=r": ConnectionError\('portal caiu'\) Antes do 401, 2 download"):
        _baixar(portal)


@pytest.mark.parametrize("falha", [(None, None, 1), (date(2024, 11, 1), HOJE, 1)])
def test_falha_sem_pagina_baixada_sobe_como_veio(falha):
    portal = _Portal(_um_por_dia(25), teto=6)
    portal.falhar_em = falha

    with pytest.raises(ConnectionError):
        _baixar(portal)


def test_falha_na_busca_que_nao_foi_dividida_levanta_coleta_parcial_como_o_laco_comum():
    """Antes, a falha subia crua e perdia a página 1; com ``auto_chunk=False``, o laço comum já a guardava."""
    portal = _Portal(_um_por_dia(5), teto=6)
    portal.falhar_em = (None, None, 2)
    with pytest.raises(ColetaParcialError) as no_laco_comum:
        baixar_com_teto(_busca(portal), None, None, None, auto_chunk=False)

    with pytest.raises(ColetaParcialError, match=r"^TJXX: a página 2 falhou") as erro:
        _baixar(portal)

    assert str(erro.value) == str(no_laco_comum.value)
    assert "faltam as páginas [2, 3], que podem ser pedidas de novo com paginas=." in str(erro.value)
    assert isinstance(erro.value.__cause__, ConnectionError)
    assert erro.value.falhas == [(None, None, erro.value.__cause__)]
    pd.testing.assert_frame_equal(erro.value.resultado, no_laco_comum.value.resultado)
    assert erro.value.resultado["id"].tolist() == [4, 3]


@pytest.mark.parametrize("dividida", [False, True], ids=["sem divisão", "com divisão"])
def test_parse_que_falha_no_parcial_deixa_subir_a_falha_da_pagina_com_nota(dividida):
    """Como no laço comum: a falha da página não fica escondida atrás da do parse."""
    portal = _Portal(_um_por_dia(25 if dividida else 5), teto=6)
    portal.falhar_em = _FALHA_NO_MEIO if dividida else (None, None, 2)

    def parse(_paginas: list[dict]) -> pd.DataFrame:
        raise ValueError("parse quebrado")

    with pytest.raises(ConnectionError, match="portal caiu") as erro:
        baixar_dividindo_por_data(replace(_busca(portal), parse=parse), None, None)

    assert any("não puderam ser lidas (ValueError('parse quebrado'))" in nota for nota in erro.value.__notes__)


@pytest.mark.parametrize(
    ("falha", "faltam", "n_linhas"), [(("b", 1), "a lista inteira", 6), (("b", 2), "as páginas [2]", 8)]
)
def test_falha_numa_lista_do_dia_unico_acima_do_alcance_tem_a_mensagem_do_laco_comum(falha, faltam, n_linhas):
    """O dia único acima do alcance vai à divisão, que não o parte e baixa cada lista do índice (o TJPE em "todos").

    Antes, a falha na lista "b" dizia só "a busca parou numa lista do índice"; agora a falha numa lista tem um
    texto só, o do laço comum.
    """
    dia = PISO.isoformat()
    itens = [{**item, "data": PISO} for item in _itens_em_listas(10, em_b=4)]  # 6 na "a" e 4 na "b": 10 > 6

    def falhar(*, auto_chunk: bool) -> ColetaParcialError:
        portal = _PortalComIndice(itens, teto=6)
        portal.falhar_na_lista = falha
        busca = portal.busca()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with pytest.raises(ColetaParcialError) as erro:
                baixar_com_teto(busca, None, dia, dia, auto_chunk=auto_chunk)
        assert portal.pedidos == [(PISO, PISO, 1)]  # o índice do dia, uma vez: a divisão não o parte
        return erro.value

    na_divisao, no_laco_comum = falhar(auto_chunk=True), falhar(auto_chunk=False)

    assert str(na_divisao) == str(no_laco_comum)
    assert str(na_divisao).startswith(f"TJXX: a página {falha[1]} da lista 'b' falhou (ConnectionError")
    assert str(na_divisao).endswith(f"da lista 'b', faltam {faltam}.")
    assert na_divisao.falhas == [(None, None, na_divisao.__cause__)]
    pd.testing.assert_frame_equal(na_divisao.resultado, no_laco_comum.resultado)
    assert len(na_divisao.resultado) == n_linhas  # a lista "a" inteira e, na falha da página 2, a 1 da "b"


@pytest.mark.parametrize("auto_chunk", [True, False], ids=["na divisão", "no laço comum"])
def test_recusa_na_pagina_1_de_uma_lista_do_dia_unico_sobe_como_veio(auto_chunk):
    """Como no laço comum, a recusa do portal (``busca.recusas``) na página 1 de uma lista não vira coleta parcial.

    Antes, na divisão que não se divide (o dia único acima do alcance), ela subia num ``ColetaParcialError`` com as
    listas anteriores, e no laço comum, como veio.
    """
    dia = PISO.isoformat()
    portal = _PortalComIndice([{**item, "data": PISO} for item in _itens_em_listas(10, em_b=4)], teto=6)
    portal.recusar_lista = "b"
    busca = portal.busca()

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with pytest.raises(_RecusaDoPortal):
            baixar_com_teto(busca, None, dia, dia, auto_chunk=auto_chunk)


def test_falha_na_lista_unica_do_indice_da_busca_que_nao_foi_dividida_diz_as_paginas_que_faltam():
    """Com uma lista só (o TJPE no dia único no teto), a mensagem é a do laço comum, com as páginas da lista."""
    portal = _PortalComIndice(_itens_em_listas(10, em_b=0), teto=20, pedidas=("a",))
    portal.falhar_na_lista = ("a", 3)

    with pytest.raises(ColetaParcialError, match="TJXX: a página 3 falhou") as erro:
        baixar_dividindo_por_data(portal.busca(), None, None)

    assert "faltam as páginas range(3, 6), que podem ser pedidas de novo com paginas=." in str(erro.value)
    assert list(erro.value.resultado["id"]) == [9, 8, 7, 6]
    assert erro.value.falhas == [(None, None, erro.value.__cause__)]


def test_intervalo_entre_todas_as_requisicoes_menos_antes_da_primeira(mocker):
    sleep = mocker.patch("juscraper.core.intervalo.time.sleep")
    mocker.patch("juscraper.core.intervalo.time.monotonic", return_value=0.0)
    portal = _Portal(_um_por_dia(25), teto=6)

    _baixar(portal, sleep_time=0.5)

    assert [chamada.args for chamada in sleep.call_args_list] == [(0.5,)] * (len(portal.pedidos) - 1)


def test_pagina_que_nao_divide_o_teto_para_na_ultima_pagina_inteira():
    """Com 2 por página e teto 7, o portal recusa a página 4: 6 resultados cabem, 7 não."""
    portal = _Portal(_um_por_dia(7), teto=7)

    paginas = _baixar(portal)

    assert _ids(paginas) == list(reversed(range(7)))
    assert len(portal.pedidos) > 4  # foi dividida, em vez de pedir a página 4 da busca inteira


@pytest.mark.filterwarnings("ignore:.*os resultados passam dos 6 primeiros:UserWarning")
def test_portal_que_ignora_o_filtro_de_data_interrompe_a_coleta():
    """Sem a trava, a divisão desceria a cada dia do intervalo baixando o teto em todos."""
    portal = _Portal(_um_por_dia(25), teto=6)
    portal.ignora_datas = True

    with pytest.raises(ColetaParcialError, match="parou na janela") as erro:
        _baixar(portal)

    assert isinstance(erro.value.__cause__, RespostaInesperadaDaDivisaoError)
    assert len(portal.pedidos) < 40


class _PortalQueErra(_Portal):
    """Troca a resposta de uma página (janela da busca original) por ``resposta(pagina)``."""

    def __init__(self, itens, teto, trocadas):
        super().__init__(itens, teto)
        self.trocadas = trocadas

    def buscar(self, inicio, fim, pagina):
        resposta = super().buscar(inicio, fim, pagina)
        return self.trocadas.get(pagina, lambda r: r)(resposta)


def test_primeira_pagina_sem_contagem_levanta():
    """A página de erro, sem o total, não vira busca vazia (antes, ``or 0``)."""
    portal = _PortalQueErra(_um_por_dia(3), teto=6, trocadas={1: lambda r: {"itens": r["itens"]}})

    with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
        _baixar(portal)


@pytest.mark.parametrize(
    ("troca", "mensagem"),
    [
        (lambda r: {"total": r["total"]}, "veio sem resultados.*não é uma página de resultados"),
        (lambda r: {"total": r["total"], "itens": []}, "veio sem resultados.*deveria trazer"),
        (
            lambda r: {"total": r["total"], "itens": _Portal(_um_por_dia(5), teto=6).buscar(None, None, 1)["itens"]},
            "repete os itens da página 1",
        ),
    ],
    ids=["sem a lista", "lista vazia dentro do total", "repete a página 1"],
)
def test_pagina_seguinte_conferida(troca, mensagem):
    """A página reprovada depois da primeira é uma falha como a do pedido: vem com a página 1 já baixada."""
    portal = _PortalQueErra(_um_por_dia(5), teto=6, trocadas={2: troca})

    with pytest.raises(ColetaParcialError, match="a página 2 falhou") as erro:
        _baixar(portal)

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert re.search(mensagem, str(erro.value.__cause__))
    assert erro.value.resultado["id"].tolist() == [4, 3]


@pytest.mark.filterwarnings("ignore:.*a contagem chega aos 6 resultados:UserWarning")
def test_contagem_no_teto_sem_a_conferencia_da_soma_para_pela_data_dos_itens():
    """Sem total real, a soma não acusa o filtro ignorado; a data de um item fora da janela acusa."""
    portal = _Portal(_um_por_dia(25), teto=6)
    portal.teto_da_contagem = portal.teto
    portal.ignora_datas = True

    with pytest.raises((ColetaParcialError, RespostaInesperadaDaDivisaoError)) as erro:
        _baixar(portal)

    causa = erro.value if isinstance(erro.value, RespostaInesperadaDaDivisaoError) else erro.value.__cause__
    assert isinstance(causa, RespostaInesperadaDaDivisaoError)
    assert "trouxe um resultado de" in str(causa)
    assert len(portal.pedidos) < 40


def test_so_o_fim_antes_do_piso_nao_inverte_a_janela():
    antes = PISO - timedelta(days=10)
    portal = _Portal([{"id": i, "data": antes} for i in range(9)], teto=6)

    with pytest.warns(UserWarning, match=rf"em 1 dia, .*: {antes} \(9\)"):
        paginas = _baixar(portal, None, antes)

    assert portal.pedidos[1] == (antes, antes, 1)
    assert _ids(paginas) == list(range(6))


def test_item_sem_chave_nao_conta_como_repetido_entre_janelas():
    itens: list[dict] = [
        {"id": None, "data": PISO + timedelta(days=200)},
        {"id": 5, "data": PISO + timedelta(days=100)},
    ]
    portal = _Portal([*itens, {"id": None, "data": PISO + timedelta(days=1)}], teto=2)

    paginas = _baixar(portal)

    assert _ids(paginas) == [None, 5, None]


@pytest.mark.parametrize("teto_da_contagem", [6, 20])
def test_contagem_que_para_exige_a_trava_das_datas(teto_da_contagem):
    with pytest.raises(TypeError, match="exige data_do_item"):
        BuscaComTeto(
            tribunal="TJXX", rotulo="data_julgamento", teto=6, por_pagina=POR_PAGINA, piso=PISO,
            buscar=_Portal([], teto=6).buscar, contar_resultados=lambda pagina: pagina.get("total"),
            itens=lambda pagina: pagina.get("itens"), chave=lambda item: item["id"], parse=pd.DataFrame, sleep_time=0,
            teto_da_contagem=teto_da_contagem,
        )


@pytest.mark.parametrize(
    ("teto_da_contagem", "alcance", "parou"),
    [
        (None, 9, []),  # total inteiro: a última página inteira dentro do teto
        (10, 10, [10, 19, 20]),  # para no teto (ComunicaCNJ): a última página é a parcial, e o teto diz "pelo menos"
        (20, 9, [20]),  # para acima do teto (Falcão): abaixo de 20, a contagem é o total real
    ],
)
def test_teto_da_contagem_diz_onde_a_contagem_para_no_teto_ou_acima_dele(teto_da_contagem, alcance, parou):
    """O campo único faz o que faziam ``contagem_para_no_teto`` (no teto) e ``teto_da_contagem`` (acima)."""
    busca = replace(
        _busca(_Portal([], teto=10)), por_pagina=3, teto_da_contagem=teto_da_contagem, data_do_item=lambda i: i["data"]
    )
    totais = [9, 10, 19, 20]

    assert busca.alcance == alcance
    assert busca.contagem_para_no_teto is (teto_da_contagem == 10)
    assert [total for total in totais if busca.contagem_parou(total)] == parou
    assert [total for total in totais if busca.passa_do_alcance(total)] == [10, 19, 20]
    assert [busca.descrever(total) for total in (9, 20)] == ["9", "pelo menos 20" if parou else "20"]


def _busca_que_para_no_teto(teto: int = 30, por_pagina: int = 10, **campos: Any) -> BuscaComTeto[dict]:
    """A busca cuja contagem para no próprio teto (ComunicaCNJ, TJPA e TJPE)."""
    portal = _Portal([], teto=teto)
    portal.teto_da_contagem = teto
    return replace(_busca(portal), por_pagina=por_pagina, **campos)


@pytest.mark.parametrize(("por_pagina", "ultima"), [(10, 3), (7, 5), (30, 1)])
def test_ultima_pagina_dentro_do_teto(por_pagina, ultima):
    assert _busca_que_para_no_teto(por_pagina=por_pagina).ultima_pagina == ultima


@pytest.mark.parametrize("paginas", [None, [2, 4], range(1, 10**7)])
def test_contagem_no_teto_avisa_com_todas_e_com_selecao_alem_da_ultima_pagina(paginas):
    """A contagem que para no teto não diz o total real: o aviso sai da busca, em todo laço que a usa."""
    mensagem = (
        r"TJXX: a contagem parou no teto de 30 resultados.*para na página 3.*"
        r"data_julgamento_inicio/data_julgamento_fim"
    )
    with pytest.warns(UserWarning, match=mensagem):
        _busca_que_para_no_teto().avisar_contagem_no_teto(selecao_de_paginas(paginas), 30, 3)


@pytest.mark.parametrize(
    ("campos", "paginas", "n_resultados"),
    [
        ({}, [1, 3], 30),  # no teto, mas a seleção cabe nele
        ({}, range(1, 4), 30),
        ({}, None, 29),  # abaixo do teto, a contagem é o total real
        ({}, [5], 29),
        ({"teto_da_contagem": 40}, None, 40),  # a contagem para acima do teto (Falcão): o aviso é outro
        ({"teto_da_contagem": None, "data_do_item": None}, None, 30),  # o total inteiro
    ],
)
def test_contagem_no_teto_sem_aviso(campos, paginas, n_resultados, recwarn):
    _busca_que_para_no_teto(**campos).avisar_contagem_no_teto(selecao_de_paginas(paginas), n_resultados, 3)
    assert len(recwarn) == 0


@pytest.mark.parametrize(
    ("total", "teto_da_contagem", "texto"),
    [(9, None, "9"), (20, None, "20"), (19, 20, "19"), (20, 20, "pelo menos 20"), (21, 20, "pelo menos 21")],
)
def test_descrever_contagem_e_o_texto_da_busca(total, teto_da_contagem, texto):
    """O laço próprio que avisa sem montar a busca (Falcão) usa o mesmo texto que ``BuscaComTeto.descrever``."""
    assert descrever_contagem(total, teto_da_contagem) == texto
    if teto_da_contagem is not None:
        assert _busca_que_para_no_teto(teto=10, teto_da_contagem=teto_da_contagem).descrever(total) == texto


def test_teto_da_contagem_abaixo_do_teto_levanta():
    with pytest.raises(ValueError, match="abaixo de teto"):
        replace(_busca(_Portal([], teto=10)), teto_da_contagem=5, data_do_item=lambda item: item["data"])


def test_leitores_json_leem_contagem_itens_e_chave_nos_caminhos_da_resposta():
    resposta = RespostaJson(("hits", "total"), ("hits", "hits"), "_id")
    pagina = {"hits": {"total": 7, "hits": [{"_id": "a"}, {"_id": "b"}]}}

    busca: BuscaComTeto[dict] = BuscaComTeto(
        **leitores_json(resposta),
        tribunal="TJXX",
        rotulo="data_julgamento",
        teto=10,
        por_pagina=2,
        piso=PISO,
        buscar=_Portal([], teto=10).buscar,
        parse=pd.DataFrame,
        sleep_time=0.0,
    )
    assert busca.contar_resultados(pagina) == 7
    assert busca.itens_da_pagina(pagina) == (2, ["a", "b"])
    assert busca.n_itens({"erro": 1}) is None
    assert busca.itens_da_pagina({"erro": 1}) is None


def test_baixar_com_teto_com_paginas_vai_pelo_laco_comum_sem_dividir():
    portal = _Portal(_um_por_dia(30), teto=10)

    paginas = baixar_com_teto(_busca(portal), selecao_de_paginas([3, 1]), "2024-01-05", "2024-01-20", auto_chunk=True)

    # O laço comum: a menor primeiro, o retorno na ordem pedida, as datas de quem chamou em todos os pedidos.
    assert _ids(paginas) == [15, 14, 19, 18]
    assert portal.pedidos == [(date(2024, 1, 5), date(2024, 1, 20), 1), (date(2024, 1, 5), date(2024, 1, 20), 3)]


def test_baixar_com_teto_sem_auto_chunk_para_no_teto_com_aviso():
    portal = _Portal(_um_por_dia(30), teto=10)

    with pytest.warns(UserWarning, match="só entrega as 5 primeiras"):
        paginas = baixar_com_teto(_busca(portal), None, None, None, auto_chunk=False)

    assert _ids(paginas) == list(reversed(range(20, 30)))
    assert all(pedido[:2] == (None, None) for pedido in portal.pedidos)


def test_baixar_com_teto_divide_com_auto_chunk():
    portal = _Portal(_um_por_dia(30), teto=10)

    paginas = baixar_com_teto(_busca(portal), None, None, None, auto_chunk=True)

    assert sorted(_ids(paginas)) == list(range(30))


def test_baixar_com_teto_divide_dentro_dos_limites_de_quem_chamou():
    portal = _Portal(_um_por_dia(30), teto=10)

    paginas = baixar_com_teto(_busca(portal), None, "2024-01-05", "2024-01-20", auto_chunk=True)

    assert sorted(_ids(paginas)) == list(range(4, 20))


def _portal_com_contagem_no_teto(n: int) -> _Portal:
    """Como o TJPA: a contagem para no teto de 10, e a página além dele é recusada."""
    portal = _Portal(_um_por_dia(n), teto=10)
    portal.teto_da_contagem = portal.teto
    return portal


def test_baixar_com_teto_divide_a_contagem_que_para_no_teto():
    portal = _portal_com_contagem_no_teto(30)

    with pytest.warns(UserWarning, match="pelo menos 10 resultados"):
        paginas = baixar_com_teto(_busca(portal), None, None, None, auto_chunk=True)

    assert sorted(_ids(paginas)) == list(range(30))


def test_baixar_com_teto_sem_auto_chunk_avisa_a_contagem_no_teto():
    portal = _portal_com_contagem_no_teto(30)

    with pytest.warns(UserWarning, match="a contagem parou no teto de 10 resultados") as avisos:
        paginas = baixar_com_teto(_busca(portal), None, None, None, auto_chunk=False)

    assert len(avisos) == 1
    assert "janelas de data_julgamento_inicio/data_julgamento_fim" in str(avisos[0].message)
    assert _ids(paginas) == list(reversed(range(20, 30)))


@pytest.mark.parametrize(("n", "paginas"), [(9, None), (30, [1, 5])])
def test_baixar_com_teto_sem_aviso_abaixo_do_teto_ou_com_paginas_ao_alcance(recwarn, n, paginas):
    portal = _portal_com_contagem_no_teto(n)

    baixar_com_teto(
        _busca(portal), None if paginas is None else selecao_de_paginas(paginas), None, None, auto_chunk=False
    )

    assert not recwarn.list


def test_baixar_com_teto_recusa_a_pagina_alem_do_teto_da_contagem():
    portal = _portal_com_contagem_no_teto(30)

    with pytest.raises(ValueError, match="só entrega as 5 primeiras páginas"):
        baixar_com_teto(_busca(portal), selecao_de_paginas([6]), None, None, auto_chunk=True)
    assert portal.pedidos == []


@pytest.mark.parametrize(
    ("inicio", "fim", "fim_da_esquerda"),
    [
        (date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 1)),  # dois dias: um para cada metade
        (date(2024, 1, 1), date(2024, 1, 3), date(2024, 1, 2)),  # dias em número ímpar: o do meio fica na mais antiga
        (date(2024, 2, 28), date(2024, 3, 1), date(2024, 2, 29)),  # virada de mês em ano bissexto
    ],
)
def test_partir_ao_meio_da_metades_contiguas_sem_dia_em_comum(inicio, fim, fim_da_esquerda):
    assert partir_ao_meio(inicio, fim) == ((inicio, fim_da_esquerda), (fim_da_esquerda + timedelta(days=1), fim))


@pytest.mark.parametrize("fim", [date(2024, 1, 1), date(2023, 12, 31)])
def test_partir_ao_meio_recusa_dia_unico_ou_janela_invertida(fim):
    with pytest.raises(ValueError, match="não pode ser partida ao meio"):
        partir_ao_meio(date(2024, 1, 1), fim)


@pytest.mark.parametrize(
    ("inicio", "fim", "partes", "esperado"),
    [
        # 366 dias em 6 partes de 61, contíguas, a mais antiga primeiro.
        (date(2024, 1, 1), date(2024, 12, 31), 6, [
            (date(2024, 1, 1), date(2024, 3, 1)), (date(2024, 3, 2), date(2024, 5, 1)),
            (date(2024, 5, 2), date(2024, 7, 1)), (date(2024, 7, 2), date(2024, 8, 31)),
            (date(2024, 9, 1), date(2024, 10, 31)), (date(2024, 11, 1), date(2024, 12, 31)),
        ]),
        # 4 dias em 3 partes: os tamanhos diferem em um dia, no máximo, e a sobra fica na mais antiga.
        (date(2024, 1, 1), date(2024, 1, 4), 3, [
            (date(2024, 1, 1), date(2024, 1, 2)), (date(2024, 1, 3), date(2024, 1, 3)),
            (date(2024, 1, 4), date(2024, 1, 4)),
        ]),
        # Mais partes que dias: uma janela por dia, nenhuma vazia.
        (date(2024, 1, 1), date(2024, 1, 3), 10, [
            (date(2024, 1, 1), date(2024, 1, 1)), (date(2024, 1, 2), date(2024, 1, 2)),
            (date(2024, 1, 3), date(2024, 1, 3)),
        ]),
    ],
)
def test_partir_em_corta_em_partes_de_mesmo_tamanho_sem_dia_em_comum(inicio, fim, partes, esperado):
    assert partir_em(inicio, fim, partes) == esperado


@pytest.mark.parametrize(("fim", "partes"), [(date(2024, 1, 1), 3), (date(2023, 12, 31), 3), (date(2024, 2, 1), 1)])
def test_partir_em_recusa_dia_unico_janela_invertida_ou_uma_parte(fim, partes):
    with pytest.raises(ValueError, match="não pode ser cortada"):
        partir_em(date(2024, 1, 1), fim, partes)


def _a_cada(dias: int, n: int) -> list[dict]:
    """``n`` itens, um a cada ``dias`` dias a partir de ``PISO``: a busca espalhada pelo ano."""
    return [{"id": i, "data": PISO + timedelta(days=dias * i)} for i in reversed(range(n))]


def _so_para_contar(portal: _Portal) -> int:
    """Quantos pedidos foram a página 1 de uma janela acima do teto, que só serviu para contá-la."""
    def total(inicio: date | None, fim: date | None) -> int:
        return sum((inicio or date.min) <= item["data"] <= (fim or date.max) for item in portal.itens)

    return sum(pagina == 1 and total(inicio, fim) > portal.teto for inicio, fim, pagina in portal.pedidos)


def test_corte_proporcional_gasta_menos_pedidos_que_o_corte_ao_meio():
    """Com o total real, a janela é cortada de uma vez, sem os níveis intermediários do corte ao meio."""
    ao_meio, proporcional = _Portal(_a_cada(3, 120), teto=6), _Portal(_a_cada(3, 120), teto=6)

    paginas_ao_meio = baixar_dividindo_por_data(_busca(ao_meio), None, None, corte_proporcional=False)
    paginas = _baixar(proporcional)

    assert sorted(_ids(paginas)) == sorted(_ids(paginas_ao_meio)) == list(range(120))
    # A busca é cortada em 8 partes (o máximo; ceil(120 / 4,8) daria 25), de uns 15 itens cada, e cada uma é
    # cortada de novo: 9 pedidos só para contar, contra 30 do corte ao meio.
    assert (_so_para_contar(proporcional), _so_para_contar(ao_meio)) == (9, 30)
    assert len(proporcional.pedidos) < len(ao_meio.pedidos)


@pytest.mark.parametrize(("total", "partes"), [(7, 2), (25, 6), (38, 8), (10_000, 8)])
def test_partes_do_corte_miram_80_por_cento_do_alcance_de_duas_a_oito(total, partes):
    """Alcance 6: ceil(total / 4,8) partes, nunca menos de duas nem mais de oito."""
    assert _busca(_Portal([], teto=6)).partes_do_corte(total) == partes


def test_contagem_parada_continua_no_corte_ao_meio():
    """Falcão: a busca com a contagem parada se parte ao meio; a janela com o total real, na proporção dele."""
    portal = _Portal(_um_por_dia(25), teto=6)
    portal.teto_da_contagem = 20

    paginas = _baixar(portal)

    assert _ids(paginas) == list(reversed(range(25)))
    # Enquanto a janela conta 20 (parou), ela se parte ao meio: a busca, e a metade antiga, até 01/01 a 23/01 (23).
    assert portal.pedidos[:3] == [(None, None, 1), (date(2024, 7, 2), HOJE, 1), (PISO, date(2024, 7, 1), 1)]
    assert (PISO, date(2024, 1, 23), 1) in portal.pedidos
    # A metade de 13/01 a 23/01 conta 11, o total real: é cortada de uma vez em ceil(11 / 4,8) = 3 partes.
    cortadas = [(date(2024, 1, 21), date(2024, 1, 23)), (date(2024, 1, 17), date(2024, 1, 20)),
                (date(2024, 1, 13), date(2024, 1, 16))]
    indice = portal.pedidos.index((date(2024, 1, 13), date(2024, 1, 23), 1))
    assert [pedido[:2] for pedido in portal.pedidos[indice + 1:] if pedido[2] == 1][:3] == cortadas


def test_contagem_da_busca_confere_os_itens_da_pagina():
    """A contagem menor que os itens da própria página não é a desta busca."""
    busca = _busca(_Portal([], teto=6))

    assert busca.contagem({"total": 3, "itens": [{"id": 1}, {"id": 2}]}).n_pags == 2
    with pytest.raises(PaginaInesperadaError, match="TJXX: a página lida traz 2 resultado") as erro:
        busca.contagem({"total": 1, "itens": [{"id": 1}, {"id": 2}]})
    assert erro.value.tribunal == "TJXX"


# ---------------------------------------------------------------- retomada

def _baixar_na_pasta(
    portal: _Portal, pasta, inicio: date | None = None, *, corte_proporcional: bool = True
) -> pd.DataFrame:
    """A divisão com ``retomada`` (como o ``*_download``) e a leitura da pasta (como o ``*_parse``)."""
    busca = _busca(portal)
    retomada = Retomada(pasta, {"tribunal": "TJXX", "metodo": "cjsg", "busca": {}})
    try:
        inicio_iso = inicio.isoformat() if inicio else None
        assert baixar_dividindo_por_data(
            busca, inicio_iso, None, retomada=retomada, corte_proporcional=corte_proporcional
        ) == []
    finally:
        retomada.fechar()
    return tabela_da_retomada(pasta, busca.parse, tribunal="TJXX", metodo="cjsg")


class _PortalQueRepete(_Portal):
    """Devolve também o item da véspera do início da janela: ele se repete entre janelas."""

    def buscar(self, inicio, fim, pagina):
        resposta = super().buscar(inicio, fim, pagina)
        dia = _data(inicio)
        if any(item["data"] == dia for item in resposta["itens"]):
            vespera = [item for item in self.itens if dia and item["data"] == dia - timedelta(days=1)]
            resposta["itens"].extend(dict(item) for item in vespera)
        return resposta


def test_retomada_da_divisao_da_o_mesmo_resultado_sem_os_repetidos(tmp_path):
    esperado = _ids(_baixar(_PortalQueRepete(_um_por_dia(25), teto=6), fim=HOJE))

    df = _baixar_na_pasta(_PortalQueRepete(_um_por_dia(25), teto=6), tmp_path)

    assert df["id"].tolist() == esperado


def test_retomada_da_divisao_pula_janelas_e_paginas_gravadas(tmp_path, recwarn):
    completo = _PortalQueRepete(_um_por_dia(25), teto=6)
    esperado = _baixar_na_pasta(completo, tmp_path / "completo")["id"].tolist()
    falha = _FALHA_NO_MEIO
    assert falha in completo.pedidos
    portal = _PortalQueRepete(_um_por_dia(25), teto=6)
    portal.falhar_em = falha

    with pytest.raises(ColetaParcialError, match="Parou na janela") as erro:
        _baixar_na_pasta(portal, tmp_path / "pasta")
    assert len(erro.value.resultado) > 0
    antes = list(portal.pedidos[:-1])
    avisos = len([aviso for aviso in recwarn.list if "será dividida" in str(aviso.message)])

    portal = _PortalQueRepete(_um_por_dia(25), teto=6)
    df = _baixar_na_pasta(portal, tmp_path / "pasta")

    assert df["id"].tolist() == esperado
    # De novo, só a página 1 da janela interrompida, para contá-la; nenhuma página gravada nem janela completa.
    contagem = (*falha[:2], 1)
    assert set(portal.pedidos) & set(antes) == {contagem}
    assert portal.pedidos[:2] == [contagem, falha]
    assert len([aviso for aviso in recwarn.list if "será dividida" in str(aviso.message)]) == avisos


def test_retomada_em_outro_dia_refaz_as_mesmas_janelas(tmp_path, mocker):
    portal = _Portal(_um_por_dia(25), teto=6)
    portal.falhar_em = (None, None, 1)
    with pytest.raises(ConnectionError, match="portal caiu"):
        _baixar_na_pasta(portal, tmp_path)

    mocker.patch("juscraper.utils.divisao_por_data.hoje", return_value=HOJE + timedelta(days=30))
    portal = _Portal(_um_por_dia(25), teto=6)
    _baixar_na_pasta(portal, tmp_path)

    # A busca vai como pedida, sem data final; o fim fixado na primeira sessão, e não o hoje
    # da retomada, fecha as janelas em que ela se parte.
    assert portal.pedidos[0] == (None, None, 1)
    filhas = portal.pedidos[1:]
    assert filhas
    assert max(fim for _, fim, _ in filhas if fim is not None) == HOJE
    assert all(fim is not None for _, fim, _ in filhas)


def _trocar_corte(pasta, corte: str | None) -> None:
    """Troca a regra de corte do manifesto; ``None`` a tira, como o gravava a versão de antes do corte proporcional."""
    arquivo = pasta / "manifest.json"
    manifesto = json.loads(arquivo.read_text(encoding="utf-8"))
    manifesto["divisao"].pop("corte")
    if corte is not None:
        manifesto["divisao"]["corte"] = corte
    arquivo.write_text(json.dumps(manifesto), encoding="utf-8")


def test_pasta_dividida_grava_a_regra_de_corte(tmp_path):
    _baixar_na_pasta(_Portal(_um_por_dia(25), teto=6), tmp_path)

    manifesto = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifesto["divisao"] == {"fim": HOJE.isoformat(), "corte": "proporcional"}


def test_pasta_dividida_ao_meio_antes_do_corte_proporcional_retoma_com_as_mesmas_janelas(tmp_path):
    """A pasta sem a regra de corte, gravada antes dela, segue partindo ao meio, nas mesmas janelas.

    Só a página 1 da janela interrompida, que a conta de novo, é pedida outra vez.
    """
    completo = _PortalQueRepete(_um_por_dia(25), teto=6)
    esperado = _baixar_na_pasta(completo, tmp_path / "completo", corte_proporcional=False)["id"].tolist()
    falha = [pedido for pedido in completo.pedidos if pedido[2] == 3][2]
    portal = _PortalQueRepete(_um_por_dia(25), teto=6)
    portal.falhar_em = falha
    with pytest.raises(ColetaParcialError, match="Parou na janela"):
        _baixar_na_pasta(portal, tmp_path / "pasta", corte_proporcional=False)
    antes = list(portal.pedidos[:-1])
    _trocar_corte(tmp_path / "pasta", None)

    portal = _PortalQueRepete(_um_por_dia(25), teto=6)
    df = _baixar_na_pasta(portal, tmp_path / "pasta")

    assert df["id"].tolist() == esperado
    contagem = (*falha[:2], 1)
    assert portal.pedidos[:2] == [contagem, falha]
    assert set(portal.pedidos) & set(antes) == {contagem}
    assert set(portal.pedidos) <= set(completo.pedidos)  # as mesmas janelas do corte ao meio


def test_pasta_com_regra_de_corte_desconhecida_e_recusada_antes_de_requisitar(tmp_path):
    portal = _Portal(_um_por_dia(25), teto=6)
    _baixar_na_pasta(portal, tmp_path)
    _trocar_corte(tmp_path, "outra")

    with pytest.raises(PastaRecusadaError, match="regra de corte 'outra'"):
        Retomada(tmp_path, {"tribunal": "TJXX", "metodo": "cjsg", "busca": {}})


class _PortalComIndice(_Portal):
    """Responde à busca e a cada janela com o índice das listas, sem itens, como a escolha do TJPE.

    Cada item tem a ``"lista"`` em que sai. O índice conta todos os itens da
    janela, e oferece só as ``pedidas`` que têm item nela: a lista sem item
    não é pedida.
    """

    def __init__(self, itens: list[dict], teto: int, pedidas: tuple[str, ...] = ("a", "b")):
        super().__init__(itens, teto)
        self.pedidas = pedidas
        self.pedidos_de_lista: list[tuple[str, int]] = []
        # Os mesmos pedidos, com a janela: ``(inicio, fim, lista, pagina)``.
        self.pedidos_nas_janelas: list[tuple[str | None, str | None, str, int]] = []
        self.falhar_na_lista: tuple[str, int] | None = None
        self.falhar_na_janela: tuple[str | None, str | None, str, int] | None = None
        self.recusar_lista: str | None = None

    def _na_janela(self, janela: tuple[str | None, str | None], lista: str | None = None) -> list[dict]:
        inicio, fim = _data(janela[0]), _data(janela[1])

        def na_janela(item: dict) -> bool:
            if (inicio, fim) == (None, None):
                return True
            return item["data"] is not None and (inicio or date.min) <= item["data"] <= (fim or date.max)

        return [item for item in self.itens if (lista is None or item["lista"] == lista) and na_janela(item)]

    def buscar(self, inicio: str | None, fim: str | None, pagina: int) -> dict:
        assert pagina == 1, "o índice não pagina"
        self.pedidos.append((_data(inicio), _data(fim), pagina))
        return {"total": len(self._na_janela((inicio, fim))), "janela": (inicio, fim)}

    def lista(self, janela: tuple[str | None, str | None], nome: str, pagina: int) -> dict:
        self.pedidos_de_lista.append((nome, pagina))
        if (nome, pagina) == self.falhar_na_lista or (*janela, nome, pagina) == self.falhar_na_janela:
            raise com_nota(ConnectionError("portal caiu"), self.nota)
        self.pedidos_nas_janelas.append((*janela, nome, pagina))
        if (nome, pagina) == (self.recusar_lista, 1):
            raise _RecusaDoPortal("busca recusada")
        selecionados = self._na_janela(janela, nome)
        corte = (pagina - 1) * POR_PAGINA
        return {"total": len(selecionados), "itens": selecionados[corte:corte + POR_PAGINA]}

    def listas_da_janela(self, pagina: dict) -> list:
        janela = pagina["janela"]
        return [
            ListaDoIndice(nome, functools.partial(self.lista, janela, nome))
            for nome in self.pedidas
            if self._na_janela(janela, nome)
        ]

    def busca(self, sleep_time: float = 0.0) -> BuscaComTeto[dict]:
        return replace(
            _busca(self, sleep_time),
            buscar=self.buscar,
            listas_da_janela=self.listas_da_janela,
            nome_dos_itens="documentos",
            recusas=(_RecusaDoPortal,),
        )


class _RecusaDoPortal(Exception):
    """A recusa da busca, que sobe como veio da página 1 de uma lista."""


def _itens_em_listas(n: int, *, em_b: int) -> list[dict]:
    """``n`` itens, um por dia a partir de ``PISO``; os ``em_b`` mais antigos saem na lista "b", os demais na "a"."""
    return [{**item, "lista": "b" if item["id"] < em_b else "a"} for item in _um_por_dia(n)]


def test_janela_sem_lista_a_pedir_nao_pede_nem_espera_o_intervalo(mocker):
    """A janela cujo índice não oferece lista não faz pedido nenhum além do índice, nem a pausa antes dele.

    Antes, o índice sem lista era baixado como se fosse a própria lista, e a
    coleta parava; o TJPE fingia a lista vazia, com uma pausa a mais por janela.
    """
    sleep = mocker.patch("juscraper.core.intervalo.time.sleep")
    mocker.patch("juscraper.core.intervalo.time.monotonic", return_value=0.0)
    portal = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6, pedidas=("a",))

    paginas = baixar_com_teto(portal.busca(sleep_time=0.5), None, None, None, auto_chunk=True)

    assert sorted(_ids(paginas)) == list(range(6, 12))
    assert {nome for nome, _ in portal.pedidos_de_lista} == {"a"}
    n_pedidos = len(portal.pedidos) + len(portal.pedidos_de_lista)
    assert [chamada.args for chamada in sleep.call_args_list] == [(0.5,)] * (n_pedidos - 1)


def test_aviso_final_separa_a_contagem_do_indice_da_das_listas_baixadas():
    itens = [*_itens_em_listas(12, em_b=6), {"id": 100, "data": None, "lista": "a"}]
    portal = _PortalComIndice(itens, teto=6, pedidas=("a",))

    with pytest.warns(UserWarning, match="informou 13 resultados") as avisos:
        baixar_com_teto(portal.busca(), None, None, None, auto_chunk=True)

    final = str(avisos[-1].message)
    assert "as janelas de data_julgamento somaram 12" in final
    assert "as listas baixadas das janelas somaram 6 documentos" in final


def test_divisao_nao_pede_de_novo_a_primeira_pagina_ja_baixada():
    portal = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    primeira = portal.buscar(None, None, 1)

    paginas = baixar_com_teto(portal.busca(), None, None, None, auto_chunk=True, primeira=primeira)

    assert sorted(_ids(paginas)) == list(range(12))
    assert portal.pedidos.count((None, None, 1)) == 1


def test_laco_comum_baixa_as_paginas_pedidas_de_cada_lista_do_indice():
    portal = _PortalComIndice(_itens_em_listas(10, em_b=5), teto=20)
    primeira = portal.buscar(None, None, 1)

    paginas = baixar_com_teto(
        portal.busca(), selecao_de_paginas([1, 2]), None, None, auto_chunk=True, primeira=primeira
    )

    assert _ids(paginas) == [9, 8, 7, 6, 4, 3, 2, 1]
    assert portal.pedidos == [(None, None, 1)]
    assert portal.pedidos_de_lista == [("a", 1), ("a", 2), ("b", 1), ("b", 2)]


@pytest.mark.parametrize(
    ("falha", "mensagem", "n_linhas"),
    [
        (("b", 2), r"página 2 da lista 'b' falhou.*da lista 'b', faltam as páginas \[2\]\.$", 6),
        (("b", 1), r"página 1 da lista 'b' falhou.*da lista 'b', faltam a lista inteira\.$", 4),
        (("a", 2), r"página 2 da lista 'a'.*faltam as páginas \[2\], e as listas seguintes, 'b', não", 2),
    ],
)
def test_laco_comum_falha_numa_lista_guarda_o_que_veio(falha, mensagem, n_linhas):
    portal = _PortalComIndice(_itens_em_listas(10, em_b=5), teto=20)
    portal.falhar_na_lista = falha

    with pytest.raises(ColetaParcialError, match=mensagem) as erro:
        baixar_com_teto(portal.busca(), selecao_de_paginas([1, 2]), None, None, auto_chunk=True)

    assert len(erro.value.resultado) == n_linhas
    assert isinstance(erro.value.__cause__, ConnectionError)


def test_nota_da_falha_numa_lista_entra_na_mensagem():
    portal = _PortalComIndice(_itens_em_listas(10, em_b=5), teto=20)
    portal.falhar_na_lista = ("b", 2)
    portal.nota = "Os arquivos baixados ficaram em /tmp/x."

    with pytest.raises(ColetaParcialError, match=r"falhou \(ConnectionError\('portal caiu'\) Os arquivos baixados"):
        baixar_com_teto(portal.busca(), selecao_de_paginas([1, 2]), None, None, auto_chunk=True)


def test_laco_comum_recusa_na_pagina_1_de_uma_lista_sobe_como_veio():
    portal = _PortalComIndice(_itens_em_listas(10, em_b=5), teto=20)
    portal.recusar_lista = "b"

    with pytest.raises(_RecusaDoPortal):
        baixar_com_teto(portal.busca(), selecao_de_paginas([1]), None, None, auto_chunk=True)


def test_laco_comum_com_indice_no_teto_e_sem_lista_avisa_que_sai_vazio():
    portal = _PortalComIndice(_itens_em_listas(10, em_b=10), teto=6, pedidas=("a",))

    with pytest.warns(UserWarning, match="nenhum deles está nas listas pedidas, e o resultado sai vazio"):
        assert baixar_com_teto(portal.busca(), None, None, None, auto_chunk=False) == []

    assert portal.pedidos_de_lista == []


def test_indice_que_cabe_no_teto_vai_ao_laco_comum_e_guarda_as_listas_anteriores():
    """Com ``paginas=None``, a busca com índice só é dividida acima do teto; a que cabe vai ao laço comum."""
    portal = _PortalComIndice(_itens_em_listas(10, em_b=5), teto=20)
    portal.falhar_na_lista = ("b", 2)

    with pytest.raises(ColetaParcialError, match="página 2 da lista 'b' falhou") as erro:
        baixar_com_teto(portal.busca(), None, None, None, auto_chunk=True)

    assert list(erro.value.resultado["id"]) == [9, 8, 7, 6, 5, 4, 3]  # a lista "a" inteira e a página 1 da "b"
    assert portal.pedidos == [(None, None, 1)]


def test_laco_comum_sem_lista_acima_do_teto_nao_tem_teto_de_paginas():
    """O portal que lista a busca inteira ou nada: a lista que ele listou acima do teto sai inteira."""
    portal = _PortalComIndice(_itens_em_listas(10, em_b=5), teto=4)

    paginas = baixar_com_teto(
        replace(portal.busca(), lista_acima_do_teto=False), selecao_de_paginas(range(1, 4)), None, None, auto_chunk=True
    )

    assert sorted(_ids(paginas)) == list(range(10))


# ------------------------------------------------- retomada com a página 1 já baixada

def _na_pasta(pasta) -> Retomada:
    return Retomada(pasta, {"tribunal": "TJXX", "metodo": "cjsg", "busca": {}})


@pytest.mark.parametrize("auto_chunk", [True, False])
def test_retomada_com_a_primeira_ja_baixada_nao_a_pede_de_novo(tmp_path, auto_chunk):
    """Na divisão e no laço comum, a página 1 que o raspador já abriu vai para a pasta sem novo pedido."""
    esperado = _ids(_baixar(_Portal(_um_por_dia(25), teto=6), fim=HOJE))
    portal = _Portal(_um_por_dia(25), teto=6)
    primeira = portal.buscar(None, None, 1)
    retomada = _na_pasta(tmp_path)
    paginas = None if auto_chunk else selecao_de_paginas(range(1, 4))
    try:
        devolvidas = baixar_com_teto(
            _busca(portal), paginas, None, None, auto_chunk=auto_chunk, primeira=primeira, retomada=retomada
        )
    finally:
        retomada.fechar()

    assert devolvidas == []
    assert portal.pedidos.count((None, None, 1)) == 1
    ids = tabela_da_retomada(tmp_path, _busca(portal).parse, tribunal="TJXX", metodo="cjsg")["id"].tolist()
    assert ids == (esperado if auto_chunk else list(range(24, 18, -1)))


def _no_laco_com_teto(portal: _Portal, pasta, *, auto_chunk: bool) -> pd.DataFrame:
    """``baixar_com_teto`` da busca inteira com ``retomada``, e a leitura da pasta."""
    busca = _busca(portal)
    retomada = _na_pasta(pasta)
    try:
        assert baixar_com_teto(busca, None, None, None, auto_chunk=auto_chunk, retomada=retomada) == []
    finally:
        retomada.fechar()
    return tabela_da_retomada(pasta, busca.parse)


def _arquivos(pasta) -> list[str]:
    return sorted(str(arquivo.relative_to(pasta)) for arquivo in pasta.rglob("*.parquet"))


def test_busca_abaixo_do_teto_com_auto_chunk_vai_ao_laco_comum(tmp_path):
    """A página 1 decide também sem índice: a busca que cabe no teto faz os pedidos e grava a pasta do laço comum.

    Antes, com ``paginas=None`` e ``auto_chunk``, ela ia inteira à divisão, que a gravava por janela e fixava o
    fim da divisão no manifesto, e só o portal com índice decidia pela página 1.
    """
    com, sem = _Portal(_um_por_dia(5), teto=6), _Portal(_um_por_dia(5), teto=6)

    pd.testing.assert_frame_equal(
        _no_laco_com_teto(com, tmp_path / "com", auto_chunk=True),
        _no_laco_com_teto(sem, tmp_path / "sem", auto_chunk=False),
    )

    assert com.pedidos == sem.pedidos == [(None, None, 1), (None, None, 2), (None, None, 3)]
    assert _arquivos(tmp_path / "com") == _arquivos(tmp_path / "sem")
    manifesto = json.loads((tmp_path / "com" / "manifest.json").read_text(encoding="utf-8"))
    assert manifesto["divisao"] is None


def test_pasta_abaixo_do_teto_gravada_pela_divisao_segue_retomavel(tmp_path):
    """A pasta que a divisão gravou antes de a página 1 decidir (a busca que cabia no teto) termina pela divisão.

    Ela não tem caminho gravado, só o fim da divisão; a retomada pede a página 1, que conta a janela, como na
    divisão de antes, e as que faltam.
    """
    esperado = _ids(_baixar(_Portal(_um_por_dia(5), teto=6)))
    antigo = _Portal(_um_por_dia(5), teto=6)
    antigo.falhar_em = (None, None, 3)
    with pytest.raises(ColetaParcialError):
        _baixar_na_pasta(antigo, tmp_path)  # como gravava baixar_com_teto antes do fechamento da divisão
    manifesto = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifesto["divisao"] is not None
    assert not manifesto["caminhos"]

    portal = _Portal(_um_por_dia(5), teto=6)
    df = _no_laco_com_teto(portal, tmp_path, auto_chunk=True)

    assert df["id"].tolist() == esperado
    assert portal.pedidos == [(None, None, 1), (None, None, 3)]


def test_retomada_da_divisao_ja_partida_usa_a_primeira_sem_contar_de_novo(tmp_path):
    """Na retomada, o total da janela raiz vem da pasta; a primeira já baixada não é pedida nem anuncia a divisão."""
    _baixar_na_pasta(_Portal(_um_por_dia(25), teto=6), tmp_path)
    portal = _Portal(_um_por_dia(25), teto=6)
    retomada = _na_pasta(tmp_path)
    try:
        baixar_com_teto(
            _busca(portal), None, None, None, auto_chunk=True,
            primeira=portal.buscar(None, None, 1), retomada=retomada,
        )
    finally:
        retomada.fechar()

    assert portal.pedidos == [(None, None, 1)]  # só o da página já baixada


def test_busca_vazia_com_a_primeira_ja_baixada_vai_para_a_pasta(tmp_path):
    portal = _Portal([], teto=6)
    retomada = _na_pasta(tmp_path)
    try:
        baixar_com_teto(
            _busca(portal), selecao_de_paginas([1]), None, None, auto_chunk=False,
            primeira=portal.buscar(None, None, 1), retomada=retomada,
        )
    finally:
        retomada.fechar()

    assert portal.pedidos == [(None, None, 1)]
    assert list(tmp_path.rglob("*.parquet"))


# ------------------------------------------------- retomada com índice de listas

def _em_tres_listas(n: int) -> list[dict]:
    """``n`` itens, um por dia a partir de ``PISO``, em três listas: o terço mais recente na "a", depois "b" e "c"."""
    return [{**item, "lista": "abc"[2 - 3 * item["id"] // n]} for item in _um_por_dia(n)]


def _indice_na_pasta(portal: _PortalComIndice, pasta, paginas=None) -> pd.DataFrame:
    """``baixar_com_teto`` com ``retomada`` na busca com índice, e a leitura da pasta."""
    busca = portal.busca()
    retomada = _na_pasta(pasta)
    try:
        assert baixar_com_teto(busca, paginas, None, None, auto_chunk=True, retomada=retomada) == []
    finally:
        retomada.fechar()
    return tabela_da_retomada(pasta, busca.parse, tribunal="TJXX", metodo="cjsg")


@pytest.mark.parametrize(
    ("falha", "mensagem", "n_linhas"),
    [(("b", 2), r"mesma retomada=, para baixar só as que faltam\.$", 8), (("b", 1), "Parou na lista 'b'.$", 6)],
)
def test_laco_comum_com_indice_retoma_sem_repetir_pagina_nem_lista(tmp_path, falha, mensagem, n_linhas):
    """Interrompida na lista do meio, a retomada pula a lista completa e as páginas gravadas, e dá o mesmo resultado."""
    esperado = _ids(baixar_com_teto(_PortalComIndice(_em_tres_listas(18), teto=40, pedidas=tuple("abc")).busca(),
                                    None, None, None, auto_chunk=True))
    portal = _PortalComIndice(_em_tres_listas(18), teto=40, pedidas=tuple("abc"))
    portal.falhar_na_lista = falha

    with pytest.raises(ColetaParcialError, match=mensagem) as erro:
        _indice_na_pasta(portal, tmp_path)
    # A lista "a" inteira e, na falha da página 2, a página 1 da "b".
    assert erro.value.resultado["id"].tolist() == esperado[:n_linhas]
    assert isinstance(erro.value.__cause__, ConnectionError)
    antes = portal.pedidos_de_lista[:-1]

    portal = _PortalComIndice(_em_tres_listas(18), teto=40, pedidas=tuple("abc"))
    df = _indice_na_pasta(portal, tmp_path)

    assert df["id"].tolist() == esperado
    # Da lista "a", completa, nada; da "b", a página 1 para ler o total de agora, e as que faltavam.
    assert portal.pedidos_de_lista == [("b", 1), ("b", 2), ("b", 3), ("c", 1), ("c", 2), ("c", 3)]
    assert set(portal.pedidos_de_lista) & set(antes) == ({("b", 1)} if falha == ("b", 2) else set())


def test_laco_comum_com_indice_completo_so_pede_o_indice(tmp_path):
    portal = _PortalComIndice(_em_tres_listas(18), teto=40, pedidas=tuple("abc"))
    primeira = _indice_na_pasta(portal, tmp_path, selecao_de_paginas([1, 3]))
    portal = _PortalComIndice(_em_tres_listas(18), teto=40, pedidas=tuple("abc"))

    segunda = _indice_na_pasta(portal, tmp_path, selecao_de_paginas([1, 3]))

    assert portal.pedidos == [(None, None, 1)]
    assert portal.pedidos_de_lista == []
    pd.testing.assert_frame_equal(primeira, segunda)


def test_divisao_com_indice_retoma_sem_repetir_janela_nem_lista(tmp_path, recwarn):
    """Interrompida numa lista de uma janela do meio, a retomada não pede de novo janela, lista nem página completas."""
    esperado = _ids(baixar_com_teto(_PortalComIndice(_itens_em_listas(12, em_b=6), teto=6).busca(),
                                    None, None, None, auto_chunk=True))
    completo = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    assert _indice_na_pasta(completo, tmp_path / "completo")["id"].tolist() == esperado
    falha = [pedido for pedido in completo.pedidos_nas_janelas if pedido[3] == 2][1]
    portal = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    portal.falhar_na_janela = falha

    with pytest.raises(ColetaParcialError, match="Parou na janela") as erro:
        _indice_na_pasta(portal, tmp_path / "pasta")
    assert 0 < len(erro.value.resultado) < len(esperado)
    indices_antes, listas_antes = list(portal.pedidos), list(portal.pedidos_nas_janelas)
    avisos = len([aviso for aviso in recwarn.list if "será dividida" in str(aviso.message)])

    portal = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    df = _indice_na_pasta(portal, tmp_path / "pasta")

    assert df["id"].tolist() == esperado
    janela = (_data(falha[0]), _data(falha[1]), 1)
    # De novo, só o índice da janela interrompida e a página 1 da lista interrompida, para ler o total; nem o
    # índice da busca, que a pasta dividida não precisa para decidir, nem janela ou lista completa.
    assert set(portal.pedidos) & set(indices_antes) == {janela}
    assert set(portal.pedidos_nas_janelas) & set(listas_antes) == {(*falha[:3], 1)}
    assert portal.pedidos_nas_janelas[:2] == [(*falha[:3], 1), falha]
    assert len([aviso for aviso in recwarn.list if "será dividida" in str(aviso.message)]) == avisos


def test_divisao_com_indice_completa_nao_pede_nada(tmp_path):
    """A pasta dividida segue dividida sem a página 1 para decidir: a coleta completa volta sem requisição."""
    portal = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    primeira = _indice_na_pasta(portal, tmp_path)
    portal = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)

    segunda = _indice_na_pasta(portal, tmp_path)

    assert portal.pedidos == []
    assert portal.pedidos_de_lista == []
    pd.testing.assert_frame_equal(primeira, segunda)


def test_divisao_com_indice_retoma_em_outro_dia_nas_mesmas_janelas(tmp_path, mocker):
    completo = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    esperado = _indice_na_pasta(completo, tmp_path / "completo")["id"].tolist()
    janelas = {(inicio, fim) for inicio, fim, _ in completo.pedidos}
    portal = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    portal.falhar_na_janela = [pedido for pedido in completo.pedidos_nas_janelas if pedido[3] == 2][1]
    with pytest.raises(ColetaParcialError):
        _indice_na_pasta(portal, tmp_path / "pasta")

    mocker.patch("juscraper.utils.divisao_por_data.hoje", return_value=HOJE + timedelta(days=30))
    portal = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    df = _indice_na_pasta(portal, tmp_path / "pasta")

    # O fim fixado na primeira sessão, e não o hoje da retomada, fecha as janelas: as mesmas da coleta inteira.
    assert {(inicio, fim) for inicio, fim, _ in portal.pedidos} <= janelas
    assert df["id"].tolist() == esperado


def test_retomada_com_indice_da_o_mesmo_resultado_sem_retomada_com_repetidos_entre_janelas(tmp_path):
    """Os itens repetidos entre janelas saem como sem retomada (a lista devolve também o da véspera da janela)."""

    class _QueRepete(_PortalComIndice):
        def lista(self, janela, nome, pagina):
            resposta = super().lista(janela, nome, pagina)
            dia = _data(janela[0])
            if dia and any(item["data"] == dia for item in resposta["itens"]):
                vespera = [item for item in self.itens if item["data"] == dia - timedelta(days=1)]
                resposta["itens"].extend(dict(item) for item in vespera)
            return resposta

    esperado = _ids(baixar_com_teto(_QueRepete(_itens_em_listas(12, em_b=6), teto=6).busca(),
                                    None, None, None, auto_chunk=True))

    df = _indice_na_pasta(_QueRepete(_itens_em_listas(12, em_b=6), teto=6), tmp_path)

    assert len(esperado) == len(set(esperado)) == 12
    assert df["id"].tolist() == esperado


def test_laco_comum_com_indice_que_passa_do_teto_na_retomada_recomeca_dividida(tmp_path):
    """A busca que coube no teto e agora passa dele mudou de total: recomeça dividida, como a janela que passa do teto.

    As páginas do laço comum saem da leitura (os arquivos ficam): sem isso, a divisão as baixaria de novo,
    em outras partes, e a pasta juntaria as duas.
    """
    portal = _PortalComIndice(_em_tres_listas(18), teto=40, pedidas=tuple("abc"))
    portal.falhar_na_lista = ("b", 2)
    with pytest.raises(ColetaParcialError):
        _indice_na_pasta(portal, tmp_path)
    arquivos = sorted(tmp_path.rglob("*.parquet"))
    esperado = _ids(baixar_com_teto(_PortalComIndice(_em_tres_listas(18), teto=10, pedidas=tuple("abc")).busca(),
                                    None, None, None, auto_chunk=True))

    portal = _PortalComIndice(_em_tres_listas(18), teto=10, pedidas=tuple("abc"))
    df, avisos = _com_avisos(lambda: _indice_na_pasta(portal, tmp_path))

    passou = r"passou do teto .*As \d+ página\(s\) gravadas .*dividida por data"
    assert any(re.search(passou, aviso) for aviso in avisos)
    assert df["id"].tolist() == esperado
    assert arquivos
    assert all(arquivo.exists() for arquivo in arquivos)
    assert any(pedido[:2] != (None, None) for pedido in portal.pedidos_nas_janelas)  # dividida

    portal = _PortalComIndice(_em_tres_listas(18), teto=10, pedidas=tuple("abc"))
    pd.testing.assert_frame_equal(_indice_na_pasta(portal, tmp_path), df)
    assert portal.pedidos_de_lista == []  # completa: a terceira sessão segue dividida, sem baixar


def test_so_a_raiz_sem_caminho_com_o_fim_da_divisao_e_a_pasta_antiga(tmp_path):
    """O fim da divisão é um só na pasta: a parte de outra busca (o meio do TJPE) sem caminho não foi começada.

    Sem a restrição à raiz, o meio que cabe no teto ia à divisão só porque o outro meio tinha sido dividido.
    """
    retomada = _na_pasta(tmp_path)
    try:
        fisico, eletronico = retomada.parte("FISICO"), retomada.parte("ELETRONICO")
        assert fisico.manter_divisao(dividir=True)
        fisico.fixar_fim(HOJE.isoformat())

        assert eletronico.caminho is None
        assert not eletronico.manter_divisao(dividir=False)
        assert retomada.caminho == "divisao"  # a raiz sem caminho, com o fim fixado: a pasta antiga
    finally:
        retomada.fechar()


def test_laco_comum_sem_indice_que_passa_do_teto_na_retomada_recomeca_dividida(tmp_path):
    """Sem índice, a pasta do laço comum (a busca que cabia no teto) segue a mesma regra: a página 1 decide.

    Antes, a busca abaixo do teto ia à divisão, que seguia pelo total gravado e não via o teto cruzado.
    """
    portal = _Portal(_um_por_dia(5), teto=6)
    portal.falhar_em = (None, None, 3)
    with pytest.raises(ColetaParcialError):
        _no_laco_com_teto(portal, tmp_path, auto_chunk=True)
    esperado = _ids(_baixar(_Portal(_um_por_dia(25), teto=6)))

    df, avisos = _com_avisos(lambda: _no_laco_com_teto(_Portal(_um_por_dia(25), teto=6), tmp_path, auto_chunk=True))

    assert any(re.search(r"passou do teto .*As 2 página\(s\) gravadas .*dividida por data", aviso) for aviso in avisos)
    assert df["id"].tolist() == esperado


def test_divisao_com_indice_que_cabe_no_teto_na_retomada_segue_dividida(tmp_path):
    """A busca dividida que agora cabe no teto segue nas mesmas janelas, sem baixar de novo pelo laço comum."""
    esperado = _ids(baixar_com_teto(_PortalComIndice(_itens_em_listas(12, em_b=6), teto=6).busca(),
                                    None, None, None, auto_chunk=True))
    completo = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    _indice_na_pasta(completo, tmp_path / "completo")
    portal = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    portal.falhar_na_janela = [pedido for pedido in completo.pedidos_nas_janelas if pedido[3] == 2][1]
    with pytest.raises(ColetaParcialError):
        _indice_na_pasta(portal, tmp_path / "pasta")

    class _QueEncolheu(_PortalComIndice):
        def buscar(self, inicio, fim, pagina):
            resposta = super().buscar(inicio, fim, pagina)
            return {**resposta, "total": 5} if (inicio, fim) == (None, None) else resposta

    portal = _QueEncolheu(_itens_em_listas(12, em_b=6), teto=6)
    df = _indice_na_pasta(portal, tmp_path / "pasta")

    assert df["id"].tolist() == esperado
    janelas = {(inicio, fim) for inicio, fim, _ in completo.pedidos}
    assert {(inicio, fim) for inicio, fim, _ in portal.pedidos} <= janelas


def test_divisao_com_indice_retomada_mantem_os_itens_sem_chave(tmp_path):
    """O item sem chave de uma janela completa na pasta não tira das seguintes os seus iguais sem chave."""
    def itens() -> list[dict]:
        lista = _itens_em_listas(12, em_b=6)
        lista[0]["id"] = lista[-1]["id"] = None  # o mais recente e o mais antigo, em janelas diferentes
        return lista

    esperado = baixar_com_teto(_PortalComIndice(itens(), teto=6).busca(), None, None, None, auto_chunk=True)
    completo = _PortalComIndice(itens(), teto=6)
    _indice_na_pasta(completo, tmp_path / "completo")
    portal = _PortalComIndice(itens(), teto=6)
    portal.falhar_na_janela = [pedido for pedido in completo.pedidos_nas_janelas if pedido[3] == 2][1]
    with pytest.raises(ColetaParcialError):
        _indice_na_pasta(portal, tmp_path / "pasta")

    df = _indice_na_pasta(_PortalComIndice(itens(), teto=6), tmp_path / "pasta")

    assert len(df) == sum(len(pagina["itens"]) for pagina in esperado) == 12
    assert df["id"].isna().sum() == 2


def test_retomada_avisa_os_dias_acima_do_teto_num_aviso_so(tmp_path):
    portal = _Portal(_dias_cheios(3), teto=6)

    with pytest.warns(UserWarning, match="^TJXX: ") as avisos:
        df = _baixar_na_pasta(portal, tmp_path)

    dos_dias = [str(aviso.message) for aviso in avisos if "os resultados passam" in str(aviso.message)]
    assert len(dos_dias) == 1
    assert dos_dias[0].startswith("TJXX: em 3 dias, os resultados passam dos 6 primeiros")
    assert len(df) == 3 * 6


# ------------------------------------------- retomada: a janela incompleta é contada de novo

def _sem(itens: list[dict], *ids: int) -> list[dict]:
    return [item for item in itens if item["id"] not in ids]


def _pedidos_fora(pedidos, janela: tuple[date, date]) -> list:
    return [pedido for pedido in pedidos if pedido[:2] != janela]


def _com_avisos(baixar) -> tuple[pd.DataFrame, list[str]]:
    """O resultado de ``baixar()`` e os avisos dele; o da diferença entre a busca e as janelas também sai aqui."""
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        df = baixar()
    return df, [str(aviso.message) for aviso in avisos]


def test_janela_incompleta_que_encolheu_recomeca_com_aviso_e_da_a_coleta_de_agora(tmp_path):
    """O total da janela interrompida encolheu: a página gravada sai, e a janela é baixada de novo, sem prender a pasta.

    Sem a contagem de novo, a página 2 viria com um item, abaixo dos dois que o total gravado (4) pede, e a
    conferência pararia toda retomada ali.
    """
    portal = _Portal(_um_por_dia(25), teto=6)
    portal.falhar_em = _FALHA_NO_MEIO  # a janela de 12 a 15/01, com 4 itens: a página 1 fica gravada
    with pytest.raises(ColetaParcialError):
        _baixar_na_pasta(portal, tmp_path)
    antes = list(portal.pedidos[:-1])
    agora = _sem(_um_por_dia(25), 14)  # o item do dia 15/01 (o mais recente da janela) saiu do portal
    esperado = _ids(_baixar(_Portal(agora, teto=6), fim=HOJE))

    portal = _Portal(agora, teto=6)
    df, avisos = _com_avisos(lambda: _baixar_na_pasta(portal, tmp_path))

    assert any(re.search(r"de 2024-01-12 a 2024-01-15 mudou de 4 para 3 .*As 1 página\(s\)", aviso) for aviso in avisos)
    assert df["id"].tolist() == esperado
    janela = _FALHA_NO_MEIO[:2]
    assert portal.pedidos[:2] == [(*janela, 1), (*janela, 2)]  # a página 1 conta e é gravada de novo
    assert not set(_pedidos_fora(portal.pedidos, janela)) & set(antes)  # as janelas completas não voltam


def test_janela_incompleta_que_passou_do_teto_e_partida_sem_repetir_as_paginas_gravadas(tmp_path):
    portal = _Portal(_um_por_dia(25), teto=6)
    portal.falhar_em = _FALHA_NO_MEIO
    with pytest.raises(ColetaParcialError):
        _baixar_na_pasta(portal, tmp_path)
    novos = [{"id": 100 + dia, "data": date(2024, 1, 12 + dia)} for dia in range(4)]
    agora = [*novos, *_um_por_dia(25)]  # a janela de 12 a 15/01 passa de 4 para 8 itens, acima do teto (6)

    portal = _Portal(agora, teto=6)
    df, avisos = _com_avisos(lambda: _baixar_na_pasta(portal, tmp_path))

    assert any("mudou de 4 para 8" in aviso for aviso in avisos)
    assert sorted(df["id"]) == sorted(item["id"] for item in agora)  # cada item uma vez, inclusive os da página
    janela = _FALHA_NO_MEIO[:2]
    filhas = [
        (inicio, fim, pagina) for inicio, fim, pagina in portal.pedidos
        if inicio is not None and fim is not None and janela[0] <= inicio and fim <= janela[1]
    ]
    assert filhas[0] == (*janela, 1)
    assert all(pedido[:2] != janela for pedido in filhas[1:])  # partida: as filhas, e não a janela, são baixadas


def test_janela_incompleta_com_indice_que_mudou_recomeca_todas_as_listas_dela(tmp_path):
    """No portal com índice, as páginas da janela ficam nas partes das listas: todas saem quando o total muda."""
    completo = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    _indice_na_pasta(completo, tmp_path / "completo")
    falha = [pedido for pedido in completo.pedidos_nas_janelas if pedido[3] == 2][1]
    portal = _PortalComIndice(_itens_em_listas(12, em_b=6), teto=6)
    portal.falhar_na_janela = falha
    with pytest.raises(ColetaParcialError):
        _indice_na_pasta(portal, tmp_path / "pasta")
    inicio, fim = _data(falha[0]), _data(falha[1])
    assert inicio is not None
    assert fim is not None
    gravado = next(
        item["id"] for item in _itens_em_listas(12, em_b=6)
        if item["lista"] == falha[2] and inicio <= item["data"] <= fim
    )
    agora = _sem(_itens_em_listas(12, em_b=6), gravado)  # o item da página 1 gravada saiu do portal
    esperado = _ids(baixar_com_teto(_PortalComIndice(agora, teto=6).busca(), None, None, None, auto_chunk=True))

    df, avisos = _com_avisos(lambda: _indice_na_pasta(_PortalComIndice(agora, teto=6), tmp_path / "pasta"))

    assert any("de 2024-01-01 a 2024-01-05 mudou de 5 para 4" in aviso for aviso in avisos)
    assert df["id"].tolist() == esperado
    assert gravado not in df["id"].tolist()


class _PortalComListasVazias(_PortalComIndice):
    """O índice oferece todas as listas, também a que não tem item na janela (total 0)."""

    def listas_da_janela(self, pagina: dict) -> list:
        janela = pagina["janela"]
        return [ListaDoIndice(nome, functools.partial(self.lista, janela, nome)) for nome in self.pedidas]


def _interrompida_na_lista(portal: _PortalComIndice, pasta, lista: str) -> tuple[date, date]:
    """Interrompe a coleta na página 2 da primeira ``lista`` que a tem; devolve a janela dela."""
    completo = type(portal)(list(portal.itens), teto=portal.teto, pedidas=portal.pedidas)
    _indice_na_pasta(completo, pasta.parent / f"{pasta.name}-completo")
    falha = next(pedido for pedido in completo.pedidos_nas_janelas if pedido[2:] == (lista, 2))
    portal.falhar_na_janela = falha
    with pytest.raises(ColetaParcialError):
        _indice_na_pasta(portal, pasta)
    inicio, fim = _data(falha[0]), _data(falha[1])
    assert inicio is not None
    assert fim is not None
    return inicio, fim


def test_lista_de_total_zero_da_janela_que_recomeca_e_contada_de_novo(tmp_path):
    """A lista que não tinha item (total 0, completa) pode ter agora: a janela que recomeça a conta de novo."""
    # Tudo na lista "a"; a "b", oferecida vazia antes dela, fica gravada com total 0 antes da interrupção.
    itens, ordem = _itens_em_listas(12, em_b=0), ("b", "a")
    inicio, fim = _interrompida_na_lista(_PortalComListasVazias(itens, 6, ordem), tmp_path / "pasta", "a")
    novo = {"id": 99, "data": fim, "lista": "b"}  # a "b" ganha um item na janela interrompida
    agora = [novo, *itens]
    esperado = _ids(baixar_com_teto(_PortalComListasVazias(agora, 6, ordem).busca(), None, None, None, auto_chunk=True))

    df, avisos = _com_avisos(lambda: _indice_na_pasta(_PortalComListasVazias(agora, 6, ordem), tmp_path / "pasta"))

    assert any(f"de {inicio} a {fim} mudou de" in aviso for aviso in avisos)
    assert 99 in df["id"].tolist()
    assert df["id"].tolist() == esperado


def test_lista_incompleta_cujo_total_mudou_recomeca_com_aviso(tmp_path):
    """O total da janela não mudou, mas o da lista interrompida sim: as páginas gravadas dela saem."""
    itens = _itens_em_listas(12, em_b=6)
    inicio, fim = _interrompida_na_lista(_PortalComIndice(itens, teto=6), tmp_path / "pasta", "a")
    movido = next(item for item in itens if item["lista"] == "a" and inicio <= item["data"] <= fim)
    agora = [{**item, "lista": "b"} if item is movido else item for item in itens]  # o item da página 1 muda de lista
    esperado = _ids(baixar_com_teto(_PortalComIndice(agora, teto=6).busca(), None, None, None, auto_chunk=True))

    df, avisos = _com_avisos(lambda: _indice_na_pasta(_PortalComIndice(agora, teto=6), tmp_path / "pasta"))

    assert any(f"da lista a da janela de {inicio} a {fim} mudou de" in aviso for aviso in avisos)
    assert df["id"].tolist() == esperado
