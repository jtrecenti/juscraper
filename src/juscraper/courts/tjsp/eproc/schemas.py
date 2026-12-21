"""Schemas pydantic da busca de jurisprudência do eproc do TJSP: os filtros que ele entende e as colunas que ele dá.

São as bases dos schemas públicos do ``cjpg`` e do ``cjsg`` do TJSP
(:mod:`juscraper.courts.tjsp.schemas`), que juntam a eles os do eSAJ e o
``fonte``. A coleta do eproc valida a entrada por eles, e a pasta de
``retomada`` dele guarda só esses campos.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ....schemas import (
    AutoChunkMixin,
    CountOnlyMixin,
    DataJulgamentoMixin,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ....schemas.cjsg import OutputCJSGBase


class InputCJPGEprocTJSP(SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros do ``cjpg`` do TJSP que o eproc entende; base de :class:`InputCJPGTJSP`."""

    pesquisa: str = ""
    id_processo: str | None = None


class InputCJSGEprocTJSP(SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros do ``cjsg`` do TJSP que o eproc entende; base de :class:`InputCJSGTJSP`."""

    numero_recurso: str | None = None
    baixar_sg: bool = Field(default=True, description="``True`` busca no segundo grau; ``False``, no colégio recursal.")
    tipo_decisao: Literal["acordao", "monocratica"] = "acordao"


class OutputCJPGEprocTJSP(BaseModel):
    """Colunas das linhas do eproc em :meth:`TJSPScraper.cjpg`."""

    id_processo: str
    id_jurisprudencia: str | None = None
    classe: str | None = None
    tipo_documento: str | None = None
    vara: str | None = None
    relator: str | None = None
    data_julgamento: date | str | None = None
    data_publicacao: date | str | None = None
    decisao: str | None = None

    model_config = ConfigDict(extra="allow")


class OutputCJSGEprocTJSP(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas das linhas do eproc em :meth:`TJSPScraper.cjsg`."""

    id_jurisprudencia: str | None = None
    classe: str | None = None
    tipo_documento: str | None = None
    relator_para_acordao: str | None = None
    decisao: str | None = None
