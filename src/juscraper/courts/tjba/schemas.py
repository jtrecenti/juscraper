"""Schemas do ``cjsg`` do TJBA, na API GraphQL."""
from __future__ import annotations

from numbers import Integral
from typing import Annotated, ClassVar, Literal

from pydantic import BeforeValidator, Field, StrictInt, field_validator, model_validator

from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...schemas import (
    AutoChunkMixin,
    CountOnlyMixin,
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
from ...schemas.cjsg import Instancia, InstanciasMixin, TipoDaDecisao, exigir_alguma_ligada
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJBAScraper``.
OrdenadoPor = Literal["dataPublicacao", "relevancia"]


def _solto_vira_lista(valor: object) -> object:
    itens = [valor] if isinstance(valor, (Integral, str)) else valor
    if not isinstance(itens, list):
        return itens
    # O id tirado de uma coluna vem em ``numpy.int64``, que o ``StrictInt`` recusa.
    return [int(i) if not isinstance(i, bool) and isinstance(i, Integral) else i for i in itens]


# O id ou o nome, solto ou em lista. Fica como o usuário o deu, e a pasta de ``retomada`` começada com os ids continua:
# o download leva cada um ao id da lista do portal (``download.conferir_opcoes``).
_IdOuNome = Annotated[
    list[StrictInt | str] | None,  # sem StrictInt, ``classe=True`` viraria o id 1
    BeforeValidator(_solto_vira_lista, json_schema_input_type=int | str | list[int | str] | None),
    SemItemVazio,
]


class InputCJSGTJBA(SearchBase, InstanciasMixin, DataPublicacaoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJBAScraper.cjsg`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    numero_recurso: str | None = Field(default=None, description="Número do processo ou do recurso.")
    orgaos: _IdOuNome = Field(
        default=None,
        description=f"Id do órgão julgador, como na coluna ``orgao_julgador_id``, ou nome, {PELO_NOME_DA_OPCAO}, como "
        "na coluna ``orgao_julgador``; um ou vários, conferidos na lista do portal antes da busca. O nome que o portal "
        "repete no 2º grau e nas turmas recursais leva os dois.",
    )
    # O GraphQL compara ``relatores`` com o nome exato; o id devolve 0 resultados sem erro (17/12/2026). O
    # download leva cada nome ao da lista de relatores do portal (``download.conferir_opcoes``).
    relatores: NomeOuLista = Field(
        default=None,
        description=f"Nome do relator, como na coluna ``relator``, {PELO_NOME_DA_OPCAO} na lista de relatores do "
        "portal, conferida antes da busca; vai à busca como a lista o escreve. O id levanta ``ValidationError``.",
    )
    classe: _IdOuNome = Field(
        default=None,
        description=f"Id da classe, como na coluna ``classe_id``, ou nome, {PELO_NOME_DA_OPCAO}, como na coluna "
        "``classe``; uma ou várias, conferidas na lista do portal antes da busca. ``Apelação`` leva a cível (198) e a "
        "criminal (417), que têm o mesmo nome.",
    )
    tipo_acordaos: bool = Field(
        default=True,
        description="``False`` traz só o que o portal rotula de ``DECISAO_MONOCRATICA`` em ``tipo_decisao_portal``. "
        "O padrão traz os acórdãos, as decisões do SAJ, que têm esse rótulo mesmo sendo acórdãos, e, na busca sem "
        "termo, também as monocráticas do PJe.",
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
    tipo_decisao: TipoDaDecisao | None = None
    tipo_decisao_portal: str | None = None
    instancia: Instancia | None = None
    hash: str | None = None
    inteiro_teor: str | None = None


class InputBaixarAcordaosTJBA(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJBAScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJBA(OutputBaixarAcordaosBase, OutputCJSGTJBA):
    """Colunas de :meth:`TJBAScraper.baixar_acordaos`: as do :class:`OutputCJSGTJBA`, o arquivo e o motivo."""
