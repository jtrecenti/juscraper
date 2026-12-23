"""Peças do motor usadas pelos raspadores de unidade ``item``.

``coletar_linhas_por_item`` (o item que vira várias linhas), o motivo que a
pasta guarda (o da tabela do item), a junção de itens com coluna nula, as
consultas de peças lidas da tabela do ``cpopg`` e o item com várias tabelas
(as quatro do ``cpopg`` do TJSP).
"""

from __future__ import annotations

import contextlib
import functools
import sqlite3
from typing import Any

import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.failures import MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_RESPOSTA_INESPERADA, notas_do_erro
from juscraper.core.pecas import consultas_da_tabela, sem_o_processo
from juscraper.schemas import RetomadaMixin
from juscraper.utils.consulta_em_lote import LoteDeItens, consultar_em_lote
from juscraper.utils.lote import ColetaPorItem, LinhasDoItem, coletar_linhas_por_item
from juscraper.utils.pagination import Chamada, baixar_com_retomada, tabela_da_retomada, tabelas_da_retomada
from juscraper.utils.pagination.pasta import BANCO
from juscraper.utils.pagination.retomada import OpcoesDaPasta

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
            return LinhasDoItem([{"processo": processo, "doc": None, "motivo_falha": MOTIVO_CONEXAO}], MOTIVO_CONEXAO)
        return LinhasDoItem([{"processo": processo, "doc": i} for i in range(2)], None)


