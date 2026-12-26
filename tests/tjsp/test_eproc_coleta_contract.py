"""Coleta do eproc do TJSP em pedaços de até 100 decisões (``courts/tjsp/eproc/coleta.py``).

O portal é simulado por :class:`PortalFalso`, que responde a cada pedido com o
total, as facetas e as 100 primeiras decisões de uma lista. A leitura do HTML
real é conferida em ``test_eproc_contract.py``; aqui se confere a árvore:
dias inteiros aproveitados, partição por data e por faceta, lotes, pedaço cortado, faceta que não soma,
faceta que não fecha e soma que muda durante a coleta.
"""
from __future__ import annotations

import contextlib
import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import pytest

from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjsp.eproc import coleta as modulo
from juscraper.courts.tjsp.eproc.busca import BuscaNoEproc, FiltroDeFacetas
from juscraper.courts.tjsp.eproc.coleta import ColetaNoEproc, Pedaco, agrupar, dias_inteiros, partir_resto
from juscraper.courts.tjsp.eproc.parse import CAMPOS_DA_DIVISAO, PaginaDoEproc, PaginaDoEprocInesperadaError, ler_tabela
from juscraper.utils.facetas import FacetaQueNaoFechaError
from juscraper.utils.pagination import Retomada, tabela_da_retomada

DIA = date(2026, 12, 1)


def _decisoes(n: int, dia: date = DIA, inicio: int = 0, **campos: str | None) -> list[dict]:
    """``n`` decisões do dia, com os valores de faceta dados (os demais, ``"x"``)."""
    base = dict.fromkeys(CAMPOS_DA_DIVISAO, "x") | campos
    return [{"id": f"d{inicio + i}", "dia": dia, **base} for i in range(n)]


def _dia(texto: str) -> date:
    dia, mes, ano = texto.split("/")
    return date(int(ano), int(mes), int(dia))


@dataclass
class PortalFalso:
    """A busca do eproc sobre ``decisoes``: o total, as facetas e as 100 mais recentes do filtro.

    ``fora_de_ordem`` devolve as decisões na ordem da lista, como um portal que deixasse de as ordenar por data.

    A faceta do campo filtrado ignora o próprio filtro, como no portal.
    ``ignorar_filtro`` devolve a busca sem os filtros de faceta;
    ``novas`` entram depois do primeiro pedido; ``repetir_id`` repete a
    primeira decisão de cada resposta no lugar da última, e ``repetir_no_pedido``,
    só na resposta desse pedido (contado a partir de 1).
    """

    decisoes: list[dict]
    ignorar_filtro: bool = False
    novas: list[dict] = field(default_factory=list)
    repetir_id: bool = False
    repetir_no_pedido: int | None = None
    fora_de_ordem: bool = False
    pedidos: list[dict[str, list[str]]] = field(default_factory=list)

    def pedir(self, corpo: list[tuple[str, str]]) -> bytes:
        campos: dict[str, list[str]] = {}
        for nome, valor in corpo:
            campos.setdefault(nome, []).append(valor)
        self.pedidos.append(campos)
        if len(self.pedidos) == 2:
            self.decisoes = self.decisoes + self.novas
        return json.dumps(campos).encode()

    def ler(self, bruto: bytes, **_: object) -> PaginaDoEproc:
        campos = json.loads(bruto)
        inicio, fim = (_dia(campos[nome][0]) for nome in ("dtDecisaoInicio", "dtDecisaoFim"))
        filtros = {} if self.ignorar_filtro else {
            nome.removeprefix("ckbFiltro").removesuffix("[]"): set(valores)
            for nome, valores in campos.items() if nome.startswith("ckbFiltro")
        }

        def achadas(sem: str | None = None) -> list[dict]:
            return [
                d for d in self.decisoes
                if inicio <= d["dia"] <= fim and all(d[c] in v for c, v in filtros.items() if c != sem)
            ]

        facetas = {
            campo: dict(Counter(d[campo] for d in achadas(sem=campo) if d[campo] is not None))
            for campo in CAMPOS_DA_DIVISAO
        }
        todas = achadas()
        if not self.fora_de_ordem:
            todas.sort(key=lambda d: d["dia"], reverse=True)
        primeiras = todas[:100]
        linhas = [
            {"id_jurisprudencia": d["id"], "processo": d["id"], "data_julgamento": f"{d['dia']:%d/%m/%Y}"}
            for d in primeiras
        ]
        repetir = self.repetir_id or len(self.pedidos) == self.repetir_no_pedido
        if repetir and len(linhas) > 1:
            linhas[-1] = linhas[0]
        return PaginaDoEproc(len(todas), linhas, {c: v for c, v in facetas.items() if v})

    def periodos_pedidos(self) -> list[tuple[int, int]]:
        """O primeiro e o último dia do mês de cada pedido."""
        return [(_dia(p["dtDecisaoInicio"][0]).day, _dia(p["dtDecisaoFim"][0]).day) for p in self.pedidos]

    def filtros_pedidos(self, campo: str) -> list[list[str]]:
        return [p[f"ckbFiltro{campo}[]"] for p in self.pedidos if f"ckbFiltro{campo}[]" in p]


