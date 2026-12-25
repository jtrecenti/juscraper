"""Bases compartilhadas para endpoints de consulta processual (cpopg/cposg).

``id_cnj`` é a lista de processos a consultar: um número de processo (texto)
ou uma coleção deles, guardada como lista (:data:`IdCnjDoLote`). O número
solto inválido levanta ``ValidationError``; na coleção, o item inválido vira a
linha ``entrada_invalida`` da consulta, sem pedido, e os demais seguem.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, GetCoreSchemaHandler
from pydantic.fields import FieldInfo
from pydantic_core import CoreSchema, core_schema

from ..common.celula import celula_vazia
from ..common.cnj import numero_de_processo_valido
from ..common.identidade import ImpressaoNaIdentidade
from .lote import IdsDoLote, Recusa
from .mixins import RetomadaMixin


@dataclass(frozen=True)
class NumeroDeProcessoConferido:
    """Validador e marca do campo de números de processo a consultar.

    Confere, no valor cru, o número solto (texto) por
    :func:`~juscraper.common.cnj.numero_de_processo_valido` e, com
    ``na_lista``, também cada item da lista ou da tupla; o inválido levanta
    ``ValueError``, que o pydantic embrulha em ``ValidationError``. O número
    solto é conferido antes do tipo, que o guarda como lista; os itens, depois
    dele, já na lista (o conjunto, a ``Series`` e o gerador que o tipo aceita
    também são conferidos). Sem ``na_lista``, os itens da coleção não são
    conferidos aqui: o laço da consulta faz do inválido a linha
    ``entrada_invalida``. Vai depois do :class:`~juscraper.schemas.lote.IdsDoLote`
    no ``Annotated``, para ver o valor antes dele.

    Attributes:
        digitos: Os tamanhos aceitos, depois de tirar a máscara.
        na_lista: Confere também os itens da lista: o campo que não tem uma
            linha por número (DataJud).
    """

    digitos: tuple[int, ...] = (20,)
    na_lista: bool = False

    @staticmethod
    def no_campo(campo: FieldInfo) -> NumeroDeProcessoConferido | None:
        """A marca do campo do schema, ou ``None``."""
        return next((marca for marca in campo.metadata if isinstance(marca, NumeroDeProcessoConferido)), None)

    def validar(self, valor: object) -> object:
        """``valor`` como veio; levanta ``ValueError`` se é um número solto inválido."""
        if isinstance(valor, str):
            self._conferir([valor])
        return valor

    def validar_itens(self, valor: object) -> object:
        """``valor`` como o tipo o guardou; levanta ``ValueError`` com os itens inválidos da lista."""
        if isinstance(valor, list):
            self._conferir(valor)
        return valor

    def _conferir(self, numeros: list[object]) -> None:
        invalidos = [numero for numero in numeros if not numero_de_processo_valido(numero, self.digitos)]
        if invalidos:
            tamanhos = " ou ".join(str(d) for d in self.digitos)
            raise ValueError(
                f"número de processo inválido: {invalidos!r}. Passe o número com {tamanhos} dígitos, "
                "com ou sem a máscara, sem letras."
            )

    def __get_pydantic_core_schema__(self, source_type: object, handler: GetCoreSchemaHandler) -> CoreSchema:
        """O schema do tipo, com :meth:`validar` antes e, com ``na_lista``, :meth:`validar_itens` depois."""
        schema: CoreSchema = core_schema.no_info_before_validator_function(self.validar, handler(source_type))
        if self.na_lista:
            schema = core_schema.no_info_after_validator_function(self.validar_itens, schema)
        return schema


def _sem_celula_vazia(item: object) -> object:
    """A célula vazia (``None``, ``NaN``, texto em branco) como ``None``; o resto como veio."""
    return None if celula_vazia(item) else item


IDS_CNJ_DO_LOTE = IdsDoLote(
    str,
    recusa=Recusa("id_cnj deve ser um número CNJ ou uma coleção deles", coluna="id_cnj"),
    item=_sem_celula_vazia,
)
"""O ``id_cnj`` como lista, a mesma em toda consulta: o ``id_cnj`` que não é número nem coleção levanta
``TypeError``, e a célula vazia é guardada como ``None``, que a linha ``entrada_invalida`` repete."""

IdCnjDoLote = Annotated[
    list[Any],
    IDS_CNJ_DO_LOTE,
    NumeroDeProcessoConferido(),
    ImpressaoNaIdentidade(),
]
"""``id_cnj`` da consulta: um número CNJ ou uma coleção deles, guardada como lista.

O número solto inválido levanta ``ValidationError``; os itens da coleção não
são conferidos aqui (:class:`NumeroDeProcessoConferido`). A tabela inteira, o
dicionário e ``bytes`` levantam ``TypeError`` (:class:`~juscraper.schemas.lote.IdsDoLote`).
O TJMG, que aceita também o número interno de 17 dígitos, declara o seu.
"""


class CnjInputBase(BaseModel):
    """Filtro ``id_cnj``, o mínimo das consultas por número CNJ (``cpopg``/``cposg``)."""

    id_cnj: IdCnjDoLote

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class OutputCnjConsultaBase(BaseModel):
    """Colunas comuns às consultas por número CNJ (``cpopg`` e ``cposg``)."""

    id_cnj: str | None  # None na linha entrada_invalida da célula vazia

    model_config = ConfigDict(extra="allow")


class InputVinculos(RetomadaMixin):
    """Filtros de :meth:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper.vinculos` e do ``vinculos`` dos demais."""

    processos: Annotated[
        list[Any],
        replace(
            IDS_CNJ_DO_LOTE,
            recusa=Recusa("processos deve ser um número CNJ ou uma coleção deles", coluna="id_cnj"),
        ),
        NumeroDeProcessoConferido(),
        ImpressaoNaIdentidade(),
    ]

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class OutputVinculos(BaseModel):
    """Colunas de :meth:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper.vinculos` e do ``vinculos`` dos demais."""

    # A mesma tabela em todo tribunal: uma linha por processo ligado ao pedido ou, sem nenhum, uma por fonte.
    id_cnj: str | None  # None na linha entrada_invalida da célula vazia
    tribunal: str
    fonte: str  # "cpopg" ou "cposg", a consulta de onde veio a linha
    # "vinculado"; "sem_vinculo", só quando a página declara que não há; "nao_informado", quando não se sabe.
    situacao: str
    # O que o outro processo é para o pedido: "derivado", "principal" ou "relacionado" (a fonte não diz).
    sentido: str | None = None
    tipo: str | None = None  # "cumprimento", "recurso" ou "outro", só pela classe
    processo_vinculado: str | None = None  # o CNJ ou, no 2º grau do TJSP, o número antigo como a página o traz
    id_vinculado: str | None = None
    classe: str | None = None
    relacao: str | None = None
    data: date | None = None
    motivo_falha: str | None = None

    model_config = ConfigDict(extra="allow")
