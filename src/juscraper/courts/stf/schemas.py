"""Schemas da busca de decisões e das peças do STF."""
from __future__ import annotations

from typing import Annotated, Any, ClassVar, Literal, Self

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from ...common.identidade import ImpressaoNaIdentidade
from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    NoneUsaOPadrao,
    OutputCJSGBase,
    PaginasMixin,
    RetomadaMixin,
    SemItemVazio,
    TamanhoPagina,
)
from ...schemas.lote import IdsDoLote, Recusa
from ...schemas.mixins import OutputDataPublicacaoMixin, OutputRelatoriaMixin

MAX_TAMANHO_PAGINA = 250
"""Acima disso a API responde 403 "Excedido o limite de 250 documentos por consulta"."""


class _InputFiltrosSTF(DataJulgamentoMixin, DataPublicacaoMixin):
    """Filtros comuns a :meth:`STFScraper.listar_decisoes` e :meth:`STFScraper.contar_decisoes`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d%m%Y"  # as datas vão à API em ``ddMMyyyy``

    # Sem termo, a busca vai com ``"*"``, que traz tudo o que os filtros selecionam.
    pesquisa: NoneUsaOPadrao[str] = "*"
    base: Literal["decisoes", "acordaos"] = Field(default="decisoes", description="``decisoes`` são as monocráticas.")
    classe: Annotated[str | list[str] | None, SemItemVazio] = Field(
        default=None, description="Sigla da classe, como ``Rcl``."
    )
    buscar_em: BuscarEm = Field(
        default="ementa",
        description="``ementa`` busca nos campos padrão do portal (ementa, texto da decisão, indexação, partes), "
        "sem o inteiro teor; ``inteiro_teor`` soma o inteiro teor, que o STF só tem, em regra, dos acórdãos "
        "julgados de 2012 em diante.",
    )

    model_config = ConfigDict(extra="forbid")


class InputListarDecisoesSTF(PaginasMixin, RetomadaMixin, _InputFiltrosSTF):
    """Filtros de :meth:`STFScraper.listar_decisoes`."""

    tamanho_pagina: TamanhoPagina = Field(
        default=MAX_TAMANHO_PAGINA, le=MAX_TAMANHO_PAGINA, description="O máximo é o limite da API."
    )
    # Desligado por padrão: em 24/12/2026, três páginas de 250 acórdãos passaram de 1,7 a 2,4 MB para 10 a 16 MB.
    incluir_inteiro_teor: StrictBool = Field(
        default=False,
        description="Traz o texto inteiro de cada acórdão na coluna ``inteiro_teor``, com os mesmos pedidos e "
        "respostas cerca de seis vezes maiores. Só com ``base='acordaos'``: o das monocráticas já vem em "
        "``decisao_texto``.",
    )

    @model_validator(mode="after")
    def _inteiro_teor_so_dos_acordaos(self) -> Self:
        if self.incluir_inteiro_teor and self.base != "acordaos":
            raise ValueError(
                "incluir_inteiro_teor=True só vale com base='acordaos'; o texto inteiro das decisões monocráticas "
                "já vem na coluna decisao_texto."
            )
        return self


class InputContarDecisoesSTF(_InputFiltrosSTF):
    """Filtros de :meth:`STFScraper.contar_decisoes`: os da listagem, sem paginação nem ``retomada``."""


class OutputListarDecisoesSTF(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`STFScraper.listar_decisoes`, mais o resto do ``_source`` da API (``extra="allow"``)."""

    classe: str | None = None
    base: str | None = None
    decisao_texto: str | None = None
    inteiro_teor: str | None = None
    inteiro_teor_url: str | None = None


class OutputContarDecisoesSTF(BaseModel):
    """Colunas de :meth:`STFScraper.contar_decisoes`."""

    faceta: str
    valor: str | None = None
    n: int

    model_config = ConfigDict(extra="allow")


def _dica_do_incidente_solto(valor: object) -> str:
    """A saída para o incidente passado como número, sem lista."""
    return f'; passe como texto ("{valor}") ou numa lista' if isinstance(valor, int) else ""


class InputListarPecasSTF(RetomadaMixin):
    """Filtros de :meth:`STFScraper.listar_pecas`."""

    # Os itens não são conferidos aqui: o que não é processo vira linha ``entrada_invalida``, sem pedido.
    processos: Annotated[
        list[Any],
        IdsDoLote(
            str | int | None,
            recusa=Recusa(
                "processos deve ser um processo (classe e número, ou o incidente) ou uma coleção deles",
                coluna="processo",
                dica=_dica_do_incidente_solto,
            ),
        ),
        ImpressaoNaIdentidade(),
    ]

    model_config = ConfigDict(extra="forbid")


class OutputListarPecasSTF(BaseModel):
    """Colunas de :meth:`STFScraper.listar_pecas`."""

    processo: str | None = None
    incidente: str | None = None
    grupo: str | None = None
    titulo: str | None = None
    situacao: Literal["disponivel", "excluida", "indisponivel"] | None = None
    id_peca: str | None = None
    url_peca: str | None = None
    motivo_falha: str | None = None

    model_config = ConfigDict(extra="allow")


class InputBaixarPecasSTF(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`STFScraper.baixar_pecas`."""

    pecas: pd.DataFrame

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarPecasSTF(OutputListarPecasSTF):
    """Colunas de :meth:`STFScraper.baixar_pecas`: as do :class:`OutputListarPecasSTF` e o PDF."""

    caminho_peca: str | None = None
