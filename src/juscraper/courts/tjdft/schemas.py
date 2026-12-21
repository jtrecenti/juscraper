"""Schemas do ``cjsg`` do TJDFT, na API REST do ``jurisdf``."""
from __future__ import annotations

from typing import Annotated, ClassVar

from pydantic import BeforeValidator, Field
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
    TamanhoPagina,
)

# Maior ``tamanho`` que a API aceita; acima disso ela responde HTTP 400.
MAX_TAMANHO_PAGINA = 40


def _none_usa_o_padrao(valor: object) -> object:
    if valor is None:
        raise PydanticUseDefault
    return valor


class InputCJSGTJDFT(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros do ``cjsg`` do TJDFT; as datas viram ``termosAcessorios`` no corpo enviado à API."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    sinonimos: bool = Field(default=True, description="Inclui sinônimos do termo na busca.")
    espelho: bool = Field(default=True, description="Busca no espelho do acórdão, que traz a ementa.")
    # O portal recebe ``inteiroTeor``: ``True`` soma o inteiro teor ao espelho.
    buscar_em: Annotated[BuscarEm, BeforeValidator(_none_usa_o_padrao, json_schema_input_type=BuscarEm | None)] = Field(
        default="ementa",
        description="``inteiro_teor`` soma o inteiro teor ao espelho e amplia o resultado; ``None`` usa o padrão.",
    )
    tamanho_pagina: Annotated[
        TamanhoPagina,
        BeforeValidator(
            _none_usa_o_padrao,
            json_schema_input_type=Annotated[int, Field(ge=1, le=MAX_TAMANHO_PAGINA)] | None,
        ),
    ] = Field(
        default=10,
        le=MAX_TAMANHO_PAGINA,
        description="De 1 a 40; acima, a API responde HTTP 400. ``None`` usa o padrão.",
    )


class OutputCJSGTJDFT(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJDFTScraper.cjsg`; as chaves da API sem nome canônico saem como vêm (``extra="allow"``)."""
