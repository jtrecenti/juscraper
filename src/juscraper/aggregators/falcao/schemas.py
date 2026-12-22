"""Schemas pydantic do Falcão, a Jurisprudência Nacional da Justiça do Trabalho (``/no-auth/pesquisa``)."""
from __future__ import annotations

from datetime import date
from typing import Annotated, ClassVar

from pydantic import ConfigDict, Field, ValidationInfo, field_validator, model_validator

from ...schemas import AutoChunkMixin, InteiroSemBool, OutputCJSGBase, RetomadaMixin, SearchBase, SemItemVazio

# ``dataFim`` sem ``dataInicio`` devolve HTTP 400 (``For input string: ""``,
# visto em 16/11/2026); ``dataInicio`` sozinho funciona. Quando so o limite
# superior e pedido, este piso vai como ``dataInicio``.
#
# Nao usa ``fill_open_ended_dates`` (``utils/params.py``) de proposito: ele
# tambem preenche o fim com a data de hoje, que mudaria a identidade do
# checkpoint a cada dia, e avisa a cada chamada. 1900-01-01 e o valor
# conferido ao vivo. Mora no schema, que o confere; o download o importa daqui.
DATA_INICIO_PISO_DATE = date(1900, 1, 1)  # Em ``date``, o piso da divisão por data.
DATA_INICIO_PISO = DATA_INICIO_PISO_DATE.isoformat()

# Texto CSV ou lista; o download junta a lista em CSV, que o backend parte na vírgula.
FiltroCsv = Annotated[str | list[str] | None, SemItemVazio]
_CSV = "Um valor, valores separados por vírgula ou lista."
_DATA = "``DD/MM/AAAA``, ``AAAA-MM-DD`` ou ``date``. O backend filtra pela data de juntada."

COLECOES: tuple[str, ...] = (
    "acordaos",
    "sentencas",
    "decisoesmonocraticas",
    "precedentes",
    "recursorevista",
)
"""Colecoes aceitas pelo parametro ``colecao`` da API ``/no-auth/pesquisa``."""

ORDENACOES: tuple[str, ...] = (
    "mais_relevante",
    "mais_recente",
    "menos_recente",
)
"""Valores aceitos pelo parametro ``ordenacao`` (default do backend: relevancia)."""

TAMANHOS_PERMITIDOS: tuple[int, ...] = (5, 10)
"""Tamanhos de pagina que o backend libera para usuario nao autenticado."""


