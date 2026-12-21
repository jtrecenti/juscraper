"""Pydantic schemas for TJBA scraper endpoints.

Wired em :mod:`juscraper.courts.tjba.client` desde o lote L2 do #165 —
:meth:`TJBAScraper.cjsg_download` valida kwargs via :class:`InputCJSGTJBA`
com ``extra="forbid"`` herdado de :class:`SearchBase`.
"""
from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import field_validator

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
    """Accepted input for TJBA ``cjsg`` / ``cjsg_download``.

    Endpoint GraphQL. Kwargs desconhecidos sao rejeitados por
    ``extra="forbid"`` herdado de :class:`SearchBase`. Filtro de data de publicacao vem de
    :class:`DataPublicacaoMixin`.

    ``BACKEND_DATE_FORMAT="%Y-%m-%d"`` (ISO) — o backend GraphQL aceita
    datas em ``YYYY-MM-DD``, entao :func:`apply_input_pipeline_search`
    coage as datas para esse formato antes de validar (refs #173).
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    numero_recurso: str | None = None
    orgaos: Annotated[list | None, SemItemVazio] = None
    # O GraphQL tipa ``relatores`` como ``[String]`` e compara com o nome do
    # relator, como a coluna ``relator`` o traz; o id do relator devolve 0
    # resultados sem erro (17/12/2026). O download leva cada nome ao da lista
    # de relatores do portal (``download.conferir_relatores``).
    relatores: NomeOuLista = None
    classe: Annotated[list | None, SemItemVazio] = None
    segundo_grau: bool = True
    turmas_recursais: bool = True
    tipo_acordaos: bool = True
    # Valores do seletor "Ordenar por" do portal; o GraphQL tipa ``ordenadoPor``
    # como ``String`` e responde erro interno para qualquer outro valor.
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
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJBAScraper.cjsg`.

    Reflete ``tjba.parse.cjsg_parse`` — API GraphQL entrega ids separados
    (``relator_id``, ``orgao_julgador_id``, ``classe_id``).
    """

    relator_id: str | int | None = None
    orgao_julgador_id: str | int | None = None
    classe: str | None = None
    classe_id: str | int | None = None
    tipo_decisao: str | None = None
    hash: str | None = None
