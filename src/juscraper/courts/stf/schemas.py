"""Schemas de ``listar_decisoes`` e ``contar_decisoes`` do STF."""
from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    OutputCJSGBase,
    PaginasMixin,
    RetomadaMixin,
    SemItemVazio,
    TamanhoPagina,
)
from ...schemas.mixins import OutputDataPublicacaoMixin, OutputRelatoriaMixin
from .download import MAX_TAMANHO_PAGINA


class _InputFiltrosSTF(DataJulgamentoMixin, DataPublicacaoMixin):
    """Filtros comuns a ``listar_decisoes`` e ``contar_decisoes``; as datas vão em ``ddMMyyyy``."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d%m%Y"

    pesquisa: str
    base: Literal["decisoes", "acordaos"] = Field(default="decisoes", description="``decisoes`` são as monocráticas.")
    classe: Annotated[str | list[str] | None, SemItemVazio] = Field(
        default=None, description="Sigla da classe, como ``Rcl``, ou lista de siglas."
    )
    buscar_em: BuscarEm = Field(
        default="ementa",
        description="``ementa`` busca nos campos padrão do portal (ementa, texto da decisão, indexação, partes), "
        "sem o inteiro teor; ``inteiro_teor`` soma o inteiro teor.",
    )

    model_config = ConfigDict(extra="forbid")


class InputListarDecisoesSTF(PaginasMixin, RetomadaMixin, _InputFiltrosSTF):
    """Filtros de :meth:`STFScraper.listar_decisoes`; sem termo, o client manda ``pesquisa="*"``."""

    tamanho_pagina: TamanhoPagina = Field(
        default=MAX_TAMANHO_PAGINA, le=MAX_TAMANHO_PAGINA, description="De 1 a 250, o limite da API."
    )


class InputContarDecisoesSTF(_InputFiltrosSTF):
    """Filtros de :meth:`STFScraper.contar_decisoes`: os da listagem, sem paginação nem ``retomada``."""


class OutputListarDecisoesSTF(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`STFScraper.listar_decisoes`, mais o resto do ``_source`` da API (``extra="allow"``).

    ``ementa`` só vem nos acórdãos; o texto das monocráticas sai em ``decisao_texto``.
    """

    classe: str | None = None
    base: str | None = None
    decisao_texto: str | None = None
    inteiro_teor_url: str | None = None


class OutputContarDecisoesSTF(BaseModel):
    """Uma linha de :meth:`STFScraper.contar_decisoes`.

    ``faceta="total"`` traz o total, com ``valor=None``; as demais, os baldes das agregações do portal.
    """

    faceta: str
    valor: str | None = None
    n: int

    model_config = ConfigDict(extra="allow")
