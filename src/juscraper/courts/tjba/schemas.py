"""Schemas do ``cjsg`` do TJBA, na API GraphQL."""
from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import Field, field_validator, model_validator

from ...common.opcoes import PELO_NOME_DA_OPCAO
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
from ...schemas.cjsg import exigir_alguma_ligada
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJBAScraper``.
OrdenadoPor = Literal["dataPublicacao", "relevancia"]


class InputCJSGTJBA(SearchBase, DataPublicacaoMixin, AutoChunkMixin, RetomadaMixin):
    """Filtros de :meth:`TJBAScraper.cjsg`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    numero_recurso: str | None = Field(default=None, description="Número do processo ou do recurso.")
    orgaos: Annotated[list | None, SemItemVazio] = Field(
        default=None, description="Ids de órgão julgador, como na coluna ``orgao_julgador_id``."
    )
    # O GraphQL compara ``relatores`` com o nome exato; o id devolve 0 resultados sem erro (17/12/2026). O
    # download leva cada nome ao da lista de relatores do portal (``download.conferir_relatores``).
    relatores: NomeOuLista = Field(
        default=None,
        description=f"Nome do relator, como na coluna ``relator``, {PELO_NOME_DA_OPCAO} na lista de relatores do "
        "portal, conferida antes da busca; vai à busca como a lista o escreve. O id levanta ``ValidationError``.",
    )
    classe: Annotated[list | None, SemItemVazio] = Field(
        default=None, description="Ids de classe, como na coluna ``classe_id``."
    )
    segundo_grau: bool = Field(
        default=True,
        description="``False`` deixa de fora as Câmaras. Com ``turmas_recursais=False``, levanta ``ValidationError``.",
    )
    turmas_recursais: bool = Field(
        default=True,
        description="``False`` deixa de fora as Turmas Recursais. Com ``segundo_grau=False``, levanta "
        "``ValidationError``.",
    )
    tipo_acordaos: bool = Field(
        default=True,
        description="``False`` traz só o que o portal rotula de ``DECISAO_MONOCRATICA`` em ``tipo_decisao``. O padrão "
        "traz os acórdãos, as decisões do SAJ, que têm esse rótulo mesmo sendo acórdãos, e, na busca sem termo, "
        "também as monocráticas do PJe.",
    )
    tipo_decisoes_monocraticas: bool = Field(
        default=True,
        description="``False`` traz só o que o portal rotula de ``ACORDAO``. Tira também as decisões do SAJ (Câmaras, "
        "publicadas de 2012 a junho de 2022), rotuladas de monocráticas mesmo sendo acórdãos, com "
        "``AcordaosDoSajForaWarning`` quando o período as alcança. Com ``tipo_acordaos=False``, levanta "
        "``ValidationError``. Na busca com termo, ``True`` não traz as monocráticas do PJe: para tê-las, "
        "``tipo_acordaos=False``.",
    )
    # Valores do seletor "Ordenar por" do portal; outro valor dá erro interno no GraphQL.
    ordenado_por: OrdenadoPor = "dataPublicacao"
    # Medido em 25/12/2026, em "dano moral", a busca de texto mais pesado: 10 decisoes dao 0,4 MB; 100, 4 MB; 250,
    # 11 MB em 23 s; 500, 22 MB em 37 s; e 1.000, 44 MB em 62 s. O primeiro byte vem em ate 4 s em todos.
    tamanho_pagina: TamanhoPagina = Field(
        default=250,
        description="Decisões por página. O padrão poupa pedidos ao portal; para uma amostra pequena, use um valor "
        "menor com ``paginas=1``. Acima de 500, a página pode passar de 20 MB.",
    )

    @model_validator(mode="after")
    def _alguma_instancia(self) -> InputCJSGTJBA:
        # Como nos tipos de decisao: em junho de 2025, as duas desligadas deram as mesmas 34.961 decisoes que as duas
        # ligadas, e 3.185 com "dano moral" (25/12/2026).
        exigir_alguma_ligada(
            "as decisões das duas instâncias", segundo_grau=self.segundo_grau, turmas_recursais=self.turmas_recursais
        )
        return self

    @model_validator(mode="after")
    def _algum_tipo_de_decisao(self) -> InputCJSGTJBA:
        # Com as duas opcoes desligadas, o portal ignora ambas e devolve o mesmo que com as duas ligadas: em junho de
        # 2016 e de 2025, com e sem termo, os totais foram iguais (25/12/2026).
        exigir_alguma_ligada(
            "acórdãos e monocráticas",
            tipo_acordaos=self.tipo_acordaos,
            tipo_decisoes_monocraticas=self.tipo_decisoes_monocraticas,
        )
        return self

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
    inteiro_teor: str | None = None


class InputBaixarAcordaosTJBA(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJBAScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJBA(OutputBaixarAcordaosBase, OutputCJSGTJBA):
    """Colunas de :meth:`TJBAScraper.baixar_acordaos`: as do :class:`OutputCJSGTJBA`, o arquivo e o motivo."""
