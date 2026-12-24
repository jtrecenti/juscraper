"""Schemas pydantic do agregador Falcão (Jurisprudência Nacional da Justiça do Trabalho).

O sistema "Jurisprudência Nacional" (hospedado pelo CSJT em
``https://jurisprudencia.jt.jus.br``, backend interno ``falcao``) expõe uma
busca única sobre várias coleções de documentos da Justiça do Trabalho (o TST e
os 24 TRTs). O endpoint público ``/no-auth/pesquisa`` aceita um termo livre
(``texto``), a coleção (``colecao``) e filtros opcionais.

Particularidades do backend refletidas aqui:

- **Coleção obrigatória**: sem ``colecao``, o backend levanta
  ``NullPointerException``. O padrão é ``"acordaos"`` (jurisprudência de 2º
  grau, o caso mais comum).
- **Tamanho de página restrito**: sem autenticação, só se pedem páginas de 5 ou
  10 resultados; outro valor recebe 403 do backend.
- **Datas em ISO** (``AAAA-MM-DD``), pela data de juntada (``dataJuntada``);
  ``DD/MM/AAAA`` e ``date`` são convertidos antes do envio.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, ClassVar

from pydantic import ConfigDict, Field, ValidationInfo, field_validator, model_validator

from ...schemas import (
    AutoChunkMixin,
    DataConvertida,
    InteiroSemBool,
    OutputCJSGBase,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
)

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

_LISTA_OU_CSV = "Um valor, uma lista ou valores separados por vírgula."


class InputListarDecisoesFalcao(SearchBase, AutoChunkMixin, RetomadaMixin):
    """Filtros de :meth:`FalcaoScraper.listar_decisoes`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    colecao: str = Field(
        default="acordaos",
        description="Uma de "
        + ", ".join(f"``{colecao}``" for colecao in COLECOES)
        + "; ``precedentes`` traz enunciados (súmulas, OJs), e não decisões.",
    )
    # Sem o piso de ``TamanhoPagina``: ``0`` cairia no "> 0" generico antes
    # de ``_validar_tamanho``, que lista os valores aceitos.
    tamanho_pagina: InteiroSemBool = Field(
        default=10,
        description="Só "
        + " ou ".join(f"``{tamanho}``" for tamanho in TAMANHOS_PERMITIDOS)
        + ", os tamanhos que o backend libera sem login.",
    )
    tribunais: FiltroCsv = Field(
        default=None, description=f"Siglas, como ``TST`` ou ``TRT3``. {_LISTA_OU_CSV}"
    )
    relator: FiltroCsv = Field(default=None, description=_LISTA_OU_CSV)
    orgao_julgador: FiltroCsv = Field(default=None, description=_LISTA_OU_CSV)
    classe: FiltroCsv = Field(
        default=None,
        description="Siglas da classe, como ``ROT`` ou ``ATOrd``, as da coluna ``classe_sigla``; o nome por extenso "
        f"não acha nada, sem erro. {_LISTA_OU_CSV}",
    )
    fase_processual: FiltroCsv = Field(default=None, description=_LISTA_OU_CSV)
    prioridade: FiltroCsv = Field(default=None, description=_LISTA_OU_CSV)
    tem_ementa: bool | None = Field(
        default=None, description="``True``, só os documentos com ementa; ``False``, só os sem ementa."
    )
    somente_ementa: bool | None = Field(
        default=None,
        description="Busca o termo só nas ementas, e então só nos documentos com ementa; não combina com "
        "``tem_ementa=False``.",
    )
    ordenacao: str | None = Field(
        default=None,
        description="Uma de "
        + ", ".join(f"``{ordem}``" for ordem in ORDENACOES)
        + ". Sem ela, ``menos_recente`` na coleta de todas as páginas e com ``retomada``, salvo em "
        "``precedentes``; nos demais casos, a relevância do backend.",
    )
    # O nome diz a data: o backend filtra pela juntada do documento, e não pelo julgamento nem pela publicação.
    data_juntada_inicio: DataConvertida = None
    data_juntada_fim: DataConvertida = Field(
        default=None,
        description=f"Sem o início, a busca envia ``dataInicio={DATA_INICIO_PISO}``, porque o backend recusa "
        "``dataFim`` sozinho; fim anterior a essa data é recusado.",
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
    """Colunas de :meth:`FalcaoScraper.listar_decisoes`."""

    colecao: str
    tribunal: str | None = None
    relator: str | None = None
    classe: str | None = None
    classe_sigla: str | None = None
    # O nome do órgão: ``orgaoJulgadorPorExtenso``, ``turma`` ou ``orgaoJulgador``, a primeira presente (#12).
    orgao_julgador: str | None = None
    data_juntada: date | None = None
    inteiro_teor: str | None = None

    model_config = ConfigDict(extra="allow")  # os demais campos brutos da coleção, salvo os ``highlight*``
