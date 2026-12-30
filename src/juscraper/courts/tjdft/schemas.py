"""Schemas do ``cjsg`` do TJDFT, na API REST do ``jurisdf``."""
from __future__ import annotations

from datetime import datetime
from typing import ClassVar

from pydantic import Field, model_validator

from ...common.avisos import avisar
from ...schemas import (
    BuscarEm,
    CountOnlyMixin,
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
from ...schemas.cjsg import Instancia, TipoDaDecisao
from .exceptions import MonocraticasSemDataDeJulgamentoWarning

# Maior ``tamanho`` que a API aceita; acima disso ela responde HTTP 400. É também o
# padrão: menos pedidos ao portal (25/12/2026: 0,7 s, com 1,6 MB).
MAX_TAMANHO_PAGINA = 40


class InputCJSGTJDFT(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, CountOnlyMixin, RetomadaMixin):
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

    @model_validator(mode="after")
    def _avisa_do_filtro_de_julgamento(self) -> InputCJSGTJDFT:
        # A medição está em docs/condutas-dos-sistemas.md (#1453).
        if self.data_julgamento_inicio or self.data_julgamento_fim:
            avisar(
                "TJDFT: o filtro por data de julgamento deixa de fora todas as decisões monocráticas, porque a API "
                "não preenche essa data nelas. Para tê-las, filtre só por data_publicacao_inicio e "
                "data_publicacao_fim.",
                MonocraticasSemDataDeJulgamentoWarning,
            )
        return self


class OutputCJSGTJDFT(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJDFTScraper.cjsg`; as chaves da API sem nome canônico saem como vêm (``extra="allow"``)."""

    data_hora_publicacao: datetime | None = None
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None
    inteiro_teor: str | None = None
