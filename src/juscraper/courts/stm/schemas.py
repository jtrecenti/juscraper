"""Schemas pydantic do raspador do STM."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from ...core.parse_utils import FORMATO_DATA_BR
from ...schemas import OutputCJSGBase, SearchBase
from ...schemas.mixins import (
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    OutputDataPublicacaoMixin,
    PaginasMixin,
    RetomadaMixin,
)
from ...utils.params import converter_intervalo_usuario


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


class InputListarSessoesSTM(PaginasMixin, DataJulgamentoMixin, RetomadaMixin):
    """Filtros aceitos por ``STMScraper.listar_sessoes`` / ``listar_sessoes_download``.

    ``data_julgamento_inicio`` / ``data_julgamento_fim`` recortam a data da
    sessão. O eproc aceita o intervalo aberto de um lado ou dos dois (sem
    data, todas as sessões); o lado que falta não é preenchido.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = FORMATO_DATA_BR

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    @model_validator(mode="before")
    @classmethod
    def _converter_datas(cls, dados: object) -> object:
        """Lê ``data_julgamento_*`` nos formatos de toda a biblioteca e as reescreve em ``DD/MM/AAAA``."""
        if not isinstance(dados, dict):
            return dados
        convertidos = dict(dados)
        try:
            converter_intervalo_usuario(convertidos, "data_julgamento", cls.BACKEND_DATE_FORMAT)
        except ValueError:
            # Com campo desconhecido, o ``extra_forbidden`` sai antes, como ``TypeError``, e a data espera.
            if dados.keys() <= cls.model_fields.keys():
                raise
            return dados
        return convertidos


class OutputListarSessoesSTM(BaseModel):
    """Colunas de ``STMScraper.listar_sessoes``, uma linha por sessão de julgamento.

    Reflete ``stm.listar_sessoes_parse.sessoes_parse_manager``. ``hora_inicio``
    fica nula na sessão que não começou; ``url_pauta`` e ``url_ata`` são os
    relatórios do eproc, nulos quando ele não os publica. As chaves do eproc
    sem coluna própria vão para ``outros_campos``.
    """

    id_sessao: str
    data_sessao: date | None = None
    hora_prevista: datetime | None = None
    hora_inicio: datetime | None = None
    orgao: str | None = None
    sigla_orgao: str | None = None
    tipo: str | None = None
    virtual: bool | None = None
    cod_status: str | None = None
    sala: str | None = None
    local: str | None = None
    presidente: str | None = None
    participantes: list[str] = []
    url_pauta: str | None = None
    url_ata: str | None = None
    id_orgao_julgador: str | None = None
    outros_campos: dict[str, Any] = {}

    model_config = ConfigDict(extra="allow")


class InputPautasSTM(RetomadaMixin):
    """Entrada de ``STMScraper.pautas`` / ``pautas_download``.

    ``id_sessao`` é um id ou qualquer coleção deles (a coluna ``id_sessao`` de
    ``listar_sessoes``), guardada como lista. O id fora da forma do eproc (30
    dígitos) vira linha ``entrada_invalida``, sem pedido.
    """

    id_sessao: list[Any]

    model_config = ConfigDict(extra="forbid")

    @field_validator("id_sessao", mode="before")
    @classmethod
    def _lista(cls, valor: object) -> object:
        if isinstance(valor, str):
            return [valor]
        if isinstance(valor, Iterable) and not isinstance(valor, (bytes, Mapping)):
            return list(valor)
        raise TypeError("id_sessao deve ser um id ou uma coleção de ids (a coluna id_sessao de listar_sessoes).")


class OutputPautasSTM(BaseModel):
    """Colunas de ``STMScraper.pautas``, uma linha por processo pautado.

    Reflete ``stm.pautas_parse.pautas_parse_manager``. ``processo`` sai no
    formato CNJ com máscara; ``ordem`` é a posição na pauta; ``sigilo``, o
    nível de sigilo do processo no eproc (``0`` sem sigilo). A sessão cuja
    consulta falhou sai numa linha com ``motivo_falha`` e os demais campos
    nulos.
    """

    id_sessao: Any
    ordem: int | None = None
    processo: str | None = None
    assunto: str | None = None
    sigilo: int | None = None
    sigla_orgao: str | None = None
    cod_status: str | None = None
    url_processo: str | None = None
    url_acompanhar: str | None = None
    id_item: str | None = None
    id_processo_eproc: str | None = None
    outros_campos: dict[str, Any] | None = None
    motivo_falha: str | None = None

    model_config = ConfigDict(extra="allow")
