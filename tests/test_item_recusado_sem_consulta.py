"""O item que o laço de itens recusa: sem pedido, sem a espera de ``sleep_time``, e no aviso como ``(vazio)``.

O item que não dá para consultar é recusado pelo laço comum (``valido=``), antes da consulta. Cada lote
roda uma coleção só de itens inválidos, com a célula vazia no meio, e
``sleep_time`` acima de zero: nenhum pedido (``responses`` sem resposta
registrada), nenhuma espera (``relogio_do_intervalo``, que registra também o
``time.sleep`` fora do intervalo), toda linha ``entrada_invalida`` com o valor
da entrada, e o aviso escreve a célula vazia como ``(vazio)``.

Antes, o STM (``movimentacoes``, ``pautas``, ``baixar_modais``) e o PDPJ
esperavam ``sleep_time`` antes de cada item inválido depois do primeiro: a
conferência ficava dentro da consulta, que o laço comum põe na espera. O aviso
escrevia a célula vazia como ``None`` (eSAJ, que a punha também na linha, como
texto) ou ``nan`` (a tabela lida dos TRFs).
"""
from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.common.celula import celula_vazia
from tests._ast_do_pacote import arvores_do_pacote, nos_da_arvore
from tests._helpers import avisos_de_falha, relogio_do_intervalo
from tests._numeros_de_processo_nas_consultas import CONSULTAS
from tests.pdpj._raspador import FAKE_TOKEN

SLEEP_TIME = 3.0
#: Inválidos em toda consulta: o número curto, a célula vazia e o texto sem dígito. Distintos, porque o eSAJ junta
#: as entradas repetidas, e a vazia no meio, para que o item depois dela também passe pelo laço.
_INVALIDOS: list[str | None] = ["123", None, "abc"]


def _autenticado(sigla: str) -> Any:
    raspador = jus.scraper(sigla, sleep_time=SLEEP_TIME)
    raspador.auth(FAKE_TOKEN)
    return raspador


@dataclass(frozen=True)
class Lote:
    """Um lote por item: o raspador, o método, a coluna do item na tabela e a tabela do resultado."""

    sigla: str
    metodo: str
    coluna: str
    tabela: Callable[[Any], pd.DataFrame] = field(default=lambda resultado: resultado)
    extras: dict[str, Any] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"{self.sigla}.{self.metodo}"

    def chamar(self, **kwargs: Any) -> pd.DataFrame:
        if self.sigla in ("pdpj", "jusbr"):
            raspador = _autenticado(self.sigla)
        else:
            raspador = jus.scraper(self.sigla, sleep_time=SLEEP_TIME)
        return self.tabela(getattr(raspador, self.metodo)(_INVALIDOS, **self.extras, **kwargs))


