"""Schemas do ``cjsg`` do TJDFT, na API REST do ``jurisdf``."""
from __future__ import annotations

from datetime import datetime
from typing import ClassVar

from pydantic import Field

from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NoneUsaOPadrao,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    TamanhoPagina,
)

# Maior ``tamanho`` que a API aceita; acima disso ela responde HTTP 400. É também o
# padrão: menos pedidos ao portal (25/12/2026: 0,7 s, com 1,6 MB).
MAX_TAMANHO_PAGINA = 40


class InputCJSGTJDFT(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros de :meth:`TJDFTScraper.cjsg`; as datas viram ``termosAcessorios`` no corpo enviado à API."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    sinonimos: bool = Field(default=True, description="Inclui sinônimos do termo na busca.")
    espelho: bool = Field(default=True, description="Busca no espelho do acórdão, que traz a ementa.")
    # O portal recebe ``inteiroTeor``: ``True`` soma o inteiro teor ao espelho.
    buscar_em: NoneUsaOPadrao[BuscarEm] = Field(
        default="ementa",
        description="``inteiro_teor`` soma o inteiro teor ao espelho e amplia o resultado; ``None`` usa o padrão.",
    )
    tamanho_pagina: NoneUsaOPadrao[TamanhoPagina] = Field(
        default=MAX_TAMANHO_PAGINA,
        le=MAX_TAMANHO_PAGINA,
        description="Acima do máximo, a API responde HTTP 400. ``None`` usa o padrão.",
    )


class OutputCJSGTJDFT(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJDFTScraper.cjsg`; as chaves da API sem nome canônico saem como vêm (``extra="allow"``)."""

    data_hora_publicacao: datetime | None = None
    inteiro_teor: str | None = None
