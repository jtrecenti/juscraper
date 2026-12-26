"""Schemas pydantic do agregador ComunicaCNJ.

A API pública em https://comunicaapi.pje.jus.br/api/v1/comunicacao aceita
filtros opcionais pelo intervalo de data de disponibilização, em ISO
(``YYYY-MM-DD``). As datas no formato brasileiro (``DD/MM/YYYY``) são
convertidas no cliente antes de instanciar o schema.
"""
from __future__ import annotations

from typing import Annotated, ClassVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ...common.cnj import clean_cnj
from ...schemas import AutoChunkMixin, DataConvertida, PaginasMixin, RetomadaMixin, TamanhoPagina
from ...schemas.cjsg import informado


class InputListarComunicacoesComunicaCNJ(PaginasMixin, AutoChunkMixin, RetomadaMixin):
    """Filtros de :meth:`ComunicaCNJScraper.listar_comunicacoes`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    pesquisa: str = ""  # ``""`` omite o parâmetro ``texto``
    numero_processo: str | None = Field(
        default=None,
        description="Com ou sem máscara; vai à API (``numeroProcesso``) só com os dígitos. Para as comunicações "
        "de um processo, use este filtro: o termo livre não acha o processo pelo número. Obrigatório sem "
        "``pesquisa``; sem dígitos, conta como ausente.",
    )
    sigla_tribunal: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None = Field(
        default=None,
        description='Sigla do tribunal de origem, como a coluna ``siglaTribunal`` a traz (``"TRT2"``, '
        '``"TJSP"``); vai à API como ``siglaTribunal``. Restringe a busca e não dispensa ``pesquisa`` nem '
        "``numero_processo``.",
    )
    # O nome diz a data: o ComunicaCNJ filtra pela disponibilização, e não pela de julgamento.
    data_disponibilizacao_inicio: DataConvertida = None
    data_disponibilizacao_fim: DataConvertida = None
    # Medicao ao vivo em 29/11/2026 (``texto=resolucao``, disponibilizacao em
    # 03/11/2026): com ``itensPorPagina`` de 1 a 4 a API devolve 5 itens, os mesmos
    # do pedido de 5, e pagina com 5 itens (``itensPorPagina=2&pagina=2`` trouxe
    # os itens 6 a 10, identicos a ``itensPorPagina=5&pagina=2``). Com 6, devolve
    # 6. O tamanho abaixo de 5 nunca foi atendido como pedido: a contagem de
    # paginas e o deslocamento sairiam errados, por isso o schema o recusa.
    # O teto de 1.000 é nosso: a API atendeu em 25/12/2026 (4,2 s, com 19,5 MB), e
    # o seu cabeçalho limita o número de pedidos (``X-RateLimit-Limit: 20``).
    itens_por_pagina: TamanhoPagina = Field(
        default=1000, ge=5, le=1000, description="Abaixo de 5, a API serve 5 por página assim mesmo."
    )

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
    """Colunas de :meth:`ComunicaCNJScraper.listar_comunicacoes`."""

    processo: str  # o ``numero_processo`` da API, no formato CNJ
    classe: str | None = None  # o ``nomeClasse`` da API
    orgao_julgador: str | None = None  # o ``nomeOrgao`` da API

    model_config = ConfigDict(extra="allow")  # as demais chaves de ``items`` passam como vieram