class InputListarDecisoesFalcao(SearchBase, AutoChunkMixin, RetomadaMixin):
    """Filtros de :meth:`FalcaoScraper.listar_decisoes`.

    Os nomes do juscraper viram os do backend (``nomeRelator``,
    ``classeProcesso``...) em :func:`juscraper.aggregators.falcao.download.build_pesquisa_params`.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    colecao: str = Field(
        default="acordaos",
        description=f"Uma de {', '.join(f'``{c}``' for c in COLECOES)}. ``precedentes`` traz enunciados "
        "(súmulas, OJs), não decisões.",
    )
    # Sem o ``ge=1`` de ``TamanhoPagina``: ``0`` cairia no "≥ 1" generico antes
    # de ``_validar_tamanho``, que lista os valores aceitos.
    tamanho_pagina: InteiroSemBool = Field(default=10, description="Só 5 ou 10 sem login no portal.")
    tribunais: FiltroCsv = Field(default=None, description=f"Siglas, como ``TST`` ou ``TRT3``. {_CSV}")
    relator: FiltroCsv = Field(default=None, description=_CSV)
    orgao_julgador: FiltroCsv = Field(default=None, description=_CSV)
    classe: FiltroCsv = Field(
        default=None,
        description=f"Sigla da classe, como ``ROT`` ou ``ATOrd`` (coluna ``classe_sigla``); o nome por extenso "
        f"não acha nada, sem erro. {_CSV}",
    )
    fase_processual: FiltroCsv = Field(default=None, description=_CSV)
    prioridade: FiltroCsv = Field(default=None, description=_CSV)
    tem_ementa: bool | None = Field(default=None, description="Só documentos com (``True``) ou sem ementa.")
    somente_ementa: bool | None = Field(
        default=None, description="Busca o termo só nas ementas; não combina com ``tem_ementa=False``.",
    )
    ordenacao: str | None = Field(
        default=None,
        description=f"Uma de {', '.join(f'``{o}``' for o in ORDENACOES)}. ``None`` usa ``menos_recente`` na "
        "coleta de todas as páginas e com ``retomada`` (salvo em ``precedentes``), e a relevância nos demais casos.",
    )
    data_juntada_inicio: str | None = Field(default=None, description=_DATA)
    data_juntada_fim: str | None = Field(
        default=None, description=f"{_DATA} Só com o fim, o início vai como {DATA_INICIO_PISO}.",
    )

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )

    @field_validator("colecao")
    @classmethod
    def _validar_colecao(cls, v: str) -> str:
        if v not in COLECOES:
            raise ValueError(
                f"colecao invalida: {v!r}. Aceitas: {', '.join(COLECOES)}."
            )
        return v

    @field_validator("tribunais", "relator", "orgao_julgador", "classe", "fase_processual", "prioridade")
    @classmethod
    def _sem_valor_vazio_no_csv(cls, valor: str | list[str] | None, info: ValidationInfo) -> str | list[str] | None:
        # O backend parte o filtro na vírgula: ``"TRT1,,TRT2"``, ``",TRT1"`` e o item
        # ``"TRT1,"`` da lista mandariam um valor vazio, que filtra por outra coisa.
        if valor is None:
            return None
        csv = valor if isinstance(valor, str) else ",".join(valor)
        if any(not parte.strip() for parte in csv.split(",")):
            raise ValueError(
                f"{info.field_name} não aceita valor vazio entre vírgulas (recebeu {valor!r}); "
                "o backend parte o filtro na vírgula. Para buscar sem o filtro, passe None."
            )
        return valor

    @field_validator("tamanho_pagina")
    @classmethod
    def _validar_tamanho(cls, v: int) -> int:
        if v not in TAMANHOS_PERMITIDOS:
            raise ValueError(
                "tamanho_pagina para usuario nao autenticado so aceita "
                f"{TAMANHOS_PERMITIDOS}; recebido {v!r}."
            )
        return v

    @field_validator("ordenacao")
    @classmethod
    def _validar_ordenacao(cls, v: str | None) -> str | None:
        if v is not None and v not in ORDENACOES:
            raise ValueError(
                f"ordenacao invalida: {v!r}. Aceitas: {', '.join(ORDENACOES)}."
            )
        return v

    @model_validator(mode="after")
    def _fim_depois_do_piso(self) -> InputListarDecisoesFalcao:
        """Só com o fim, a busca envia o piso como ``dataInicio``, e o intervalo sairia invertido.

        As duas datas chegam em ISO (o client as converte antes do schema), que ordena como texto.
        """
        fim = self.data_juntada_fim
        if self.data_juntada_inicio is None and fim is not None and fim < DATA_INICIO_PISO:
            raise ValueError(
                f"'data_juntada_fim' ({fim}) é anterior a {DATA_INICIO_PISO}, "
                "o início que a busca envia quando só o limite superior é informado."
            )
        return self

    @model_validator(mode="after")
    def _so_ementas_com_ementa(self) -> InputListarDecisoesFalcao:
        # A busca só nas ementas vai com ``temEmenta=S``, como no site; pedir
        # também os documentos sem ementa não teria resultado.
        if self.somente_ementa and self.tem_ementa is False:
            raise ValueError(
                "somente_ementa=True busca só nas ementas e já restringe aos documentos com ementa; "
                "não combina com tem_ementa=False."
            )
        return self


class OutputListarDecisoesFalcao(OutputCJSGBase):
    """Colunas observaveis em uma linha do DataFrame de :meth:`FalcaoScraper.listar_decisoes`.

    Cada colecao devolve um shape proprio (``acordaos`` traz ``textoAcordao``,
    ``sentencas`` traz ``textoSentenca``, etc.), mas o parser normaliza um
    nucleo canonico comum e propaga o restante via ``extra="allow"``.

    Colunas garantidas:
        processo: Numero CNJ do processo (``numeroProcesso``). Na colecao
            ``precedentes``, que nao tem processo, recebe uma chave legivel
            ``{tribunal}-{tipo}-{numero}`` (``TST-SUM-392``; OJ do TST leva o
            orgao, ``TST-OJ-SBDI2-130``). Sem ``tipo`` ou ``numero``, a chave
            é ``{tribunal}-id{id}``. Registros BANJUR sem ``id`` usam
            ``{tribunal}-idTema{idTema}``.
        colecao: Colecao de origem do documento (uma de :data:`COLECOES`).
        tribunal: Sigla do tribunal de origem (``TST``, ``TRT1``..``TRT24``).
        relator: Magistrado do documento. ``relator``/``nomeRelator`` e, quando
            vazio (juiz singular), ``nomeRedator``.
        classe: Nome da classe processual por extenso.
        classe_sigla: Sigla da classe (``ROT``, ``ATOrd``), o valor aceito
            pelo filtro ``classe``.
        ementa: Ementa em texto corrido, sem HTML; ``None`` quando o documento
            nao tem ementa.
        data_julgamento: Data de julgamento (``dataJulgamento``), quando existir.
        data_juntada: Data de juntada (``dataJuntada``), quando existir.

    ``extra="allow"`` propaga os demais campos brutos da colecao
    (``textoAcordao``, ``score``, ``nomeRelator``, ...). Os campos
    ``highlight*`` do backend não entram: incluem marcações do termo buscado
    e variantes anonimizadas. O JSON de ``listar_decisoes_download`` preserva
    esses campos; o DataFrame mantém os campos brutos de inteiro teor.
    """

    colecao: str
    tribunal: str | None = None
    relator: str | None = None
    classe: str | None = None
    classe_sigla: str | None = None
    data_juntada: str | None = None

    model_config = ConfigDict(extra="allow")
