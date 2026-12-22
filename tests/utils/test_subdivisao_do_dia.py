"""Testes do dia que sozinho passa do teto, baixado em listas de outros filtros (``BuscaComTeto.listas_da_janela``)."""
from __future__ import annotations

import functools
from dataclasses import replace
from datetime import date, timedelta

import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError
from juscraper.utils.busca_com_teto import ForaDasListas, JanelaDaColeta, ListasDaJanela
from juscraper.utils.divisao_por_data import (
    BuscaComTeto,
    ListaDoIndice,
    OpcoesDaColeta,
    baixar_com_teto,
    baixar_dividindo_por_data,
)
from juscraper.utils.pagination import Retomada, tabela_da_retomada
from tests._helpers import relogio_do_intervalo

HOJE = date(2024, 12, 31)
PISO = date(2024, 1, 1)
CHEIO = PISO + timedelta(days=40)
POR_PAGINA = 2
TETO = 6

# O aviso da primeira divisão tem teste próprio em ``test_divisao_por_data.py``.
pytestmark = pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning")


@pytest.fixture(autouse=True)
def _hoje(mocker):
    mocker.patch("juscraper.utils.divisao_por_data.hoje", return_value=HOJE)


class _Portal:
    """Portal que filtra por data e por ``grupo``, com o total inteiro; a página além do teto não é pedida."""

    def __init__(self, itens: list[dict]):
        self.itens = itens
        self.pedidos: list[tuple] = []
        self.falhar_em: tuple | None = None
        self.subdivisoes = 0
        #: O que a subdivisão diz ter ficado fora das listas, e o prefixo do nome delas.
        self.fora: list[ForaDasListas] = []
        self.nome = "grupo"

    def _servir(self, chave: tuple, filtro, pagina: int) -> dict:
        self.pedidos.append((*chave, pagina))
        if (*chave, pagina) == self.falhar_em:
            raise ConnectionError("portal caiu")
        assert pagina * POR_PAGINA <= TETO or pagina == 1, "pedido além do teto do portal"
        achados = [item for item in self.itens if filtro(item)]
        corte = (pagina - 1) * POR_PAGINA
        return {"total": len(achados), "itens": achados[corte:corte + POR_PAGINA]}

    def buscar(self, inicio: str | None, fim: str | None, pagina: int) -> dict:
        de, ate = date.fromisoformat(inicio or "0001-01-01"), date.fromisoformat(fim or "9999-12-31")
        return self._servir((inicio, fim), lambda item: de <= item["data"] <= ate, pagina)

    def do_grupo(self, dia: date, grupo: str, pagina: int) -> dict:
        return self._servir((dia, grupo), lambda item: item["data"] == dia and grupo in item["grupos"], pagina)

    def subdividir(self, primeira: dict, janela: JanelaDaColeta[dict]) -> ListasDaJanela[dict] | None:
        """Um grupo por lista; o grupo "c" é contado pelo ``pedir`` da coleta antes de virar lista."""
        if janela.dia is None:
            return None
        dia = janela.dia
        self.subdivisoes += 1
        assert primeira["total"] > TETO
        janela.pedir(functools.partial(self.do_grupo, dia, "c"), 1)
        grupos = sorted({grupo for item in self.itens if item["data"] == dia for grupo in item["grupos"]})
        listas = [
            ListaDoIndice(f"{self.nome}={grupo}", functools.partial(self.do_grupo, dia, grupo)) for grupo in grupos
        ]
        return ListasDaJanela(listas, self.fora)

    def busca(self, *, sleep_time: float = 0.0, subdividir: bool = True) -> BuscaComTeto[dict]:
        return BuscaComTeto(
            tribunal="TJXX",
            rotulo="data_julgamento",
            teto=TETO,
            por_pagina=POR_PAGINA,
            piso=PISO,
            buscar=self.buscar,
            contar_resultados=lambda pagina: pagina.get("total"),
            itens=lambda pagina: pagina.get("itens"),
            chave=lambda item: item["id"],
            parse=lambda paginas: pd.DataFrame([item for pagina in paginas for item in pagina["itens"]]),
            sleep_time=sleep_time,
            listas_da_janela=self.subdividir if subdividir else None,
        )


