"""Schemas do ``cjsg`` do TJSC."""
from __future__ import annotations

from typing import ClassVar

from pydantic import Field, field_validator
from pydantic_core import PydanticUseDefault

from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)


class InputCJSGTJSC(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros do ``cjsg`` do TJSC."""

    # Em ``AAAA-MM-DD``, a busca volta vazia (#495).
    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"

    # O portal recebe "E" (ementa) ou "I" (inteiro teor) em ``rdoCampo``.
    buscar_em: BuscarEm = Field(
        default="ementa", description="``inteiro_teor`` inclui a ementa; ``None`` usa o padrão."
    )
    processo: str | None = None

    @field_validator("buscar_em", mode="before", json_schema_input_type=BuscarEm | None)
    @classmethod
    def _none_usa_o_padrao(cls, valor: object) -> object:
        if valor is None:
            raise PydanticUseDefault
        return valor


class OutputCJSGTJSC(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJSCScraper.cjsg`.

    O item só com a ``decisao`` a repete em ``ementa``. ``classe`` sai sem o
    código do portal (``ApCiv - Apelação`` vira ``Apelação``). As datas vêm
    vazias quando o portal grava 01/01/1900 (``tjsc.parse.DATA_AUSENTE``), no
    lugar da que falta.
    """

    classe: str | None = None
    uf: str | None = None
    decisao: str | None = None
