"""Pydantic schemas for the ComunicaCNJ aggregator.

A API publica em https://comunicaapi.pje.jus.br/api/v1/comunicacao aceita
filtros opcionais por intervalo de data de disponibilizacao em formato ISO
(``YYYY-MM-DD``). Datas em formato brasileiro (``DD/MM/YYYY``) sao convertidas
no client antes de instanciar o schema.
"""
from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ...schemas import AutoChunkMixin, DataConvertida, PaginasMixin, RetomadaMixin, TamanhoPagina
from ...utils.cnj import clean_cnj
from ...utils.params import informado


class InputListarComunicacoesComunicaCNJ(PaginasMixin, AutoChunkMixin, RetomadaMixin):
    """Filtros aceitos por :meth:`ComunicaCNJScraper.listar_comunicacoes`.

    Campos:
        pesquisa: Termo livre buscado no texto da comunicacao (parametro
            ``texto`` da API). ``""`` omite o parametro; opcional quando
            ``numero_processo`` e passado.
        numero_processo: Numero CNJ, com ou sem formatacao (parametro
            ``numeroProcesso`` da API, enviado so com os digitos). O termo
            livre nao encontra as comunicacoes de um processo pelo numero;
            este filtro encontra. Opcional quando ``pesquisa`` e passado.
        data_disponibilizacao_inicio: Limite inferior de
            ``dataDisponibilizacao``, ISO ``YYYY-MM-DD``. Opcional.
        data_disponibilizacao_fim: Limite superior de
            ``dataDisponibilizacao``, ISO ``YYYY-MM-DD``. Opcional.
        itens_por_pagina: Quantos resultados por requisicao (5-100). Default
            100 para minimizar round-trips. Abaixo de 5, a API serve 5 por
            pagina assim mesmo, e o schema recusa o valor.
        auto_chunk: Com ``paginas=None``, divide por data de disponibilizacao
            a busca cuja contagem para no teto de 10000 (default ``True``).

    Pelo menos um de ``pesquisa`` e ``numero_processo`` e exigido; o
    ``numero_processo`` sem digitos conta como ausente.

    Os nomes ``data_inicio``/``data_fim`` ficaram **fora** do canonico de
    proposito: o ComunicaCNJ filtra por data de disponibilizacao, e o nome
    explicito diz qual data e.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    pesquisa: str = ""
    numero_processo: str | None = None
    data_disponibilizacao_inicio: DataConvertida = None
    data_disponibilizacao_fim: DataConvertida = None
    # Medicao ao vivo em 29/11/2026 (``texto=resolucao``, disponibilizacao em
    # 03/11/2026): com ``itensPorPagina`` de 1 a 4 a API devolve 5 itens, os mesmos
    # do pedido de 5, e pagina com 5 itens (``itensPorPagina=2&pagina=2`` trouxe
    # os itens 6 a 10, identicos a ``itensPorPagina=5&pagina=2``). Com 6, devolve
    # 6. O tamanho abaixo de 5 nunca foi atendido como pedido: a contagem de
    # paginas e o deslocamento sairiam errados, por isso o schema o recusa.
    itens_por_pagina: TamanhoPagina = Field(default=100, ge=5, le=100)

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
