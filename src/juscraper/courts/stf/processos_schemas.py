"""Schemas do acompanhamento processual do STF."""
from __future__ import annotations

from datetime import date

from pydantic import Field, field_validator

from ...schemas import SaidaAberta
from ._tipos import ABAS, Aba
from .schemas import InputListarPecasSTF

ABAS_PADRAO: tuple[Aba, ...] = ("partes", "andamentos")


class InputConsultarProcessosSTF(InputListarPecasSTF):
    """Filtros de :meth:`STFScraper.consultar_processos`."""

    abas: list[Aba] = Field(
        default=list(ABAS_PADRAO),
        description="As abas da página do processo a trazer, uma ou uma lista. Cada uma é um pedido a mais por "
        "processo. ``None`` traz ``partes`` e ``andamentos``; ``[]``, só o cabeçalho.",
    )

    @field_validator("abas", mode="before", json_schema_input_type=Aba | list[Aba] | None)
    @classmethod
    def _uma_so_ou_o_padrao(cls, valor: object) -> object:
        if valor is None:
            return list(ABAS_PADRAO)
        return [valor] if isinstance(valor, str) else valor

    @field_validator("abas")
    @classmethod
    def _na_ordem_do_portal(cls, valor: list[Aba]) -> list[Aba]:
        # A ordem e a repetição não podem separar as pastas de ``retomada`` da mesma coleta.
        return [aba for aba in ABAS if aba in valor]


class OutputConsultarProcessosSTF(SaidaAberta):
    """Colunas de :meth:`STFScraper.consultar_processos`, na tabela ``processos``; as outras estão no ``Returns``."""

    processo: str | None = None
    incidente: str | None = None
    classe: str | None = None
    id_cnj: str | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    relator_ultimo_incidente: str | None = None
    ultimo_incidente: str | None = None
    meio: str | None = None
    publicidade: str | None = None
    marcadores: list[str] | None = None
    assunto: list[str] | None = None
    data_protocolo: date | None = None
    orgao_origem: str | None = None
    origem: str | None = None
    numero_origem: str | None = None
    volumes: int | None = None
    folhas: int | None = None
    apensos: int | None = None
    motivo_falha: str | None = None