@pytest.fixture
def coletar(monkeypatch):
    def rodar(
        portal: PortalFalso, inicio: date = DIA, fim: date = DIA, filtro: FiltroDeFacetas | None = None,
        onde: Retomada | Path | None = None,
    ) -> list[dict]:
        """A coleta em memória; ``onde`` é a retomada ou a pasta das respostas do ``*_download``."""
        retomada, pasta_bruta = (onde, None) if isinstance(onde, Retomada) else (None, onde)
        monkeypatch.setattr(modulo, "ler_pagina", portal.ler)
        coleta = ColetaNoEproc(
            portal.pedir, BuscaNoEproc(("3",), filtro=filtro or FiltroDeFacetas()), inicio, fim, pasta_bruta
        )
        return coleta.coletar(retomada, ler_tabela)

    return rodar


def _ids(linhas: list[dict]) -> set[str]:
    return {linha["id_jurisprudencia"] for linha in linhas}


def test_agrupar_junta_os_valores_em_lotes_de_ate_100_e_isola_o_grande():
    lotes = agrupar({"a": 120, "b": 60, "c": 30, "d": 20, "e": 10, "vazio": 0})
    assert lotes == [(("a",), 120), (("b", "c", "e"), 100), (("d",), 20)]


def test_agrupar_e_estavel_com_contagens_iguais():
    assert agrupar({"b": 50, "a": 50, "c": 50}) == [(("a", "b"), 100), (("c",), 50)]


def test_busca_ate_100_e_um_pedido_so(coletar):
    portal = PortalFalso(_decisoes(80))
    linhas = coletar(portal)
    assert len(portal.pedidos) == 1
    assert len(_ids(linhas)) == 80


def test_varios_dias_partem_por_data_ate_cada_dia_caber(coletar):
    decisoes = [d for i in range(4) for d in _decisoes(90, DIA + timedelta(days=i), inicio=100 * i)]
    portal = PortalFalso(decisoes)
    linhas = coletar(portal, DIA, DIA + timedelta(days=3))
    assert _ids(linhas) == {d["id"] for d in decisoes}
    assert not any(nome.startswith("ckbFiltro") for pedido in portal.pedidos for nome in pedido)


def _por_dia(*volumes: int) -> list[dict]:
    """Decisões em dias seguidos a partir de :data:`DIA`, tantas quantas em ``volumes``."""
    return [d for i, n in enumerate(volumes) for d in _decisoes(n, DIA + timedelta(days=i), inicio=1000 * i)]