def _itens(grupos_do_dia: dict[str, int]) -> list[dict]:
    """``grupos_do_dia`` itens em ``CHEIO`` por grupo, e um item por dia nos 4 primeiros dias."""
    no_dia = [
        {"id": f"{grupo}{i}", "data": CHEIO, "grupos": [grupo]}
        for grupo, n in grupos_do_dia.items() for i in range(n)
    ]
    return no_dia + [{"id": i, "data": PISO + timedelta(days=i), "grupos": ["x"]} for i in reversed(range(4))]


def _ids(paginas: list[dict]) -> list:
    return [item["id"] for pagina in paginas for item in pagina["itens"]]


def test_dia_acima_do_teto_vem_inteiro_pelas_listas_sem_aviso_de_dia_cortado(recwarn):
    portal = _Portal(_itens({"a": 4, "b": 5, "c": 1}))

    paginas = baixar_dividindo_por_data(portal.busca(), None, None)

    assert sorted(map(str, _ids(paginas))) == sorted(map(str, [*(item["id"] for item in portal.itens)]))
    assert portal.subdivisoes == 1
    assert not [aviso for aviso in recwarn.list if "contagem" in str(aviso.message) or "passam" in str(aviso.message)]
    # As páginas do dia inteiro só a 1, para contá-lo; as listas, cada uma até o fim.
    assert [pedido for pedido in portal.pedidos if pedido[:2] == (CHEIO.isoformat(), CHEIO.isoformat())] == [
        (CHEIO.isoformat(), CHEIO.isoformat(), 1)
    ]


def test_lista_que_ainda_passa_do_teto_vai_para_o_aviso_com_o_nome():
    portal = _Portal(_itens({"a": 9, "b": 2}))

    with pytest.warns(UserWarning, match=rf"em 1 dia, .*: {CHEIO}, na lista 'grupo=a' \(9\)\. .*de fora 3 ") as avisos:
        paginas = baixar_dividindo_por_data(portal.busca(), None, None)

    assert len([aviso for aviso in avisos if "passam" in str(aviso.message)]) == 1
    assert len([i for i in _ids(paginas) if str(i).startswith("a")]) == TETO
    assert {f"b{i}" for i in range(2)} <= set(_ids(paginas))


def test_sem_subdivisao_o_dia_inteiro_e_cortado():
    portal = _Portal(_itens({"a": 4, "b": 5}))

    with pytest.warns(UserWarning, match=rf"em 1 dia, .*: {CHEIO} \(9\)\."):
        baixar_dividindo_por_data(portal.busca(subdividir=False), None, None)

    assert portal.subdivisoes == 0


def test_item_em_duas_listas_do_dia_sai_uma_vez():
    itens = _itens({"a": 4, "b": 4})
    itens[0]["grupos"] = ["a", "b"]  # o item "a0" está nas duas listas
    portal = _Portal(itens)

    ids = _ids(baixar_dividindo_por_data(portal.busca(), None, None))

    assert ids.count("a0") == 1
    assert len(ids) == len(itens)


def test_busca_de_um_dia_so_acima_do_teto_tambem_e_subdividida():
    portal = _Portal(_itens({"a": 4, "b": 5}))

    paginas = baixar_dividindo_por_data(portal.busca(), CHEIO.isoformat(), CHEIO.isoformat())

    assert len(_ids(paginas)) == 9


def test_pausa_antes_de_cada_pedido_da_subdivisao(mocker):
    """O ``pedir`` que a subdivisão recebe faz a pausa da coleta, como os pedidos das listas."""
    pausas = relogio_do_intervalo(mocker)
    portal = _Portal(_itens({"a": 4, "b": 5, "c": 1}))

    baixar_dividindo_por_data(portal.busca(sleep_time=1.0), None, None)

    assert len(pausas) == len(portal.pedidos) - 1


def _na_pasta(pasta, portal: _Portal) -> pd.DataFrame:
    retomada = Retomada(pasta, {"tribunal": "TJXX", "metodo": "cjsg", "busca": {}})
    busca = portal.busca()
    try:
        assert baixar_dividindo_por_data(busca, None, None, retomada=retomada) == []
    finally:
        retomada.fechar()
    return tabela_da_retomada(pasta, busca.parse, tribunal="TJXX", metodo="cjsg")


