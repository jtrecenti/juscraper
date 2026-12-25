"""Schemas pydantic do raspador do STM."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Annotated, Any, ClassVar, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from juscraper.common.sob_demanda import pd, tipos_carregados

from ...common.celula import celula_vazia
from ...common.datas import FORMATO_DATA_BR, converter_intervalo_usuario
from ...common.identidade import ImpressaoNaIdentidade
from ...schemas import OutputCJSGBase, SearchBase, TabelaDeEntrada
from ...schemas.lote import IdsDoLote, Recusa
from ...schemas.mixins import (
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    OutputDataPublicacaoMixin,
    PaginasMixin,
    RetomadaMixin,
)

TipoModal = Literal["referencia_legislativa", "notas", "thesaurus"]
TIPOS_MODAL: tuple[TipoModal, ...] = ("referencia_legislativa", "notas", "thesaurus")
"""Os modais do acórdão, na ordem dos botões do portal: referência legislativa, notas e indexação (tesauro)."""


class InputCJSGSTM(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros de :meth:`STMScraper.cjsg`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    buscar_em: Literal["ementa", "inteiro_teor", "numero"] = Field(
        default="ementa",
        description="``inteiro_teor`` inclui a ementa; ``numero`` busca o número do processo, completo ou parcial.",
    )
    classe: str | None = Field(default=None, description="Como ``APELAÇÃO``.")
    relator: str | None = Field(default=None, description="Como ``CARLOS VUYK DE AQUINO``.")
    relator_acordao: str | None = None
    revisor: str | None = None
    assunto: str | None = Field(default=None, description="Como ``PECULATO``.")


class OutputCJSGSTM(OutputCJSGBase, OutputDataPublicacaoMixin):
    """Colunas de :meth:`STMScraper.cjsg`."""

    id_documento: str | None = None
    classe: str | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    revisor: str | None = None
    assunto: str | None = None
    data_autuacao: date | None = None
    url_inteiro_teor: str | None = None
    modais: list[str] | None = None
    """Tipos dos modais que o painel do acórdão oferece, na ordem do portal; ver ``baixar_modais``."""


class InputBaixarInteirosTeoresSTM(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`STMScraper.baixar_inteiros_teores`."""

    cjsg: TabelaDeEntrada

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarInteirosTeoresSTM(OutputCJSGSTM):
    """Colunas de :meth:`STMScraper.baixar_inteiros_teores`: as do :class:`OutputCJSGSTM`, o PDF e o motivo."""

    caminho_inteiro_teor: str | None = None
    motivo_falha: str | None = None


class AcordaoComModais(BaseModel):
    """Um acórdão da entrada de :meth:`STMScraper.baixar_modais`."""

    # ``id_documento`` vem como na entrada, sem os espaços das pontas, e a célula
    # vazia vira ``None``; o id fora da forma do portal vira linha
    # ``entrada_invalida``, sem pedido. ``modais`` é a coluna de mesmo nome do
    # ``cjsg``; ``None`` quando a entrada não a traz (lista de ids), e então
    # todos os tipos pedidos são baixados.

    id_documento: Any
    modais: list[str] | None = None

    model_config = ConfigDict(extra="forbid")


def _modais_da_celula(valor: object) -> list[str] | None:
    """A célula ``modais`` do DataFrame: lista (ou array, da pasta de retomada) vira lista; o resto, ``None``."""
    if isinstance(valor, str) or not isinstance(valor, Iterable):
        return None
    return [str(tipo) for tipo in valor]


def _celula(valor: object) -> object:
    """O id da entrada como valor do Python: o texto sem os espaços das pontas, a célula vazia como ``None``.

    A célula vazia é a de :func:`~juscraper.common.celula.celula_vazia`, também
    o texto em branco; o escalar do numpy (a célula de uma coluna de números)
    vira o do Python.
    """
    if isinstance(valor, str):
        return valor.strip() or None
    if isinstance(valor, tipos_carregados("numpy", "generic")):
        valor = cast("Any", valor).item()
    return None if celula_vazia(valor) else valor


def _ids_do_portal(campo: str, origem: str) -> IdsDoLote:
    """Um id ou uma coleção deles (a coluna ``campo`` de ``origem``), com a célula vazia como ``None``.

    Os itens não são conferidos aqui: o id fora da forma vira linha ``entrada_invalida``, sem pedido.
    """
    recusa = Recusa(f"{campo} deve ser um id ou uma coleção de ids (a coluna {campo} de {origem})", coluna=campo)
    return IdsDoLote(str | None, recusa=recusa, item=_celula)


def _acordao(item: object) -> object:
    """O item da entrada como :class:`AcordaoComModais`; o dicionário e o próprio modelo seguem para o pydantic."""
    if isinstance(item, (Mapping, AcordaoComModais)):
        return item
    return {"id_documento": _celula(item), "modais": None}