def test_resposta_acima_de_100_aproveita_os_dias_inteiros(coletar):
    # A resposta traz os dias 5 a 2 inteiros (80) e 20 das 40 do dia 1: só o dia 1 é pedido de novo.
    decisoes = _por_dia(40, 20, 20, 20, 20)
    portal = PortalFalso(decisoes)
    linhas = coletar(portal, DIA, DIA + timedelta(days=4))
    assert portal.periodos_pedidos() == [(1, 5), (1, 1)]
    assert len(linhas) == 120
    assert _ids(linhas) == {d["id"] for d in decisoes}


def test_dias_inteiros_em_sequencia(coletar):
    decisoes = _por_dia(*[30] * 10)
    portal = PortalFalso(decisoes)
    linhas = coletar(portal, DIA, DIA + timedelta(days=9))
    assert portal.periodos_pedidos() == [(1, 10), (1, 7), (1, 4), (1, 1)]
    assert len(linhas) == 300
    assert _ids(linhas) == {d["id"] for d in decisoes}


def test_ultimo_dia_que_enche_a_resposta_parte_por_data(coletar):
    decisoes = _por_dia(10, 10, 100)
    portal = PortalFalso(decisoes)
    linhas = coletar(portal, DIA, DIA + timedelta(days=2))
    assert portal.periodos_pedidos() == [(1, 3), (1, 2), (3, 3)]
    assert _ids(linhas) == {d["id"] for d in decisoes}


def test_portal_fora_de_ordem_nao_aproveita_a_resposta(coletar):
    decisoes = _por_dia(40, 40, 40)
    portal = PortalFalso(decisoes, fora_de_ordem=True)
    linhas = coletar(portal, DIA, DIA + timedelta(days=2))
    assert portal.periodos_pedidos() == [(1, 3), (1, 2), (3, 3)]
    assert _ids(linhas) == {d["id"] for d in decisoes}


@pytest.mark.parametrize("defeito", ["sem data", "data fora do pedaço", "decisão repetida", "resposta incompleta"])
def test_resposta_estranha_nao_e_aproveitada(defeito):
    linhas: list[dict[str, str | None]] = [
        {"id_jurisprudencia": f"d{i}", "data_julgamento": "02/12/2026" if i < 60 else "01/12/2026"} for i in range(100)
    ]
    pedaco = Pedaco(DIA, DIA + timedelta(days=1))
    inteiros = dias_inteiros(pedaco, PaginaDoEproc(150, linhas))
    assert inteiros is not None
    assert (inteiros.pedaco, inteiros.pagina.total, inteiros.fim_do_resto) == (Pedaco(pedaco.fim, pedaco.fim), 60, DIA)
    if defeito == "sem data":
        linhas[99] = {**linhas[99], "data_julgamento": None}
    elif defeito == "data fora do pedaço":
        linhas[0] = {**linhas[0], "data_julgamento": "03/12/2026"}
    elif defeito == "decisão repetida":
        linhas[99] = linhas[98]
    else:
        linhas.pop()
    assert dias_inteiros(pedaco, PaginaDoEproc(150, linhas)) is None


@pytest.mark.parametrize(("total", "partes"), [(1, 1), (1000, 1), (1001, 2), (50_000, 8)])
def test_resto_grande_se_corta_em_ate_oito(total, partes):
    resto = partir_resto(DIA, DIA + timedelta(days=30), total)
    assert len(resto) == partes
    assert (resto[0].inicio, resto[-1].fim) == (DIA, DIA + timedelta(days=30))
    assert partir_resto(DIA, DIA, total) == [Pedaco(DIA, DIA)]


@contextlib.contextmanager
def _pasta(caminho: Path) -> Iterator[Retomada]:
    pasta = Retomada(caminho, {"tribunal": "TJSP", "metodo": "teste", "busca": {}})
    try:
        yield pasta
    finally:
        pasta.fechar()


