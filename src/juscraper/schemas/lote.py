"""Entrada de um lote: um id ou uma coleção de ids, guardada como lista, sem conferir os itens.

O download em lote recebe a coluna de outro método (``df["id_cnj"]``,
``df["id_processo"]``), e a célula que não serve (vazia, fora da forma do
portal) vira a linha ``entrada_invalida`` do retorno, sem pedido; os demais
itens seguem. Por isso o schema não confere os itens: ``list[str]`` recusaria
o lote inteiro pela primeira célula vazia. O campo declara o tipo guardado e
:class:`IdsDoLote` no ``Annotated``::

    id_cnj: Annotated[list[Any], IdsDoLote(str, recusa=...), ImpressaoNaIdentidade()]

A marca :class:`~juscraper.utils.pagination.ImpressaoNaIdentidade` (campo de
schema com ``retomada``) continua no mesmo ``Annotated``.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from types import GenericAlias
from typing import Any

import pandas as pd
from pydantic import GetCoreSchemaHandler
from pydantic.fields import FieldInfo
from pydantic_core import CoreSchema, core_schema

#: O que não é coleção de ids, embora se percorra: a tabela e o dicionário (pelos
#: nomes das colunas ou pelas chaves) e os bytes (um a um).
NAO_SAO_COLECAO: tuple[type, ...] = (pd.DataFrame, Mapping, bytes, bytearray)


@dataclass(frozen=True)
class IdsDoLote:
    """Validador e marca do campo que recebe um id ou uma coleção de ids de um lote.

    A coleção vira lista, com ``item`` aplicado a cada elemento, sem conferir
    os itens; o resto levanta ``TypeError``, que o pydantic não embrulha.

    Attributes:
        tipo_do_item: O tipo do id válido, que a assinatura pública anota
            (:attr:`assinatura`); o schema não o confere.
        recusa: A mensagem do ``TypeError`` (ou a função que a faz a partir do
            valor recusado). ``None`` devolve o valor ao pydantic, que o
            recusa com ``ValidationError`` se não servir ao tipo guardado.
        id_solto: Aceita um id só, em texto, como a lista dele. ``False``
            recusa o texto: o lote pede coleção.
        item: Normaliza cada id (a célula vazia como ``None``, o texto sem
            espaços nas pontas); ``None`` guarda o id como veio.
        tabela: Lê o ``DataFrame`` inteiro (a saída do método de origem) como
            a lista guardada. Sem ela, o ``DataFrame`` segue ``recusados``.
        recusados: Os tipos que se percorrem mas não são coleção de ids.
    """

    tipo_do_item: object
    recusa: str | Callable[[object], str] | None
    id_solto: bool = True
    item: Callable[[object], object] | None = None
    tabela: Callable[[pd.DataFrame], list[Any]] | None = None
    recusados: tuple[type, ...] = NAO_SAO_COLECAO

    @staticmethod
    def no_campo(campo: FieldInfo) -> IdsDoLote | None:
        """A marca do campo do schema, ou ``None``."""
        return next((marca for marca in campo.metadata if isinstance(marca, IdsDoLote)), None)

    @property
    def assinatura(self) -> object:
        """A anotação do parâmetro público: ``Iterable[tipo_do_item]``, mais ``str`` e ``pd.DataFrame`` se aceitos."""
        forma: Any = GenericAlias(Iterable, (self.tipo_do_item,))
        if self.id_solto:
            forma = str | forma
        if self.tabela is not None:
            forma = pd.DataFrame | forma
        return forma

    def validar(self, valor: object) -> object:
        """O valor recebido como a lista guardada; levanta ``TypeError`` com :attr:`recusa`."""
        if self.tabela is not None and isinstance(valor, pd.DataFrame):
            return self.tabela(valor)
        if self.id_solto and isinstance(valor, str):
            return [self._item(valor)]
        if isinstance(valor, Iterable) and not isinstance(valor, (str, *self.recusados)):
            return [self._item(item) for item in valor]
        if self.recusa is None:
            return valor
        raise TypeError(self.recusa if isinstance(self.recusa, str) else self.recusa(valor))

    def _item(self, valor: object) -> object:
        return valor if self.item is None else self.item(valor)

    def __get_pydantic_core_schema__(self, source_type: object, handler: GetCoreSchemaHandler) -> CoreSchema:
        """O schema do tipo guardado, com :meth:`validar` antes."""
        return core_schema.no_info_before_validator_function(self.validar, handler(source_type))
