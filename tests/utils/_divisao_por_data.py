"""O que outros testes usam de ``test_divisao_por_data.py``, fora dele para não os acoplar."""

from __future__ import annotations

import functools
from dataclasses import replace
from datetime import date, timedelta

import pandas as pd
import pytest

from juscraper.utils.divisao_por_data import BuscaComTeto, JanelaDaColeta, ListaDoIndice, ListasDaJanela
from juscraper.utils.pagination import Retomada, tabela_da_retomada
from tests._helpers import com_nota

HOJE = date(2024, 12, 31)

PISO = date(2024, 1, 1)

POR_PAGINA = 2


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

    def _na_janela(self, janela: tuple[str | None, str | None], lista: str | None = None) -> list[dict]:
        inicio, fim = _data(janela[0]), _data(janela[1])
        return [
            item
            for item in self.itens
            if (lista is None or item["lista"] == lista)
            and (
                janela == (None, None)
                or (item["data"] is not None and (inicio or date.min) <= item["data"] <= (fim or date.max))
            )
        ]

    def buscar(self, inicio: str | None, fim: str | None, pagina: int) -> dict:
        janela = (_data(inicio), _data(fim))
        self.pedidos.append((*janela, pagina))
        if (*janela, pagina) == self.falhar_em:
            raise com_nota(ConnectionError("portal caiu"), self.nota)
        assert pagina * POR_PAGINA <= self.teto or pagina == 1, "pedido além do teto do portal"
        na_janela = self._na_janela((None, None) if self.ignora_datas else (inicio, fim))
        corte = (pagina - 1) * POR_PAGINA
        total = len(na_janela) if self.teto_da_contagem is None else min(len(na_janela), self.teto_da_contagem)
        return {"total": total, "itens": na_janela[corte : corte + POR_PAGINA]}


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


def _um_por_dia(n: int) -> list[dict]:
    """``n`` itens, um por dia a partir de ``PISO``, na ordem do mais recente para o mais antigo."""
    return [{"id": i, "data": PISO + timedelta(days=i)} for i in reversed(range(n))]


@pytest.fixture(autouse=True)
def _hoje(mocker):
    mocker.patch("juscraper.utils.divisao_por_data.hoje", return_value=HOJE)


# A página 2 de uma janela do meio da coleta de ``_um_por_dia(25)``: as mais recentes já vieram, e a 1 dela também.
_FALHA_NO_MEIO = (date(2024, 1, 12), date(2024, 1, 15), 2)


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
        return {"total": len(selecionados), "itens": selecionados[corte : corte + POR_PAGINA]}

    def listas_da_janela(self, pagina: dict, _janela: JanelaDaColeta[dict]) -> ListasDaJanela[dict]:
        janela = pagina["janela"]
        return ListasDaJanela(
            [
                ListaDoIndice(nome, functools.partial(self.lista, janela, nome))
                for nome in self.pedidas
                if self._na_janela(janela, nome)
            ]
        )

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


def _na_pasta(pasta, busca, baixar) -> pd.DataFrame:
    retomada = Retomada(pasta, {"tribunal": "TJXX", "metodo": "cjsg", "busca": {}})
    try:
        assert baixar(retomada=retomada) == []
    finally:
        retomada.fechar()
    return tabela_da_retomada(pasta, busca.parse, tribunal="TJXX", metodo="cjsg")
