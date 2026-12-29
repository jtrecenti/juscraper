"""Schemas pydantic do raspador do CNJ."""
from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import BeforeValidator, Field

from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...schemas import EntradaEstrita, InteiroPositivo, NomeOuLista, SaidaAberta, SemItemVazio


def _ano_vira_lista(valor: object) -> object:
    """O ano solto vira lista, e o ``range`` também, que o pydantic não aceita como lista."""
    if valor is None or isinstance(valor, (list, tuple, set, frozenset)):
        return valor
    return list(valor) if isinstance(valor, range) else [valor]


class InputListarIndicadoresCNJ(EntradaEstrita):
    """Filtros de :meth:`CNJScraper.listar_indicadores`."""

    atualizar: bool = Field(
        default=True, description="``False`` lê a cópia que já está em ``cache_path``, sem nenhum pedido."
    )


class InputListarJusticaEmNumerosCNJ(InputListarIndicadoresCNJ):
    """Filtros de :meth:`CNJScraper.listar_justica_em_numeros`."""

    ano: Annotated[
        list[InteiroPositivo] | None,
        BeforeValidator(_ano_vira_lista, json_schema_input_type=int | list[int] | range | None),
        SemItemVazio,
    ] = Field(default=None, description="Um ano, uma lista ou um ``range``. O que não está na base é erro.")
    ramo: NomeOuLista = Field(
        default=None,
        description=f"Ramo da Justiça, {PELO_NOME_DA_OPCAO}: ``Eleitoral``, ``Estadual``, ``Federal``, "
        "``Militar Estadual``, ``Militar da União``, ``Superior`` ou ``Trabalho``.",
    )
    tribunal: NomeOuLista = Field(
        default=None, description=f'Sigla do tribunal, {PELO_NOME_DA_OPCAO}: ``"TJSP"``, ``"TRT2"``, ``"TRE-SP"``.'
    )
    indicadores: NomeOuLista = Field(
        default=None,
        description=f"Siglas dos indicadores, {PELO_NOME_DA_OPCAO}, como as traz ``listar_indicadores``.",
    )
    totais: bool = Field(
        default=False,
        description="Traz também as linhas em que o CNJ soma o ramo inteiro, com a sigla ``TJ``, ``TRF``, ``TRT``, "
        "``TRE``, ``TJM`` ou ``JMU``. Sem ``totais``, a pedida em ``tribunal`` vem assim mesmo.",
    )


class _OutputDaVersao(SaidaAberta):
    """Colunas que dizem de que versão da base a linha saiu."""

    data_versao: date | None = None  # a do nome do CSV da base
    arquivo_versao: str  # o ZIP, que o CNJ troca também sem mudar a data do CSV


class OutputListarIndicadoresCNJ(_OutputDaVersao):
    """Colunas de :meth:`CNJScraper.listar_indicadores`."""

    indicador: str
    descricao: str


class OutputListarJusticaEmNumerosCNJ(_OutputDaVersao):
    """Colunas de :meth:`CNJScraper.listar_justica_em_numeros`, mais uma por indicador."""

    ano: int
    ramo: str
    tribunal: str | None = None  # vazia na soma sem sigla da Justiça Militar da União
    nome_tribunal: str | None = None
