"""Peças do motor usadas pelos raspadores de unidade ``item``.

``coletar_linhas_por_item`` (o item que vira várias linhas), o motivo que a
pasta guarda (o da tabela do item), a junção de itens com coluna nula, as
consultas de peças lidas da tabela do ``cpopg`` e o item com várias tabelas
(as quatro do ``cpopg`` do TJSP).
"""

from __future__ import annotations

import functools
from typing import Any

import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_RESPOSTA_INESPERADA,
    consultar_em_lote,
)
from juscraper.core.lote import LinhasDoItem, coletar_linhas_por_item
from juscraper.core.pecas import consultas_da_tabela
from juscraper.schemas import RetomadaMixin
from juscraper.utils.pagination import baixar_com_retomada, tabela_da_retomada, tabelas_da_retomada
from juscraper.utils.pagination import retomada as retomada_mod
from juscraper.utils.pagination.retomada import INDICE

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
    lida = tabela_da_retomada(str(pasta), lambda _: pd.DataFrame(), tribunal="TESTE", metodo="cpopg")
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
    lida = tabela_da_retomada(str(pasta), lambda _: pd.DataFrame(), tribunal="TESTE", metodo="baixar")
    assert [c if isinstance(c, int) else None for c in lida["codigo"]] == codigos


# --- Item com várias tabelas (o ``cpopg`` do TJSP) ----------------------------------------------


def _tabelas_da_pasta(pasta: str) -> dict[str, pd.DataFrame]:
    """Cada tabela da pasta por nome (``tabelas_da_retomada``), como o ``cpopg_parse`` do TJSP."""
    vazias = {nome: functools.partial(pd.DataFrame, columns=vazia.columns) for nome, vazia in _vazias().items()}
    return tabelas_da_retomada(pasta, vazias, tribunal="TESTE", metodo="cpopg")


def _vazias(_brutos: object = None) -> dict[str, pd.DataFrame]:
    return {
        "basicos": pd.DataFrame(columns=["processo", "motivo_falha"]),
        "partes": pd.DataFrame(columns=["processo", "nome"]),
    }


def _tabelas_do_item(processo: str, consulta: LinhasDoItem) -> dict[str, pd.DataFrame]:
    """``basicos`` com o motivo do item e uma linha de ``partes`` por letra do nome do processo lido.

    O processo que começa com ``!`` sai ``resposta_inesperada`` em ``basicos``, o arquivo que o parse recusa.
    """
    motivo = MOTIVO_RESPOSTA_INESPERADA if processo.startswith("!") else consulta.motivo
    if motivo is not None:
        return {**_vazias(), "basicos": pd.DataFrame([{"processo": processo, "motivo_falha": motivo}])}
    return {
        "basicos": pd.DataFrame([{"processo": processo, "motivo_falha": None}]),
        "partes": pd.DataFrame([{"processo": processo, "nome": letra} for letra in processo]),
    }


def _coletar_tabelas(processos: list[str], falhar: tuple[str, ...], pasta) -> tuple[str, list[str]]:
    inp = _Lote(processos=processos, retomada=pasta)
    pedidos: list[str] = []

    def consultar(processo: str) -> LinhasDoItem:
        pedidos.append(processo)
        return LinhasDoItem(None, MOTIVO_CONEXAO if processo in falhar else None)

    coletada = baixar_com_retomada(
        inp, tribunal="TESTE", metodo="cpopg", unidade="item",
        baixar=lambda retomada: consultar_em_lote(
            processos, consultar, _falha, sleep_time=0, retomada=retomada, tabela_do_item=_tabelas_do_item,
        ),
    )
    return str(coletada), pedidos


def test_item_com_varias_tabelas_grava_cada_uma_e_a_pasta_as_le_por_nome(tmp_path):
    """Cada tabela num arquivo; a leitura junta cada uma na ordem dos itens, e a principal dá o motivo."""
    pasta, pedidos = _coletar_tabelas(["ab", "c", "de"], ("c",), tmp_path / "r")
    lidas = _tabelas_da_pasta(pasta)

    assert pedidos == ["ab", "c", "de"]
    assert list(lidas) == ["basicos", "partes"]
    assert lidas["basicos"]["processo"].tolist() == ["ab", "c", "de"]
    assert _motivos(lidas["basicos"]) == [None, MOTIVO_CONEXAO, None]
    assert lidas["partes"]["nome"].tolist() == ["a", "b", "d", "e"]
    # A pasta sem as tabelas por nome lê a principal, como a coleta parcial.
    principal = tabela_da_retomada(pasta, lambda _: _vazias()["basicos"], tribunal="TESTE", metodo="cpopg")
    assert principal["processo"].tolist() == ["ab", "c", "de"]

    _pasta, pedidos = _coletar_tabelas(["ab", "c", "de"], (), tmp_path / "r")
    assert pedidos == ["c"]
    assert _tabelas_da_pasta(pasta)["partes"]["nome"].tolist() == ["a", "b", "c", "d", "e"]


