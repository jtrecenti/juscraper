"""Schemas do ``cjsg`` do TJBA, na API GraphQL."""
from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import Field, field_validator

from ...schemas import (
    AutoChunkMixin,
    DataPublicacaoMixin,
    NomeOuLista,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
    TamanhoPagina,
)

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJBAScraper``.
OrdenadoPor = Literal["dataPublicacao", "relevancia"]


class InputCJSGTJBA(SearchBase, DataPublicacaoMixin, AutoChunkMixin, RetomadaMixin):
    """Filtros do ``cjsg`` do TJBA."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    numero_recurso: str | None = Field(default=None, description="Número do processo ou do recurso.")
    orgaos: Annotated[list | None, SemItemVazio] = Field(
        default=None, description="Ids de órgão julgador, como na coluna ``orgao_julgador_id``."
    )
    # O GraphQL compara ``relatores`` com o nome exato; o id devolve 0 resultados sem erro (17/12/2026). O
    # download leva cada nome ao da lista de relatores do portal (``download.conferir_relatores``).
    relatores: NomeOuLista = Field(
        default=None,
        description="Nome do relator, como na coluna ``relator``. Casa com a lista de relatores do portal sem "
        "diferença de acento, de caixa e de espaços e vai à busca como a lista o escreve; nome fora da lista "
        "levanta ``ValueError`` com os mais parecidos, antes da busca, e o id levanta ``ValidationError``.",
    )
    classe: Annotated[list | None, SemItemVazio] = Field(
        default=None, description="Ids de classe, como na coluna ``classe_id``."
    )
    segundo_grau: bool = True
    turmas_recursais: bool = True
    tipo_acordaos: bool = Field(
        default=True,
        description="``False`` traz só as decisões monocráticas, que o portal não mistura aos acórdãos.",
    )
    # Valores do seletor "Ordenar por" do portal; outro valor dá erro interno no GraphQL.
    ordenado_por: OrdenadoPor = "dataPublicacao"
    tamanho_pagina: TamanhoPagina = 10

    @field_validator("relatores")
    @classmethod
    def _relator_pelo_nome(cls, valor: list[str] | None) -> list[str] | None:
        ids = [nome for nome in valor or [] if nome.strip().isdigit()]
        if ids:
            raise ValueError(
                "relatores leva o nome do relator, como a coluna relator o traz, e nao o id: "
                f"{ids} devolveria 0 resultados."
            )
        return valor


class OutputCJSGTJBA(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJBAScraper.cjsg`, com os ids que a API dá ao lado dos nomes."""

    relator_id: str | int | None = None
    orgao_julgador_id: str | int | None = None
    classe: str | None = None
    classe_id: str | int | None = None
    tipo_decisao: str | None = None
    hash: str | None = None