def _basicos(resultado: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return resultado["basicos"]


LOTES = [
    # As consultas com uma linha por número (TRFs, TJPE, PDPJ), as mesmas da regra dos números de processo.
    *(Lote(sigla, metodo, coluna) for sigla, metodo, coluna in CONSULTAS),
    Lote("jusbr", "cpopg", "processo"),
    Lote("tjmg", "cposg", "id_cnj"),
    Lote("tjsp", "cpopg", "id_processo", _basicos),
    Lote("tjsp", "cposg", "processo"),
    Lote("tjac", "cpopg", "id_processo", _basicos),
    Lote("stm", "movimentacoes", "id_processo"),
    Lote("stm", "pautas", "id_sessao"),
    # Um tipo só: com os três, o aviso mostraria só os modais do primeiro id.
    Lote("stm", "baixar_modais", "id_documento", extras={"tipos": ["notas"]}),
]


@pytest.mark.parametrize("pasta", [None, "pasta"], ids=["sem-retomada", "com-retomada"])
@pytest.mark.parametrize("lote", LOTES, ids=[lote.id for lote in LOTES])
def test_item_recusado_sai_sem_pedido_nem_espera_e_o_vazio_no_aviso(lote: Lote, pasta: str | None, mocker, tmp_path):
    pausas = relogio_do_intervalo(mocker)
    kwargs = {} if pasta is None else {"retomada": tmp_path / pasta}

    with responses.RequestsMock() as rsps, pytest.warns(UserWarning, match="entrada_invalida") as avisos:
        df = lote.chamar(**kwargs)

    assert not rsps.calls
    assert pausas == []
    assert set(df["motivo_falha"]) == {"entrada_invalida"}
    assert {None if celula_vazia(valor) else valor for valor in df[lote.coluna]} == set(_INVALIDOS)
    texto = " ".join(avisos_de_falha(avisos))
    assert "(vazio): entrada_invalida" in texto, texto


@dataclass(frozen=True)
class LinhaDeTabela:
    """Um download em lote de uma tabela de entrada, cuja linha vai ao método público de um item."""

    sigla: str
    metodo: str
    tabela: dict[str, list[Any]]

    @property
    def id(self) -> str:
        return f"{self.sigla}.{self.metodo}"


TABELAS = [
    LinhaDeTabela("tjsp", "baixar_acordaos_por_processo", {"processo": ["123", None], "data_julgamento": [None, None]}),
    LinhaDeTabela("tjsp", "baixar_acordaos", {"cd_acordao": ["abc", None], "cd_foro": [None, None]}),
    LinhaDeTabela("tjsp", "baixar_sentencas", {
        "cd_processo": ["abc", None], "cd_foro": [None, None], "nm_alias": [None, None], "cd_documento": [None, None],
    }),
    LinhaDeTabela("stf", "baixar_pecas", {"url_peca": ["abc", None]}),
    LinhaDeTabela("stm", "baixar_inteiros_teores", {"url_inteiro_teor": ["abc", None]}),
]


@pytest.mark.parametrize("caso", TABELAS, ids=[caso.id for caso in TABELAS])
def test_linha_recusada_do_download_em_lote_sai_sem_pedido_nem_espera(caso: LinhaDeTabela, mocker, tmp_path):
    """O método público de um item confere a linha antes de qualquer pedido, e a pausa é a do pedido.

    É o estado do ``baixar_em_lote``: a conferência fica no método de um item, que a levanta também
    solto, e o laço não espera (``sleep_time=0``).
    """
    pausas = relogio_do_intervalo(mocker)
    raspador = jus.scraper(caso.sigla, sleep_time=SLEEP_TIME, download_path=str(tmp_path))

    with responses.RequestsMock() as rsps, pytest.warns(UserWarning, match="entrada_invalida"):
        df = getattr(raspador, caso.metodo)(pd.DataFrame(caso.tabela), str(tmp_path))

    assert not rsps.calls
    assert pausas == []
    assert set(df["motivo_falha"]) == {"entrada_invalida"}


def test_tse_codigo_recusado_sai_sem_pedido_nem_espera(mocker, tmp_path):
    """O TSE recebe a lista de códigos, e não uma tabela: o mesmo estado do download em lote."""
    pausas = relogio_do_intervalo(mocker)

    with responses.RequestsMock() as rsps, pytest.warns(UserWarning, match="entrada_invalida"):
        # Código inválido de propósito.
        df = jus.scraper("tse", sleep_time=SLEEP_TIME).baixar_inteiros_teores(
            ["abc", None], str(tmp_path)  # type: ignore[list-item]  # códigos inválidos de propósito
        )

    assert not rsps.calls
    assert pausas == []
    assert set(df["motivo_falha"]) == {"entrada_invalida"}


def _motivo_entrada_invalida(arvore: ast.Module) -> list[int]:
    """Linhas que escrevem o motivo ``entrada_invalida``: a constante (nome ou atributo) ou o literal."""
    return [
        no.lineno
        for no in nos_da_arvore(arvore)
        if (isinstance(no, ast.Name) and no.id == "MOTIVO_ENTRADA_INVALIDA")
        or (isinstance(no, ast.Attribute) and no.attr == "MOTIVO_ENTRADA_INVALIDA")
        or (isinstance(no, ast.Constant) and no.value == "entrada_invalida")
    ]


def test_entrada_invalida_so_pelo_laco_comum():
    """O motivo ``entrada_invalida`` só sai do ``valido=`` do laço comum (``utils/consulta_em_lote.py``).

    A consulta que devolvia o motivo por conta própria ficava dentro da espera
    de ``sleep_time`` (STM, PDPJ) e repetia a conferência em cada raspador. A
    conferência de uma linha no método público de um item levanta
    ``EntradaInvalidaError``, cujo motivo é o de ``core/failures.py``, onde a constante se define.
    """
    fora = [
        f"{modulo}:{linha}"
        for modulo, arvore in arvores_do_pacote().items()
        if modulo not in {"core/failures.py", "utils/consulta_em_lote.py"}
        for linha in _motivo_entrada_invalida(arvore)
    ]
    assert not fora, f"Motivo entrada_invalida escrito fora do laço comum: {fora}"


def test_gate_da_entrada_invalida_ve_cada_forma():
    """O gate acha a constante importada, a do módulo e o literal, mas não o texto que só a cita."""
    codigo = '''
motivo = MOTIVO_ENTRADA_INVALIDA
motivo = failures.MOTIVO_ENTRADA_INVALIDA
motivo = "entrada_invalida"
texto = "o item sai entrada_invalida, sem pedido"
'''
    assert _motivo_entrada_invalida(ast.parse(codigo)) == [2, 3, 4]
