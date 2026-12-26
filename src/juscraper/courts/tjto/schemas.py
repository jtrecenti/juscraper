"""Schemas do ``cjsg``, do ``cjpg``, do ``cjsg_ementa`` e do ``baixar_acordaos`` do TJTO."""
from __future__ import annotations

from datetime import date
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...schemas import (
    DataJulgamentoMixin,
    OutputCJPGBase,
    OutputCJSGBase,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import Instancia, InstanciasMixin
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase


class _InputFiltrosTJTO(SearchBase, DataJulgamentoMixin, RetomadaMixin):
    """Filtros comuns ao ``cjsg`` e ao ``cjpg`` do TJTO, que diferem na instância e no tipo de documento."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"

    ordenacao: Literal["ASC", "DESC", "RELEV"] = Field(
        default="DESC", description="``DESC`` mais recentes, ``ASC`` mais antigos, ``RELEV`` mais relevantes."
    )
    numero_processo: str | None = Field(default=None, description="Número CNJ do processo.")
    soementa: bool = Field(default=False, description="Busca só no texto da ementa.")


class InputCJSGTJTO(_InputFiltrosTJTO, InstanciasMixin):
    """Filtros de :meth:`TJTOScraper.cjsg`."""

    tipo_documento: Literal["acordaos", "decisoes", "sentencas"] = Field(
        default="acordaos",
        description="``decisoes`` são as monocráticas; ``sentencas``, as poucas que o portal guarda nas turmas "
        "recursais.",
    )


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

    instancia: Instancia | None = None


class InputCJPGTJTO(_InputFiltrosTJTO):
    """Filtros de :meth:`TJTOScraper.cjpg`."""

    tipo_documento: Literal["sentencas", "decisoes"] = Field(
        default="sentencas", description="``decisoes`` são as decisões do juiz fora da sentença, como as liminares."
    )

    @field_validator("tipo_documento", mode="before")
    @classmethod
    def _acordao_e_do_cjsg(cls, valor: object) -> object:
        # Os acórdãos que o portal põe no 1º grau são todos das turmas recursais: 14 de 14 em "despejo" (26/12/2026).
        if valor == "acordaos":
            raise ValueError(
                "o 1º grau não tem acórdãos; os das turmas recursais, que o portal guarda junto dele, saem em "
                "cjsg(segundo_grau=False)."
            )
        return valor


class OutputCJPGTJTO(OutputCJPGBase, _OutputCJSGTJTOBase):
    """Colunas de :meth:`TJTOScraper.cjpg`, as do ``cjsg``; ``relator`` traz o juiz, que o portal rotula "Juiz"."""


class InputCjsgEmentaTJTO(BaseModel):
    """Filtros de :meth:`TJTOScraper.cjsg_ementa`: o ``uuid`` de um resultado do ``cjsg`` ou do ``cjpg``."""

    uuid: str

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class InputBaixarAcordaosTJTO(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJTOScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJTO(OutputBaixarAcordaosBase, OutputCJSGTJTO):
    """Colunas de :meth:`TJTOScraper.baixar_acordaos`: as do :class:`OutputCJSGTJTO`, o HTML e o motivo."""