def test_retomada_pula_o_dia_subdividido_completo_e_repete_o_aviso_da_lista_cortada(tmp_path):
    itens = _itens({"a": 9, "b": 2})
    with pytest.warns(UserWarning, match="na lista 'grupo=a'"):
        primeira = _na_pasta(tmp_path, _Portal(itens))

    portal = _Portal(itens)
    with pytest.warns(UserWarning, match=r"na lista 'grupo=a' \(9\)"):
        segunda = _na_pasta(tmp_path, portal)

    assert sorted(map(str, segunda["id"])) == sorted(map(str, primeira["id"]))
    assert portal.subdivisoes == 0
    assert all(pedido[0] != CHEIO for pedido in portal.pedidos)


def test_retomada_do_dia_subdividido_interrompido_pede_so_as_listas_que_faltam(tmp_path):
    itens = _itens({"a": 4, "b": 5})
    portal = _Portal(itens)
    portal.falhar_em = (CHEIO, "b", 2)
    with pytest.raises(ColetaParcialError):
        _na_pasta(tmp_path, portal)

    portal = _Portal(itens)
    df = _na_pasta(tmp_path, portal)

    assert sorted(map(str, df["id"])) == sorted(str(item["id"]) for item in itens)
    # A lista "a" completa não é pedida; a "b", interrompida, é contada de novo na página 1 e segue da 2.
    assert [pedido for pedido in portal.pedidos if pedido[1] in {"a", "b"}] == [
        (CHEIO, "b", 1), (CHEIO, "b", 2), (CHEIO, "b", 3)
    ]


def test_o_que_fica_fora_das_listas_vai_para_o_aviso_do_fim_e_volta_na_retomada(tmp_path):
    """O que nenhuma lista alcança não para a coleta: vai para um aviso no fim, que a retomada repete."""
    itens = _itens({"a": 4, "b": 5})
    portal = _Portal(itens)
    portal.fora = [ForaDasListas("grupo=z", 3), ForaDasListas("grupo=y", None)]
    fim = rf"TJXX: pelo menos 3 resultados não foram baixados .*: {CHEIO} em 'grupo=y' \(número desconhecido\), "
    fim += rf"{CHEIO} em 'grupo=z' \(3\)\."
    with pytest.warns(UserWarning, match=fim):
        primeira = _na_pasta(tmp_path, portal)

    portal = _Portal(itens)
    with pytest.warns(UserWarning, match=fim):
        segunda = _na_pasta(tmp_path, portal)

    assert portal.subdivisoes == 0
    assert sorted(map(str, segunda["id"])) == sorted(map(str, primeira["id"])) == sorted(str(i["id"]) for i in itens)


def test_retomada_descarta_as_listas_que_a_nova_subdivisao_nao_traz(tmp_path):
    """Se a subdivisão muda entre as sessões, as páginas das listas antigas saem da pasta: repetiriam as novas."""
    itens = _itens({"a": 4, "b": 5})
    portal = _Portal(itens)
    portal.falhar_em = (CHEIO, "b", 2)
    with pytest.raises(ColetaParcialError):
        _na_pasta(tmp_path, portal)

    portal = _Portal(itens)
    portal.nome = "outro"
    df = _na_pasta(tmp_path, portal)

    assert sorted(map(str, df["id"])) == sorted(str(item["id"]) for item in itens)


def test_laco_comum_com_retomada_que_cai_na_pagina_1_aberta_para_o_gancho_guarda_o_que_veio(tmp_path):
    """A falha na página 1 aberta para o gancho de listas, com páginas gravadas, vira ``ColetaParcialError``.

    Sem divisão, essa página é aberta antes do laço comum, e a falha nela tem de sair como a do próprio laço.
    """
    itens = _itens({"a": 2})
    busca = _Portal(itens).busca()
    pasta = tmp_path / "coleta"

    def baixar(portal: _Portal) -> None:
        retomada = Retomada(pasta, {"tribunal": "TJXX", "metodo": "cjsg", "busca": {}})
        try:
            baixar_com_teto(
                replace(busca, buscar=portal.buscar), None, None, None,
                OpcoesDaColeta(auto_chunk=False, retomada=retomada),
            )
        finally:
            retomada.fechar()

    portal = _Portal(itens)
    portal.falhar_em = (None, None, 2)
    with pytest.raises(ColetaParcialError):
        baixar(portal)

    portal = _Portal(itens)
    portal.falhar_em = (None, None, 1)
    with pytest.raises(ColetaParcialError) as erro:
        baixar(portal)
    assert isinstance(erro.value.__cause__, ConnectionError)
    assert len(erro.value.resultado) == POR_PAGINA