def _tabela(linhas: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(linhas, columns=["processo", "doc", "motivo_falha"])


def _coletar(processos: list[str], fonte: _Fonte, pasta=None) -> pd.DataFrame:
    coleta = ColetaPorItem(
        LoteDeItens(
            fonte,
            lambda processo, motivo: LinhasDoItem(
                [{"processo": processo, "doc": None, "motivo_falha": motivo}], motivo
            ),
            sleep_time=0,
        ),
        _tabela,
        chamada=Chamada("TESTE", "documentos"),
    )
    return coletar_linhas_por_item(processos, coleta, inp=_Lote(processos=processos, retomada=pasta))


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


_COM_DADOS: list[dict[str, Any]] = [{"processo": "a", "doc": i, "motivo_falha": None} for i in range(2)]
# O documento 1 falhou por motivo passageiro: o item tem dados, e a retomada o pede de novo.
_COM_DADOS_E_PASSAGEIRA: list[dict[str, Any]] = [
    _COM_DADOS[0],
    {"processo": "a", "doc": None, "motivo_falha": MOTIVO_CONEXAO},
]
_SEM_DADOS = [{"processo": "a", "doc": None, "motivo_falha": MOTIVO_CONEXAO}]
_NAO_ACHADO = [{"processo": "a", "doc": None, "motivo_falha": None}]


def _sem_dados(tabela) -> bool:
    return bool(tabela["doc"].isna().all())


def _coletar_em_sequencia(
    pasta, respostas: list[list[dict[str, Any]]], *, sem_dados: bool = True, refazer: bool = False
) -> tuple[pd.DataFrame, list[str]]:
    """Coleta o processo ``"a"``, que devolve a próxima das ``respostas`` a cada pedido; a pasta lida e os pedidos."""
    pedidos: list[str] = []

    def consultar(processo: str) -> LinhasDoItem:
        pedidos.append(processo)
        linhas = respostas.pop(0)
        return LinhasDoItem(linhas, None)

    coleta = ColetaPorItem(
        LoteDeItens(
            consultar,
            lambda processo, motivo: LinhasDoItem(
                [{"processo": processo, "doc": None, "motivo_falha": motivo}], motivo
            ),
            sleep_time=0,
            sem_dados=_sem_dados if sem_dados else None,
            refazer=(lambda _retomada, _posicao: True) if refazer else None,
        ),
        _tabela,
        chamada=Chamada("TESTE", "documentos"),
    )
    return coletar_linhas_por_item(["a"], coleta, inp=_Lote(processos=["a"], retomada=pasta)), pedidos


def test_consulta_refeita_sem_dados_mantem_o_item_gravado_com_dados(tmp_path):
    """O item gravado com dados e motivo passageiro, refeito sem dados, fica como estava, com aviso.

    Antes, a linha de falha da consulta refeita substituía os dados gravados.
    """
    pasta = tmp_path / "r"
    gravada, _ = _coletar_em_sequencia(pasta, [_COM_DADOS_E_PASSAGEIRA])

    with pytest.warns(UserWarning, match=r"consulta refeita voltou sem os dados de 1 item\(ns\).*a: conexao"):
        mantida, pedidos = _coletar_em_sequencia(pasta, [_SEM_DADOS])
    assert pedidos == ["a"]
    pd.testing.assert_frame_equal(mantida, gravada)

    with pytest.warns(UserWarning, match="a: não achado"):
        mantida, _ = _coletar_em_sequencia(pasta, [_NAO_ACHADO])
    pd.testing.assert_frame_equal(mantida, gravada)

    recuperada, pedidos = _coletar_em_sequencia(pasta, [_COM_DADOS])
    assert pedidos == ["a"]
    assert recuperada["doc"].tolist() == [0, 1]


def test_consulta_refeita_sem_dados_substitui_o_item_gravado_sem_dados(tmp_path):
    """O item que falhou sem dados e depois não é achado fica não achado: a pasta não guarda o motivo antigo."""
    pasta = tmp_path / "r"
    _coletar_em_sequencia(pasta, [_SEM_DADOS])

    nao_achado, pedidos = _coletar_em_sequencia(pasta, [_NAO_ACHADO])
    assert pedidos == ["a"]
    assert _motivos(nao_achado) == [None]

    _, pedidos = _coletar_em_sequencia(pasta, [])
    assert pedidos == []


def test_pasta_sem_a_marca_de_dados_mantem_so_o_item_gravado_sem_falha(tmp_path):
    """Na pasta gravada sem ``sem_dados`` (a de antes da marca), só o item sem falha que ``refazer`` refaz é mantido."""
    passageira = tmp_path / "passageira"
    _coletar_em_sequencia(passageira, [_COM_DADOS_E_PASSAGEIRA], sem_dados=False)
    substituida, _ = _coletar_em_sequencia(passageira, [_SEM_DADOS])
    assert _motivos(substituida) == [MOTIVO_CONEXAO]

    sem_falha = tmp_path / "sem_falha"
    gravada, _ = _coletar_em_sequencia(sem_falha, [_COM_DADOS], sem_dados=False)
    with pytest.warns(UserWarning, match="a: conexao"):
        mantida, pedidos = _coletar_em_sequencia(sem_falha, [_SEM_DADOS], refazer=True)
    assert pedidos == ["a"]
    pd.testing.assert_frame_equal(mantida, gravada)


def test_lote_parado_leva_os_itens_mantidos_numa_nota_do_erro(tmp_path):
    """O lote que para em erro não emite o aviso, que tornado erro tomaria o lugar dele: o erro leva uma nota."""
    pasta = tmp_path / "r"
    processos = ["a", "b", "c"]
    respostas = {"a": [_COM_DADOS_E_PASSAGEIRA, _SEM_DADOS], "b": [_SEM_DADOS], "c": [_SEM_DADOS]}

    def consultar(processo: str) -> LinhasDoItem:
        if processo == "b" and not respostas["b"]:
            bloqueio = MOTIVO_BLOQUEIO_ANTI_BOT
            return LinhasDoItem([{"processo": "b", "doc": None, "motivo_falha": bloqueio}], bloqueio)
        return LinhasDoItem([{**linha, "processo": processo} for linha in respostas[processo].pop(0)], None)

    coleta = ColetaPorItem(
        LoteDeItens(
            consultar,
            lambda processo, motivo: LinhasDoItem(
                [{"processo": processo, "doc": None, "motivo_falha": motivo}], motivo
            ),
            sleep_time=0,
            sem_dados=_sem_dados,
        ),
        _tabela,
        chamada=Chamada("TESTE", "documentos"),
    )
    coletar_linhas_por_item(processos, coleta, inp=_Lote(processos=processos, retomada=pasta))

    with pytest.raises(ColetaParcialError) as erro:
        coletar_linhas_por_item(processos, coleta, inp=_Lote(processos=processos, retomada=pasta))
    assert any("a: conexao" in nota for nota in notas_do_erro(erro.value))


@pytest.mark.parametrize(
    ("linha", "esperado"),
    [
        ({"id_cnj": "1", "classe": None, "pecas": [], "pecas_falhas": [], "motivo_falha": "conexao"}, True),
        ({"id_cnj": "1", "classe": None, "data": pd.NaT, "motivo_falha": "resposta_inesperada"}, True),
        ({"id_cnj": "1", "classe": "Apelação", "pecas": [], "motivo_falha": None}, False),
        ({"id_cnj": "1", "classe": None, "pecas": ["/p/1.pdf"], "motivo_falha": "resposta_inesperada"}, False),
    ],
)
def test_sem_o_processo_le_a_linha_e_nao_a_consulta(linha, esperado):
    """A linha do parse recusado (só ``id_cnj`` e o motivo) é sem o processo, como a da consulta que falhou."""
    assert sem_o_processo(pd.DataFrame([linha])) is esperado


def _sem_linhas(_processo: str) -> LinhasDoItem:
    return LinhasDoItem([], None)


def _falha(_processo: str, motivo: str | None) -> LinhasDoItem:
    return LinhasDoItem([], motivo)


def test_o_motivo_gravado_e_o_da_tabela_do_item(tmp_path):
    """A consulta sem motivo cujo parse marcou ``resposta_inesperada`` volta a ser pedida."""
    inp = _Lote(processos=["a", "b"], retomada=tmp_path / "r")
    pedidos: list[str] = []

    def consultar(processo: str) -> LinhasDoItem:
        pedidos.append(processo)
        return LinhasDoItem([], None)

    def baixar(retomada):
        return consultar_em_lote(
            inp.processos,
            LoteDeItens(
                consultar,
                _falha,
                sleep_time=0,
                tabela_do_item=lambda p, _c: pd.DataFrame(
                    [{"processo": p, "motivo_falha": MOTIVO_RESPOSTA_INESPERADA if p == "b" else None}]
                ),
            ),
            retomada=retomada,
        )

    for _ in range(2):
        baixar_com_retomada(inp, tribunal="TESTE", metodo="cpopg", opcoes=OpcoesDaPasta(unidade="item"), baixar=baixar)
    assert pedidos == ["a", "b", "b"]


def test_tabela_sem_motivo_nao_apaga_o_da_consulta(tmp_path):
    """O parse acrescenta motivo, não apaga: a consulta que falhou volta a ser pedida, mesmo com a tabela sem motivo."""
    inp = _Lote(processos=["a", "b"], retomada=tmp_path / "r")
    pedidos: list[str] = []

    def consultar(processo: str) -> LinhasDoItem:
        pedidos.append(processo)
        return LinhasDoItem([], MOTIVO_CONEXAO if processo == "b" else None)

    def baixar(retomada):
        return consultar_em_lote(
            inp.processos,
            LoteDeItens(
                consultar,
                _falha,
                sleep_time=0,
                tabela_do_item=lambda p, _c: pd.DataFrame([{"processo": p, "motivo_falha": None}]),
            ),
            retomada=retomada,
        )

    for _ in range(2):
        baixar_com_retomada(inp, tribunal="TESTE", metodo="cpopg", opcoes=OpcoesDaPasta(unidade="item"), baixar=baixar)
    assert pedidos == ["a", "b", "b"]


def test_itens_com_coluna_nula_e_com_texto_se_juntam(tmp_path):
    """O item sem falha grava ``motivo_falha`` nula; o seguinte, texto."""
    inp = _Lote(processos=["a", "b"], retomada=tmp_path / "r")
    pasta = baixar_com_retomada(
        inp, tribunal="TESTE", metodo="cpopg", opcoes=OpcoesDaPasta(unidade="item"),
        baixar=lambda retomada: consultar_em_lote(
            inp.processos,
            LoteDeItens(
                _sem_linhas,
                _falha,
                sleep_time=0,
                tabela_do_item=lambda p, _c: pd.DataFrame(
                    [{"processo": p, "motivo_falha": MOTIVO_CONEXAO if p == "b" else None}]
                ),
            ),
            retomada=retomada,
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
    """O item sem código não transforma em ``float`` o código inteiro dos outros."""
    codigos = [123, None, 456]
    inp = _Lote(processos=["a", "b", "c"], retomada=tmp_path / "r")
    pasta = baixar_com_retomada(
        inp, tribunal="TESTE", metodo="baixar", opcoes=OpcoesDaPasta(unidade="item"),
        baixar=lambda retomada: consultar_em_lote(
            inp.processos,
            LoteDeItens(
                _sem_linhas,
                _falha,
                sleep_time=0,
                tabela_do_item=lambda p, _c: pd.DataFrame([{"codigo": codigos["abc".index(p)]}]),
            ),
            retomada=retomada,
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
        return LinhasDoItem([], MOTIVO_CONEXAO if processo in falhar else None)

    coletada = baixar_com_retomada(
        inp, tribunal="TESTE", metodo="cpopg", opcoes=OpcoesDaPasta(unidade="item"),
        baixar=lambda retomada: consultar_em_lote(
            processos, LoteDeItens(consultar, _falha, sleep_time=0, tabela_do_item=_tabelas_do_item), retomada=retomada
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


def test_item_vai_para_o_banco_a_cada_item(tmp_path):
    """Cada item fica comitado no SQLite logo após a consulta."""
    pasta = tmp_path / "r"
    linhas_vistas: list[int] = []

    class _FonteQueLeOBanco(_Fonte):
        def __call__(self, processo: str) -> LinhasDoItem:
            banco = pasta / BANCO
            with contextlib.closing(sqlite3.connect(banco)) as con:
                linhas_vistas.append(con.execute("SELECT COUNT(*) FROM unidades WHERE ordem_tabela = 0").fetchone()[0])
            return super().__call__(processo)

    _coletar(["a", "b", "c"], _FonteQueLeOBanco(), pasta)

    assert linhas_vistas == [0, 1, 2]


def _fechar_com_erro(self) -> None:
    if self.conn is not None:
        self.conn.close()
        self.conn = None
    if self.trava is not None:
        self.trava.close()
        self.trava = None
    raise OSError(5, "Input/output error")


def test_erro_de_disco_ao_fechar_nao_esconde_a_coleta_parcial(tmp_path, monkeypatch):
    """O erro no fechamento do banco vira nota do ``ColetaParcialError``, que segue subindo."""
    monkeypatch.setattr("juscraper.utils.pagination.pasta.PastaAberta.fechar", _fechar_com_erro)

    class _FonteQueCai(_Fonte):
        def __call__(self, processo: str) -> LinhasDoItem:
            if processo == "b":
                raise RuntimeError("queda")
            return super().__call__(processo)

    with pytest.raises(ColetaParcialError) as erro:
        _coletar(["a", "b"], _FonteQueCai(), tmp_path / "r")

    assert erro.value.resultado["processo"].tolist() == ["a", "a"]
    assert any("não pôde ser fechado" in nota for nota in erro.value.__notes__)


def test_erro_de_disco_ao_fechar_a_coleta_completa_sobe(tmp_path, monkeypatch):
    """Sem erro subindo, a falha no fechamento do banco sobe."""
    monkeypatch.setattr("juscraper.utils.pagination.pasta.PastaAberta.fechar", _fechar_com_erro)
    with pytest.raises(OSError, match="Input/output error"):
        _coletar(["a"], _Fonte(), tmp_path / "r")
