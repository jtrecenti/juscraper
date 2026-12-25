"""Schemas do ``cjsg``, do ``cjpg``, do ``cjsg_ementa`` e do ``baixar_acordaos`` do TJTO."""
from __future__ import annotations

from datetime import date
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from ...schemas import (
    DataJulgamentoMixin,
    DiretorioMixin,
    OutputCJPGBase,
    OutputCJSGBase,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    TabelaDeEntrada,
)


class _InputFiltrosTJTO(SearchBase, DataJulgamentoMixin, RetomadaMixin):
    """Filtros comuns ao ``cjsg`` e ao ``cjpg`` do TJTO, que só diferem na instância."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"

    tipo_documento: Literal["acordaos", "decisoes", "sentencas"] = Field(
        default="acordaos", description="``decisoes`` são as monocráticas."
    )
    ordenacao: Literal["ASC", "DESC", "RELEV"] = Field(
        default="DESC", description="``DESC`` mais recentes, ``ASC`` mais antigos, ``RELEV`` mais relevantes."
    )
    numero_processo: str | None = Field(default=None, description="Número CNJ do processo.")
    soementa: bool = Field(default=False, description="Busca só no texto da ementa.")


class InputCJSGTJTO(_InputFiltrosTJTO):
    """Filtros de :meth:`TJTOScraper.cjsg`."""


class _OutputCJSGTJTOBase(OutputCJSGBase, OutputRelatoriaMixin):
    """Colunas comuns ao ``cjsg`` e ao ``cjpg`` do TJTO, com o texto que a busca já traz."""

    uuid: str | None = None
    classe: str | None = None
    tipo_julgamento: str | None = None
    assunto: str | None = None
    competencia: str | None = None
    data_autuacao: date | None = None
    processo_link: str | None = None
    inteiro_teor: str | None = None


class OutputCJSGTJTO(_OutputCJSGTJTOBase):
    """Colunas de :meth:`TJTOScraper.cjsg`."""


class InputCJPGTJTO(_InputFiltrosTJTO):
    """Filtros de :meth:`TJTOScraper.cjpg`, os mesmos do ``cjsg``."""


class OutputCJPGTJTO(OutputCJPGBase, _OutputCJSGTJTOBase):
    """Colunas de :meth:`TJTOScraper.cjpg`, as do ``cjsg``; ``relator`` traz o juiz, que o portal rotula "Juiz"."""


class InputCjsgEmentaTJTO(BaseModel):
    """Filtros de :meth:`TJTOScraper.cjsg_ementa`: o ``uuid`` de um resultado do ``cjsg`` ou do ``cjpg``."""

    uuid: str

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class InputBaixarAcordaosTJTO(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`TJTOScraper.baixar_acordaos`."""

    cjsg: TabelaDeEntrada

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarAcordaosTJTO(OutputCJSGTJTO):
    """Colunas de :meth:`TJTOScraper.baixar_acordaos`: as do :class:`OutputCJSGTJTO`, o HTML e o motivo."""

    caminho_acordao: str | None = None
    motivo_falha: str | None = None
