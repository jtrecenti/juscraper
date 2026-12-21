"""Bases compartilhadas para endpoints de consulta processual (cpopg/cposg).

``id_cnj`` é a lista de processos a consultar: um número de processo (texto)
ou uma coleção deles, guardada como lista (:data:`IdCnjDoLote`). O número
solto inválido levanta ``ValidationError``; na coleção, o item inválido vira a
linha ``entrada_invalida`` da consulta, sem pedido, e os demais seguem
(``docs/_dev/schemas.md`` > **Números de processo nas consultas**).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, GetCoreSchemaHandler
from pydantic.fields import FieldInfo
from pydantic_core import CoreSchema, core_schema

from ..core.celula import celula_vazia
from ..utils.cnj import numero_de_processo_valido
from ..utils.pagination import ImpressaoNaIdentidade
from .lote import IdsDoLote, Recusa


@dataclass(frozen=True)
class NumeroDeProcessoConferido:
    """Validador e marca do campo de números de processo a consultar.

    Confere, no valor cru, o número solto (texto) por
    :func:`~juscraper.utils.cnj.numero_de_processo_valido` e, com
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
    """Input minimo de endpoints de consulta por numero CNJ (``cpopg``/``cposg``)."""

    id_cnj: IdCnjDoLote

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class OutputCnjConsultaBase(BaseModel):
    """Colunas minimas do DataFrame de uma consulta CNJ.

    ``id_cnj`` identifica qual processo gerou a linha — essencial quando o
    metodo recebe varios CNJs. É ``None`` na linha ``entrada_invalida`` da
    célula vazia.
    """

    id_cnj: str | None

    model_config = ConfigDict(extra="allow")
