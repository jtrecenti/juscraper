"""Peças do motor usadas pelos raspadores de unidade ``item``.

``coletar_linhas_por_item`` (o item que vira várias linhas), o motivo que a
pasta guarda (o da tabela do item), a junção de itens com coluna nula e as
consultas de peças lidas da tabela do ``cpopg``.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_RESPOSTA_INESPERADA,
    consultar_em_lote,
)
from juscraper.core.lote import LinhasDoItem, coletar_linhas_por_item
from juscraper.core.pecas import consultas_da_tabela
from juscraper.schemas import RetomadaMixin
from juscraper.utils.pagination import baixar_com_retomada, tabela_da_retomada

MOTIVO_CONEXAO = "conexao"


class _Lote(RetomadaMixin):
    processos: list[str]


def _motivos(tabela: pd.DataFrame) -> list[str | None]:
    return [m if isinstance(m, str) else None for m in tabela["motivo_falha"]]


class _Fonte:
    """Cada processo vira duas linhas; a consulta dos de ``falhar`` falha com ``conexao``, sem linhas."""

    def __init__(self, falhar: tuple[str, ...] = ()) -> None:
        self.falhar = set(falhar)
        self.pedidos: list[str] = []

    def __call__(self, processo: str) -> LinhasDoItem:
        self.pedidos.append(processo)
        if processo in self.falhar:
            return LinhasDoItem(None, MOTIVO_CONEXAO)
        return LinhasDoItem([{"processo": processo, "doc": i} for i in range(2)], None)


def _tabela(linhas: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(linhas, columns=["processo", "doc", "motivo_falha"])


def _coletar(processos: list[str], fonte: _Fonte, pasta=None) -> pd.DataFrame:
    return coletar_linhas_por_item(
        processos, fonte, _tabela, sleep_time=0,
        sem_consulta=lambda processo, motivo: [{"processo": processo, "doc": None, "motivo_falha": motivo}],
        inp=_Lote(processos=processos, retomada=pasta), tribunal="TESTE", metodo="documentos",
    )


def test_coletar_linhas_com_e_sem_pasta_da_a_mesma_tabela(tmp_path):
    sem_pasta = _coletar(["a", "b"], _Fonte())
    com_pasta = _coletar(["a", "b"], _Fonte(), tmp_path / "r")
    assert sem_pasta["processo"].tolist() == ["a", "a", "b", "b"]
    pd.testing.assert_frame_equal(com_pasta, sem_pasta, check_dtype=False)


def test_item_que_falhou_fica_com_a_linha_de_falha_e_e_pedido_de_novo(tmp_path):
    pasta = tmp_path / "r"
    primeira = _coletar(["a", "b"], _Fonte(falhar=("b",)), pasta)
    assert primeira["processo"].tolist() == ["a", "a", "b"]
    assert _motivos(primeira) == [None, None, MOTIVO_CONEXAO]

    fonte = _Fonte()
    segunda = _coletar(["a", "b"], fonte, pasta)
    assert fonte.pedidos == ["b"]
    assert segunda["processo"].tolist() == ["a", "a", "b", "b"]


def _sem_linhas(_processo: str) -> LinhasDoItem:
    return LinhasDoItem(None, None)


def _falha(motivo: str | None) -> LinhasDoItem:
    return LinhasDoItem(None, motivo)


def test_o_motivo_gravado_e_o_da_tabela_do_item(tmp_path):
    """A consulta sem motivo cujo parse marcou ``resposta_inesperada`` volta a ser pedida."""
    inp = _Lote(processos=["a", "b"], retomada=tmp_path / "r")
    pedidos: list[str] = []

    def consultar(processo: str) -> LinhasDoItem:
        pedidos.append(processo)
        return LinhasDoItem(None, None)

    def baixar(retomada):
        return consultar_em_lote(
            inp.processos, consultar, _falha, sleep_time=0,
            retomada=retomada,
            tabela_do_item=lambda p, _c: pd.DataFrame(
                [{"processo": p, "motivo_falha": MOTIVO_RESPOSTA_INESPERADA if p == "b" else None}]
            ),
        )

    for _ in range(2):
        baixar_com_retomada(inp, tribunal="TESTE", metodo="cpopg", unidade="item", baixar=baixar)
    assert pedidos == ["a", "b", "b"]


def test_tabela_sem_motivo_nao_apaga_o_da_consulta(tmp_path):
    """O parse acrescenta motivo, não apaga: a consulta que falhou volta a ser pedida, mesmo com a tabela sem motivo."""
    inp = _Lote(processos=["a", "b"], retomada=tmp_path / "r")
    pedidos: list[str] = []

    def consultar(processo: str) -> LinhasDoItem:
        pedidos.append(processo)
        return LinhasDoItem(None, MOTIVO_CONEXAO if processo == "b" else None)

    def baixar(retomada):
        return consultar_em_lote(
            inp.processos, consultar, _falha, sleep_time=0, retomada=retomada,
            tabela_do_item=lambda p, _c: pd.DataFrame([{"processo": p, "motivo_falha": None}]),
        )

    for _ in range(2):
        baixar_com_retomada(inp, tribunal="TESTE", metodo="cpopg", unidade="item", baixar=baixar)
    assert pedidos == ["a", "b", "b"]


def test_itens_com_coluna_nula_e_com_texto_se_juntam(tmp_path):
    """O item sem falha grava ``motivo_falha`` nula (tipo ``null`` no Arrow); o seguinte, texto."""
    inp = _Lote(processos=["a", "b"], retomada=tmp_path / "r")
    pasta = baixar_com_retomada(
        inp, tribunal="TESTE", metodo="cpopg", unidade="item",
        baixar=lambda retomada: consultar_em_lote(
            inp.processos, _sem_linhas, _falha, sleep_time=0, retomada=retomada,
            tabela_do_item=lambda p, _c: pd.DataFrame(
                [{"processo": p, "motivo_falha": MOTIVO_CONEXAO if p == "b" else None}]
            ),
        ),
    )
    lida = tabela_da_retomada(str(pasta), lambda _: pd.DataFrame())
    assert lida["processo"].tolist() == ["a", "b"]
    assert _motivos(lida) == [None, MOTIVO_CONEXAO]


def test_consultas_da_tabela_contam_as_pecas_encerradas_so_no_motivo_que_encerra():
    falhas_bloqueio = [{"motivo_falha": MOTIVO_CONEXAO}, {"motivo_falha": MOTIVO_BLOQUEIO_ANTI_BOT}]
    falhas_inesperada = [{"motivo_falha": MOTIVO_RESPOSTA_INESPERADA}]
    consultas = consultas_da_tabela(
        [MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_RESPOSTA_INESPERADA, float("nan")],
        [falhas_bloqueio, falhas_inesperada, None],
    )
    assert [(c.motivo, c.encerradas, len(c.pecas_falhas)) for c in consultas] == [
        (MOTIVO_BLOQUEIO_ANTI_BOT, 1, 2),
        (MOTIVO_RESPOSTA_INESPERADA, 0, 1),
        (None, 0, 0),
    ]


def test_codigo_inteiro_com_item_nulo_volta_inteiro(tmp_path):
    """O item sem código (``null`` no Arrow) não se junta ao de código inteiro: a coluna volta sem ``float``."""
    codigos = [123, None, 456]
    inp = _Lote(processos=["a", "b", "c"], retomada=tmp_path / "r")
    pasta = baixar_com_retomada(
        inp, tribunal="TESTE", metodo="baixar", unidade="item",
        baixar=lambda retomada: consultar_em_lote(
            inp.processos, _sem_linhas, _falha, sleep_time=0, retomada=retomada,
            tabela_do_item=lambda p, _c: pd.DataFrame([{"codigo": codigos["abc".index(p)]}]),
        ),
    )
    lida = tabela_da_retomada(str(pasta), lambda _: pd.DataFrame())
    assert [c if isinstance(c, int) else None for c in lida["codigo"]] == codigos
