"""Schemas das audiências públicas do STF."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict

from ...schemas import DiretorioMixin, RetomadaMixin, SaidaAberta, TabelaDeEntrada


class InputListarAudienciasSTF(BaseModel):
    """Filtros de :meth:`STFScraper.listar_audiencias`: nenhum, a lista vem inteira."""

    model_config = ConfigDict(extra="forbid")


class OutputListarAudienciasSTF(SaidaAberta):
    """Colunas de :meth:`STFScraper.listar_audiencias`."""

    numero: int | None = None
    titulo: str | None = None
    data_inicio: date | None = None
    data_fim: date | None = None
    ministro: str | None = None
    processos: list[str] | None = None
    incidentes: list[str] | None = None
    descricao: str | None = None
    documento: str | None = None
    url_documento: str | None = None


class InputBaixarDocumentosAudienciasSTF(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`STFScraper.baixar_documentos_audiencias`."""

    audiencias: TabelaDeEntrada


class OutputBaixarDocumentosAudienciasSTF(OutputListarAudienciasSTF):
    """Colunas de :meth:`STFScraper.baixar_documentos_audiencias`: as da lista e o arquivo."""

    caminho_documento: str | None = None
    motivo_falha: str | None = None
