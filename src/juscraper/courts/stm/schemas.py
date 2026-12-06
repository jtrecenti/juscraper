"""Schemas pydantic do raspador do STM."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict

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