def test_item_com_uma_tabela_faltando_na_pasta_e_pedido_de_novo(tmp_path):
    """A queda entre os arquivos de um item deixa a linha do índice sem a tabela, e o item volta a ser pedido."""
    pasta, _ = _coletar_tabelas(["ab", "c"], (), tmp_path / "r")
    partes = sorted((tmp_path / "r").rglob("*.partes.parquet"))
    assert len(partes) == 2
    partes[1].unlink()

    _pasta, pedidos = _coletar_tabelas(["ab", "c"], (), tmp_path / "r")
    assert pedidos == ["c"]
    assert _tabelas_da_pasta(pasta)["partes"]["nome"].tolist() == ["a", "b", "c"]


def test_tabela_que_nao_e_a_principal_danificada_recusa_a_pasta(tmp_path):
    """O tamanho e o sha256 de cada tabela vão para a linha do item, e a abertura confere todas."""
    _coletar_tabelas(["ab", "c"], (), tmp_path / "r")
    partes = sorted((tmp_path / "r").rglob("*.partes.parquet"))[0]
    conteudo = bytearray(partes.read_bytes())
    conteudo[len(conteudo) // 2] ^= 0xFF
    partes.write_bytes(bytes(conteudo))

    with pytest.raises(PastaRecusadaError, match=rf"{partes.name} \(o conteúdo não confere com o sha256 gravado\)"):
        _coletar_tabelas(["ab", "c"], (), tmp_path / "r")


def test_pasta_vazia_le_as_tabelas_vazias_de_cada_nome(tmp_path):
    pasta, _ = _coletar_tabelas([], (), tmp_path / "r")
    lidas = _tabelas_da_pasta(pasta)
    assert {nome: list(tabela.columns) for nome, tabela in lidas.items()} == {
        "basicos": ["processo", "motivo_falha"], "partes": ["processo", "nome"],
    }


def test_item_com_varias_tabelas_guarda_o_motivo_da_principal(tmp_path):
    """O motivo que o parse dá à tabela principal (``basicos``) vale, e o item volta a ser pedido."""
    _coletar_tabelas(["ab", "!x"], (), tmp_path / "r")
    _pasta, pedidos = _coletar_tabelas(["ab", "!x"], (), tmp_path / "r")
    assert pedidos == ["!x"]


def test_indice_vai_ao_disco_a_cada_item_e_o_fsync_so_no_fechamento(tmp_path, monkeypatch):
    """Cada linha do ``indice.jsonl`` sai do processo na hora (``flush``); o ``fsync`` é um só, ao fechar a pasta.

    Antes, o índice era aberto, sincronizado e fechado a cada item, um
    ``fsync`` por linha, e o Parquet do item nem passava por ``fsync``.
    """
    pasta = tmp_path / "r"
    sincronizados: list[int] = []
    monkeypatch.setattr(retomada_mod.os, "fsync", sincronizados.append)
    linhas_vistas: list[int] = []

    class _FonteQueLeOIndice(_Fonte):
        def __call__(self, processo: str) -> LinhasDoItem:
            indice = pasta / INDICE
            linhas_vistas.append(len(indice.read_text(encoding="utf-8").splitlines()) if indice.exists() else 0)
            return super().__call__(processo)

    _coletar(["a", "b", "c"], _FonteQueLeOIndice(), pasta)

    assert linhas_vistas == [0, 1, 2]  # a linha do item anterior já está no arquivo
    assert len(sincronizados) == 1


def _fsync_que_falha(_fd: int) -> None:
    raise OSError(5, "Input/output error")


def test_erro_de_disco_ao_fechar_nao_esconde_a_coleta_parcial(tmp_path, monkeypatch):
    """O ``fsync`` do índice que falha no fechamento vira nota do ``ColetaParcialError``, que segue subindo."""
    monkeypatch.setattr(retomada_mod.os, "fsync", _fsync_que_falha)

    class _FonteQueCai(_Fonte):
        def __call__(self, processo: str) -> LinhasDoItem:
            if processo == "b":
                raise RuntimeError("queda")
            return super().__call__(processo)

    with pytest.raises(ColetaParcialError) as erro:
        _coletar(["a", "b"], _FonteQueCai(), tmp_path / "r")

    assert erro.value.resultado["processo"].tolist() == ["a", "a"]
    assert any("não foi levado ao disco" in nota for nota in erro.value.__notes__)


def test_erro_de_disco_ao_fechar_a_coleta_completa_sobe(tmp_path, monkeypatch):
    """Sem erro subindo, a falha do ``fsync`` no fechamento sobe: o índice pode não estar no disco."""
    monkeypatch.setattr(retomada_mod.os, "fsync", _fsync_que_falha)
    with pytest.raises(OSError, match="Input/output error"):
        _coletar(["a"], _Fonte(), tmp_path / "r")
