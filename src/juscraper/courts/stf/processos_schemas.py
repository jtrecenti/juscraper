"""Schemas do acompanhamento processual do STF."""
from __future__ import annotations

from datetime import date
from typing import Literal, TypeAlias, get_args

from pydantic import Field, field_validator

from ...schemas import SaidaAberta
from .schemas import InputListarPecasSTF

Aba: TypeAlias = Literal["informacoes", "partes", "andamentos", "decisoes", "deslocamentos"]

ABAS: tuple[Aba, ...] = get_args(Aba)
ABAS_PADRAO: tuple[Aba, ...] = ("partes", "andamentos")


class InputConsultarProcessosSTF(InputListarPecasSTF):
    """Filtros de :meth:`STFScraper.consultar_processos`."""

    abas: list[Aba] = Field(
        default=list(ABAS_PADRAO),
        description="As abas da página do processo a trazer, uma ou uma lista. Cada uma é um pedido a mais por "
        "processo; ``[]`` traz só o cabeçalho.",
    )

    @field_validator("abas", mode="before")
    @classmethod
    def _uma_so(cls, valor: object) -> object:
        return [valor] if isinstance(valor, str) else valor

    @field_validator("abas")
    @classmethod
    def _na_ordem_do_portal(cls, valor: list[Aba]) -> list[Aba]:
        # A ordem e a repetição não podem separar as pastas de ``retomada`` da mesma coleta.
        return [aba for aba in ABAS if aba in valor]


class OutputConsultarProcessosSTF(SaidaAberta):
    """Colunas da tabela ``processos`` de :meth:`STFScraper.consultar_processos`; as outras estão no ``Returns``."""

    processo: str | None = None
    incidente: str | None = None
    classe: str | None = None
    numero_unico: str | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    relator_ultimo_incidente: str | None = None
    ultimo_incidente: str | None = None
    meio: str | None = None
    publicidade: str | None = None
    marcadores: list[str] | None = None
    assuntos: list[str] | None = None
    data_protocolo: date | None = None
    orgao_origem: str | None = None
    origem: str | None = None
    numero_origem: str | None = None
    volumes: int | None = None
    folhas: int | None = None
    apensos: int | None = None
    motivo_falha: str | None = None
