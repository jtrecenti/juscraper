"""Schemas de ``listar_decisoes`` e ``contar_decisoes`` do STF."""
from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NoneUsaOPadrao,
    OutputCJSGBase,
    PaginasMixin,
    RetomadaMixin,
    SemItemVazio,
    TamanhoPagina,
)
from ...schemas.mixins import OutputDataPublicacaoMixin, OutputRelatoriaMixin

MAX_TAMANHO_PAGINA = 250
"""Acima disso a API responde 403 "Excedido o limite de 250 documentos por consulta"."""


class _InputFiltrosSTF(DataJulgamentoMixin, DataPublicacaoMixin):
    """Filtros comuns a :meth:`STFScraper.listar_decisoes` e :meth:`STFScraper.contar_decisoes`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d%m%Y"  # as datas vão à API em ``ddMMyyyy``

    # Sem termo, a busca vai com ``"*"``, que traz tudo o que os filtros selecionam.
    pesquisa: NoneUsaOPadrao[str] = "*"
    base: Literal["decisoes", "acordaos"] = Field(default="decisoes", description="``decisoes`` são as monocráticas.")
    classe: Annotated[str | list[str] | None, SemItemVazio] = Field(
        default=None, description="Sigla da classe, como ``Rcl``."
    )
    buscar_em: BuscarEm = Field(
        default="ementa",
        description="``ementa`` busca nos campos padrão do portal (ementa, texto da decisão, indexação, partes), "
        "sem o inteiro teor; ``inteiro_teor`` soma o inteiro teor.",
    )

    model_config = ConfigDict(extra="forbid")


class InputListarDecisoesSTF(PaginasMixin, RetomadaMixin, _InputFiltrosSTF):
    """Filtros de :meth:`STFScraper.listar_decisoes`."""

    tamanho_pagina: TamanhoPagina = Field(
        default=MAX_TAMANHO_PAGINA, le=MAX_TAMANHO_PAGINA, description="O máximo é o limite da API."
    )


class InputContarDecisoesSTF(_InputFiltrosSTF):
    """Filtros de :meth:`STFScraper.contar_decisoes`: os da listagem, sem paginação nem ``retomada``."""


class OutputListarDecisoesSTF(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`STFScraper.listar_decisoes`, mais o resto do ``_source`` da API (``extra="allow"``)."""

    classe: str | None = None
    base: str | None = None
    decisao_texto: str | None = None
    inteiro_teor_url: str | None = None


class OutputContarDecisoesSTF(BaseModel):
    """Colunas de :meth:`STFScraper.contar_decisoes`."""

    faceta: str
    valor: str | None = None
    n: int

    model_config = ConfigDict(extra="allow")