def _acordaos_da_tabela(tabela: pd.DataFrame) -> list[Any]:
    """O DataFrame do ``cjsg`` como a lista de acórdãos: ``id_documento`` e, se houver, ``modais``."""
    if tabela.shape == (0, 0):
        return []
    if "id_documento" not in tabela.columns:
        raise ValueError("O DataFrame de baixar_modais precisa da coluna id_documento (a do cjsg).")
    modais: Iterable[object] = tabela["modais"] if "modais" in tabela.columns else [None] * len(tabela)
    return [
        {"id_documento": _celula(id_documento), "modais": _modais_da_celula(celula)}
        for id_documento, celula in zip(tabela["id_documento"], modais, strict=True)
    ]


class InputBaixarModaisSTM(RetomadaMixin):
    """Filtros de :meth:`STMScraper.baixar_modais`."""

    # O que não é DataFrame, id nem coleção (também o dicionário e os bytes) levanta ValidationError.
    acordaos: Annotated[
        list[AcordaoComModais],
        IdsDoLote(str, recusa=None, item=_acordao, tabela=_acordaos_da_tabela),
    ]
    tipos: list[TipoModal] | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("tipos")
    @classmethod
    def _normalizar_tipos(cls, valor: list[TipoModal] | None) -> list[TipoModal] | None:
        if valor is None:
            return None
        if not valor:
            raise ValueError("tipos vazio não pede modal nenhum; use None para os três.")
        # Na ordem de TIPOS_MODAL, sem repetição, e os três como None: mesma coleta, mesma identidade na retomada.
        tipos = [tipo for tipo in TIPOS_MODAL if tipo in valor]
        return None if len(tipos) == len(TIPOS_MODAL) else tipos


class OutputBaixarModaisSTM(BaseModel):
    """Colunas de :meth:`STMScraper.baixar_modais`."""

    id_documento: Any
    tipo: str
    texto: str | None = None
    html: str | None = None
    vazio: bool | None = None
    motivo_falha: str | None = None

    model_config = ConfigDict(extra="allow")


class InputListarProcessosSTM(SearchBase, RetomadaMixin):
    """Filtros de :meth:`STMScraper.listar_processos`."""

    meio: Literal["ELETRÔNICO", "FÍSICO"] | None = None
    cjm: str | None = Field(
        default=None, description="Nome inteiro, como ``4ª CIRCUNSCRIÇÃO JUDICIÁRIA MILITAR - MG``."
    )
    orgao: str | None = Field(
        default=None,
        description="Como ``AUDITORIA DA 10ª CJM``, sem o `` - UF`` que a coluna ``orgao`` traz nas Auditorias.",
    )
    conselho: str | None = Field(default=None, description="Como ``CONSELHO PERMANENTE DE JUSTIÇA - EXÉRCITO``.")
    classe: str | None = Field(default=None, description="Como ``DESERÇÃO DE PRAÇA``.")
    assunto: str | None = None
    situacao: str | None = Field(default=None, description="Como ``ARQUIVADO``.")


class OutputListarProcessosSTM(BaseModel):
    """Colunas de :meth:`STMScraper.listar_processos`."""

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
    data_autuacao: date | None = None
    data_hora_autuacao: datetime | None = None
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
    outros_campos: dict[str, list[str]] = {}
    id_processo: str | None = None
    url_processo: str | None = None

    model_config = ConfigDict(extra="allow")


class InputMovimentacoesSTM(RetomadaMixin):
    """Filtros de :meth:`STMScraper.movimentacoes`."""

    id_processo: Annotated[list[Any], _ids_do_portal("id_processo", "listar_processos"), ImpressaoNaIdentidade()]

    model_config = ConfigDict(extra="forbid")


class OutputMovimentacoesSTM(BaseModel):
    """Colunas de :meth:`STMScraper.movimentacoes`."""

    id_processo: Any
    ordem: int | None = None
    data: date | None = None
    data_hora: datetime | None = None
    descricao: str | None = None
    complemento: str | None = None
    url_documento: str | None = None
    vazio: bool = False
    motivo_falha: str | None = None

    model_config = ConfigDict(extra="allow")


class InputListarSessoesSTM(PaginasMixin, DataJulgamentoMixin, RetomadaMixin):
    """Filtros de :meth:`STMScraper.listar_sessoes`."""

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
    """Colunas de :meth:`STMScraper.listar_sessoes`."""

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
    """Filtros de :meth:`STMScraper.pautas`."""

    id_sessao: Annotated[list[Any], _ids_do_portal("id_sessao", "listar_sessoes"), ImpressaoNaIdentidade()]

    model_config = ConfigDict(extra="forbid")


class OutputPautasSTM(BaseModel):
    """Colunas de :meth:`STMScraper.pautas`."""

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
    outros_campos: dict[str, Any] = {}
    motivo_falha: str | None = None

    model_config = ConfigDict(extra="allow")