def test_retomada_guarda_os_dias_inteiros_antes_de_pedir_o_resto(coletar, tmp_path):
    # O resto falha na primeira sessão (ID repetido): a segunda pede só ele.
    decisoes = _por_dia(40, 40, 40)
    primeira = PortalFalso(decisoes, repetir_no_pedido=2)
    with _pasta(tmp_path) as pasta, pytest.raises(PaginaDoEprocInesperadaError):
        coletar(primeira, DIA, DIA + timedelta(days=2), onde=pasta)
    segunda = PortalFalso(decisoes)
    with _pasta(tmp_path) as pasta:
        coletar(segunda, DIA, DIA + timedelta(days=2), onde=pasta)
    linhas = tabela_da_retomada(str(tmp_path), ler_tabela, tribunal="TJSP", metodo="teste")
    assert primeira.periodos_pedidos() == [(1, 3), (1, 1)]
    assert segunda.periodos_pedidos() == [(1, 1)]
    assert sorted(linhas["id_jurisprudencia"]) == sorted(d["id"] for d in decisoes)


def test_download_grava_a_resposta_dos_dias_inteiros_como_folha(coletar, tmp_path):
    portal = PortalFalso(_por_dia(40, 40, 40))
    assert coletar(portal, DIA, DIA + timedelta(days=2), onde=tmp_path) == []
    assert portal.periodos_pedidos() == [(1, 3), (1, 1)]
    assert len(list(tmp_path.glob("*.html"))) == 2


def test_dia_acima_de_100_parte_pelo_orgao_em_lotes(coletar):
    decisoes = (
        _decisoes(70, des_orgao="A") + _decisoes(30, inicio=70, des_orgao="B")
        + _decisoes(25, inicio=100, des_orgao="C")
    )
    portal = PortalFalso(decisoes)
    linhas = coletar(portal)
    assert _ids(linhas) == {d["id"] for d in decisoes}
    assert portal.filtros_pedidos("des_orgao") == [["A", "B"], ["C"]]


def test_orgao_acima_de_100_parte_pelo_campo_seguinte(coletar):
    decisoes = (
        _decisoes(90, des_orgao="A", classe_processo_facet="RI")
        + _decisoes(60, inicio=90, des_orgao="A", classe_processo_facet="ED")
        + _decisoes(20, inicio=150, des_orgao="B")
    )
    portal = PortalFalso(decisoes)
    linhas = coletar(portal)
    assert _ids(linhas) == {d["id"] for d in decisoes}
    assert ["RI"] in portal.filtros_pedidos("classe_processo_facet")
    assert ["ED"] in portal.filtros_pedidos("classe_processo_facet")


def test_filtro_pedido_vai_em_todos_os_pedacos_e_o_campo_dele_tambem_parte(coletar):
    # O dia 1 tem 80 decisões de S e 70 de T, no mesmo órgão e classe: só o assunto parte. O de U fica fora.
    # O dia 2 vem inteiro na primeira resposta.
    decisoes = (
        _decisoes(80, assunto_principal="S") + _decisoes(70, inicio=80, assunto_principal="T")
        + _decisoes(60, inicio=150, assunto_principal="U")
        + _decisoes(40, DIA + timedelta(days=1), inicio=210, assunto_principal="S")
        + _decisoes(90, DIA + timedelta(days=1), inicio=250, assunto_principal="U")
    )
    portal = PortalFalso(decisoes)
    linhas = coletar(portal, DIA, DIA + timedelta(days=1), FiltroDeFacetas({"assunto_principal": ("S", "T")}))
    assert _ids(linhas) == {d["id"] for d in decisoes if d["assunto_principal"] != "U"}
    assert portal.filtros_pedidos("assunto_principal") == [["S", "T"], ["S", "T"], ["S"], ["T"]]
    assert len(portal.pedidos) == 4


