"""Schemas pydantic do raspador do STM."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Any, ClassVar, Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, field_validator

from ...schemas import OutputCJSGBase, SearchBase
from ...schemas.mixins import DataJulgamentoMixin, DataPublicacaoMixin, OutputDataPublicacaoMixin, RetomadaMixin


class InputCJSGSTM(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros aceitos por ``STMScraper.cjsg`` / ``cjsg_download``.

    ``buscar_em`` é o seletor da caixa de busca do portal. Os demais filtros são
    os da coluna "Filtrar por" e casam com o valor exato que o portal exibe,
    em maiúsculas (``"APELAÇÃO"``, ``"CARLOS VUYK DE AQUINO"``).

    O portal filtra datas por intervalo só na pesquisa avançada. Com
    ``data_julgamento_*`` ou ``data_publicacao_*``, a busca vai por ela, que
    procura ``pesquisa`` como expressão exata, sem os operadores da busca
    simples, e aceita ``pesquisa`` vazia.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    buscar_em: Literal["ementa", "inteiro_teor", "numero"] = "ementa"
    classe: str | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    revisor: str | None = None
    assunto: str | None = None


class OutputCJSGSTM(OutputCJSGBase, OutputDataPublicacaoMixin):
    """Colunas de uma linha do DataFrame de ``STMScraper.cjsg``.

    Reflete ``stm.parse.cjsg_parse_manager``. Só ``processo``, ``classe``,
    ``relator`` e ``data_julgamento`` vêm em todo documento; os demais campos
    ficam vazios quando o portal não os publica.
    """

    id_documento: str | None = None
    classe: str | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    revisor: str | None = None
    assunto: str | None = None
    data_autuacao: date | str | None = None
    url_inteiro_teor: str | None = None


class InputListarProcessosSTM(SearchBase, RetomadaMixin):
    """Filtros aceitos por ``STMScraper.listar_processos`` / ``listar_processos_download``.

    ``pesquisa`` é o número do processo, completo ou parcial; vazia, lista o
    que os filtros selecionam (sem filtro, o portal inteiro). Os filtros são
    os da coluna "Filtrar por" da aba de processos e casam com o valor exato
    que o portal exibe, em maiúsculas (``"AUDITORIA DA 5ª CJM"``,
    ``"ARQUIVADO"``).
    """

    meio: Literal["ELETRÔNICO", "FÍSICO"] | None = None
    cjm: str | None = None
    orgao: str | None = None
    conselho: str | None = None
    classe: str | None = None
    assunto: str | None = None
    situacao: str | None = None


class OutputListarProcessosSTM(BaseModel):
    """Colunas de uma linha do DataFrame de ``STMScraper.listar_processos``.

    Reflete ``stm.listar_processos_parse.processos_parse_manager``. ``processo``,
    ``classe``, ``orgao``, ``meio`` e ``situacao`` vêm em todo processo; os
    demais campos da capa só quando o portal os publica (``relator`` e
    ``revisor`` nos do STM, ``juiz`` e ``conselho`` nos das Auditorias,
    ``data_autuacao`` nos eletrônicos e em parte dos em papel).
    """

    processo: str
    classe: str | None = None
    orgao: str | None = None
    meio: str
    conselho: str | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    revisor: str | None = None
    juiz: str | None = None
    situacao: str | None = None
    data_autuacao: datetime | None = None
    data_crime: str | None = None
    decisao: str | None = None
    observacao: str | None = None
    autos_findos: str | None = None
    origem: str | None = None
    cidade_origem: str | None = None
    encarregado: str | None = None
    requerente: str | None = None
    requerido: str | None = None
    titulo: str | None = None
    assunto: list[str] = []
    partes: list[dict[str, Any]] = []
    representantes: list[dict[str, Any]] = []
    feitos_relacionados: list[dict[str, Any]] = []
    outros_campos: dict[str, Any] | None = None
    id_processo: str | None = None
    url_processo: str | None = None

    model_config = ConfigDict(extra="allow")


class InputMovimentacoesSTM(RetomadaMixin):
    """Entrada de ``STMScraper.movimentacoes`` / ``movimentacoes_download``.

    ``id_processo`` é um id ou qualquer coleção deles (lista, a coluna
    ``id_processo`` de ``listar_processos``), guardada como lista. Os itens não
    são conferidos aqui: o id fora da forma do portal, como a célula vazia de
    um processo eletrônico, vira linha ``entrada_invalida``, sem pedido.
    """

    id_processo: list[Any]

    model_config = ConfigDict(extra="forbid")

    @field_validator("id_processo", mode="before")
    @classmethod
    def _lista(cls, valor: object) -> object:
        if isinstance(valor, str):
            return [valor]
        if isinstance(valor, Iterable) and not isinstance(valor, (bytes, Mapping)):
            # A célula vazia (``None``, ``NaN``, ``pd.NA``) vira ``None``: ``pd.NA`` não vai para o manifesto.
            return [None if not isinstance(item, str) and pd.isna(item) else item for item in valor]
        raise TypeError("id_processo deve ser um id ou uma coleção de ids (a coluna id_processo de listar_processos).")


class OutputMovimentacoesSTM(BaseModel):
    """Colunas de ``STMScraper.movimentacoes``, uma linha por movimentação.

    Reflete ``stm.movimentacoes_parse.movimentacoes_parse_manager``. O
    processo sem movimentação (ou cuja resposta continuou vazia na segunda
    rodada) sai numa linha com ``vazio`` ``True``; o que falhou, numa linha
    com ``motivo_falha``. Nessas linhas, ``ordem`` e ``data`` saem nulos.
    ``ordem`` conta de 1 a partir da movimentação mais recente, a primeira do
    portal; ``complemento`` traz as quebras de linha do portal como fim de linha, e
    ``url_documento`` o PDF anexado à movimentação, quando há.
    """

    id_processo: Any
    ordem: int | None = None
    data: datetime | None = None
    descricao: str | None = None
    complemento: str | None = None
    url_documento: str | None = None
    vazio: bool = False
    motivo_falha: str | None = None

    model_config = ConfigDict(extra="allow")
