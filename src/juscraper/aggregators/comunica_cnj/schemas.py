"""Schemas pydantic do ComunicaCNJ (``comunicaapi.pje.jus.br/api/v1/comunicacao``)."""
from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ...schemas import AutoChunkMixin, PaginasMixin, RetomadaMixin, TamanhoPagina
from ...utils.cnj import clean_cnj
from ...utils.params import informado

_DATA = "``DD/MM/AAAA``, ``AAAA-MM-DD`` ou ``date``. Cada limite pode ir sozinho."


class InputListarComunicacoesComunicaCNJ(PaginasMixin, AutoChunkMixin, RetomadaMixin):
    """Filtros de :meth:`ComunicaCNJScraper.listar_comunicacoes`; exige ``pesquisa`` ou ``numero_processo``."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    pesquisa: str = ""
    numero_processo: str | None = Field(
        default=None,
        description="CNJ, com ou sem máscara. O termo livre não acha as comunicações de um processo pelo "
        "número; este filtro acha.",
    )
    data_disponibilizacao_inicio: str | None = Field(default=None, description=_DATA)
    data_disponibilizacao_fim: str | None = Field(default=None, description=_DATA)
    # Medicao ao vivo em 29/11/2026 (``texto=resolucao``, disponibilizacao em
    # 03/11/2026): com ``itensPorPagina`` de 1 a 4 a API devolve 5 itens, os mesmos
    # do pedido de 5, e pagina com 5 itens (``itensPorPagina=2&pagina=2`` trouxe
    # os itens 6 a 10, identicos a ``itensPorPagina=5&pagina=2``). Com 6, devolve
    # 6. O tamanho abaixo de 5 nunca foi atendido como pedido: a contagem de
    # paginas e o deslocamento sairiam errados, por isso o schema o recusa.
    itens_por_pagina: TamanhoPagina = Field(default=100, ge=5, le=100, description="De 5 a 100.")

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )

    @model_validator(mode="after")
    def _exige_pesquisa_ou_numero(self) -> InputListarComunicacoesComunicaCNJ:
        """Recusa a busca sem termo e sem número, que a API atenderia sem filtro.

        Número sem dígitos iria como ``numeroProcesso=""``, e termo só com
        espaços como ``texto=   ``: as duas, uma consulta sem filtro.
        """
        if not informado(self.pesquisa) and not (self.numero_processo and clean_cnj(self.numero_processo)):
            raise ValueError(
                "ComunicaCNJScraper.listar_comunicacoes(): informe pesquisa, numero_processo ou os dois."
            )
        return self


class OutputListarComunicacoesComunicaCNJ(BaseModel):
    """Colunas observáveis em uma linha do DataFrame de :meth:`ComunicaCNJScraper.listar_comunicacoes`.

    A API devolve cada item com ``numero_processo`` (CNJ formatado) +
    diversos campos camelCase relativos ao tribunal de origem (``siglaTribunal``,
    ``nomeOrgao``, ``texto``, ``link``, ``dataDisponibilizacao``, etc.).
    A coluna minima garantida e ``numero_processo``; ``extra='allow'``
    propaga o restante do passthrough sem precisar enumerar campo a campo.
    """

    numero_processo: str

    model_config = ConfigDict(extra="allow")