def test_filtro_pedido_se_combina_com_o_campo_que_parte(coletar):
    decisoes = (
        _decisoes(70, des_orgao="A", assunto_principal="S")
        + _decisoes(60, inicio=70, des_orgao="B", assunto_principal="S")
        + _decisoes(50, inicio=130, des_orgao="A", assunto_principal="U")
    )
    portal = PortalFalso(decisoes)
    linhas = coletar(portal, filtro=FiltroDeFacetas({"assunto_principal": ("S",)}))
    assert len(_ids(linhas)) == 130
    assert portal.filtros_pedidos("des_orgao") == [["A"], ["B"]]
    assert portal.filtros_pedidos("assunto_principal") == [["S"]] * 3


def test_faceta_que_nao_soma_o_total_e_pulada(coletar):
    # Dez decisões sem órgão: a faceta do órgão soma 140, e não 150; a divisão vai pela classe.
    decisoes = (
        _decisoes(70, des_orgao="A", classe_processo_facet="RI")
        + _decisoes(70, inicio=70, des_orgao="B", classe_processo_facet="ED")
        + _decisoes(10, inicio=140, des_orgao=None, classe_processo_facet="ED")
    )
    portal = PortalFalso(decisoes)
    linhas = coletar(portal)
    assert _ids(linhas) == {d["id"] for d in decisoes}
    assert portal.filtros_pedidos("des_orgao") == []
    assert sorted(portal.filtros_pedidos("classe_processo_facet")) == [["ED"], ["RI"]]


def test_pedaco_que_nao_se_parte_traz_as_100_primeiras_com_aviso(coletar):
    portal = PortalFalso(_decisoes(150))
    with pytest.warns(UserWarning, match=r"1 pedaço\(s\) passam de 100 decisões") as avisos:
        linhas = coletar(portal)
    assert len(linhas) == 100
    assert "o pedaço de 01/12/2026 (150 decisões)" in str(avisos[0].message)


def test_faceta_que_nao_fecha_levanta(coletar):
    # O portal ignora o filtro: o lote do órgão A, contado com 70, traz as 140 do dia.
    decisoes = _decisoes(70, des_orgao="A") + _decisoes(70, inicio=70, des_orgao="B")
    with pytest.raises(FacetaQueNaoFechaError, match="a faceta contou 70 decisões"):
        coletar(PortalFalso(decisoes, ignorar_filtro=True))


def test_soma_que_muda_durante_a_coleta_avisa(coletar):
    decisoes = _decisoes(90) + _decisoes(90, DIA + timedelta(days=1), inicio=90)
    portal = PortalFalso(decisoes, novas=_decisoes(5, inicio=500))
    with pytest.warns(UserWarning, match=r"a soma das partes não fecha com o total em 1 pedaço"):
        linhas = coletar(portal, DIA, DIA + timedelta(days=1))
    assert len(linhas) == 185


def test_id_repetido_na_folha_levanta(coletar):
    with pytest.raises(PaginaDoEprocInesperadaError, match=r"trouxe 80 \(79 distintas\)"):
        coletar(PortalFalso(_decisoes(80), repetir_id=True))


def test_falha_depois_de_uma_folha_entrega_o_parcial(coletar):
    # O segundo dia vem inteiro na primeira resposta; na do primeiro, o portal repete um ID.
    decisoes = _decisoes(90) + _decisoes(90, DIA + timedelta(days=1), inicio=90)
    portal = PortalFalso(decisoes, repetir_no_pedido=2)
    with pytest.raises(ColetaParcialError) as erro:
        coletar(portal, DIA, DIA + timedelta(days=1))
    assert len(erro.value.resultado) == 90


def test_coleta_parcial_avisa_o_pedaco_cortado_antes_da_falha(coletar):
    # O primeiro dia não se parte (150, sem faceta com dois valores); no segundo, o portal repete um ID.
    decisoes = _decisoes(150) + _decisoes(100, DIA + timedelta(days=1), inicio=150)
    portal = PortalFalso(decisoes, repetir_no_pedido=3)
    with pytest.warns(UserWarning, match=r"1 pedaço\(s\) passam de 100"), pytest.raises(ColetaParcialError):
        coletar(portal, DIA, DIA + timedelta(days=1))
