"""Entrada de um lote: um id ou uma coleção de ids, guardada como lista, sem conferir os itens.

O download em lote recebe a coluna de outro método (``df["id_cnj"]``,
``df["id_processo"]``), e a célula que não serve (vazia, fora da forma do
portal) vira a linha ``entrada_invalida`` do retorno, sem pedido; os demais
itens seguem. Por isso o schema não confere os itens: ``list[str]`` recusaria
o lote inteiro pela primeira célula vazia. O campo declara o tipo guardado e
:class:`IdsDoLote` no ``Annotated``::

    id_cnj: Annotated[
        list[Any],
        IdsDoLote(str, recusa=Recusa("id_cnj deve ser um número CNJ ou uma coleção deles", coluna="id_cnj")),
        ImpressaoNaIdentidade(),
    ]

A mensagem do ``TypeError`` sai de :class:`Recusa`, com a mesma forma em todo
campo; o tribunal passa só o texto do campo e a coluna. A marca
:class:`~juscraper.utils.pagination.ImpressaoNaIdentidade` (campo de schema
com ``retomada``) continua no mesmo ``Annotated``.

O download que recebe a tabela do ``cjsg`` herda :class:`InputBaixarDoCjsgBase`,
e a saída do ``baixar_acordaos``, :class:`OutputBaixarAcordaosBase`.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from types import FunctionType, GenericAlias
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, GetCoreSchemaHandler
from pydantic.fields import FieldInfo
from pydantic_core import CoreSchema, core_schema

from juscraper.common.sob_demanda import pd, tipos_carregados

from .mixins import DiretorioMixin, RetomadaMixin
from .types import TabelaDeEntrada


def nao_e_colecao(valor: object) -> bool:
    """O que não é coleção de ids, embora se percorra.

    São a tabela e o dicionário (pelos nomes das colunas ou pelas chaves) e os bytes (um a um).
    """
    return isinstance(valor, (Mapping, bytes, bytearray, memoryview, *tipos_carregados("pandas", "DataFrame")))


def _nome_do_tipo(valor: object) -> str:
    """O tipo de ``valor`` na mensagem de recusa: ``None`` pelo nome, e não ``NoneType``."""
    return "None" if valor is None else type(valor).__name__


@dataclass(frozen=True)
class Recusa:
    """A mensagem do ``TypeError`` do campo de lote, a mesma forma em todo campo.

    A forma é ``<texto>, não <tipo><dica>.`` (``None`` pelo nome, não
    ``NoneType``): o ``DataFrame`` e o dicionário recebem a dica de passar a
    coluna (``df["<coluna>"]``); o resto, a de :attr:`dica`, se houver.

    Attributes:
        texto: O que o campo aceita, como ``"id_cnj deve ser um número CNJ ou uma coleção deles"``.
        coluna: A coluna dos ids na tabela de origem, que a dica cita.
        dica: A função que dá a dica do valor que não é tabela nem
            dicionário (devolve ``""`` quando não há), como a do código solto
            do TSE; ``None``, sem dica.
    """

    texto: str
    coluna: str
    dica: Callable[[object], str] | None = None

    def mensagem(self, valor: object) -> str:
        """A mensagem do ``TypeError`` para ``valor``."""
        if isinstance(valor, (Mapping, *tipos_carregados("pandas", "DataFrame"))):
            dica = f'; passe só a coluna, como df["{self.coluna}"]'
        else:
            dica = "" if self.dica is None else self.dica(valor)
        return f"{self.texto}, não {_nome_do_tipo(valor)}{dica}."


@dataclass(frozen=True)
class IdsDoLote:
    """Validador e marca do campo que recebe um id ou uma coleção de ids de um lote.

    A coleção vira lista, com ``item`` aplicado a cada elemento, sem conferir
    os itens; o resto, inclusive o que se percorre mas não é coleção de ids
    (:func:`nao_e_colecao`), levanta ``TypeError``, que o pydantic não
    embrulha.

    Attributes:
        tipo_do_item: O tipo do id válido, que a assinatura pública anota
            (:attr:`assinatura`); o schema não o confere. Função que o devolve,
            quando o tipo é do numpy, para o schema não o carregar.
        recusa: A mensagem do ``TypeError`` (:class:`Recusa`). ``None``
            levanta ``ValueError``, que o pydantic embrulha em
            ``ValidationError``.
        id_solto: Aceita um id só, em texto, como a lista dele. ``False``
            recusa o texto: o lote pede coleção.
        item: Normaliza cada id (a célula vazia como ``None``, o texto sem
            espaços nas pontas); ``None`` guarda o id como veio.
        tabela: Lê o ``DataFrame`` inteiro (a saída do método de origem) como
            a lista guardada. Sem ela, o ``DataFrame`` é recusado, como os
            demais de :func:`nao_e_colecao`.
    """

    tipo_do_item: object
    recusa: Recusa | None
    id_solto: bool = True
    item: Callable[[object], object] | None = None
    tabela: Callable[[pd.DataFrame], list[Any]] | None = None

    @staticmethod
    def no_campo(campo: FieldInfo) -> IdsDoLote | None:
        """A marca do campo do schema, ou ``None``."""
        return next((marca for marca in campo.metadata if isinstance(marca, IdsDoLote)), None)

    @property
    def assinatura(self) -> object:
        """A anotação do parâmetro público: ``Iterable[tipo_do_item]``, mais ``str`` e ``pd.DataFrame`` se aceitos."""
        tipo = self.tipo_do_item() if isinstance(self.tipo_do_item, FunctionType) else self.tipo_do_item
        forma: Any = GenericAlias(Iterable, (tipo,))
        if self.id_solto:
            forma = str | forma
        if self.tabela is not None:
            forma = pd.DataFrame | forma
        return forma

    def validar(self, valor: object) -> object:
        """O valor recebido como a lista guardada; levanta ``TypeError`` com :attr:`recusa` (``ValueError`` sem ela)."""
        if self.tabela is not None and isinstance(valor, tipos_carregados("pandas", "DataFrame")):
            return self.tabela(cast("pd.DataFrame", valor))
        if self.id_solto and isinstance(valor, str):
            valor = [valor]
        if isinstance(valor, Iterable) and not (isinstance(valor, str) or nao_e_colecao(valor)):
            return list(valor) if self.item is None else list(map(self.item, valor))
        if self.recusa is None:
            raise ValueError(f"não é id nem coleção de ids: {_nome_do_tipo(valor)}")
        raise TypeError(self.recusa.mensagem(valor))

    def __get_pydantic_core_schema__(self, source_type: object, handler: GetCoreSchemaHandler) -> CoreSchema:
        """O schema do tipo guardado, com :meth:`validar` antes."""
        return core_schema.no_info_before_validator_function(self.validar, handler(source_type))


class InputBaixarDoCjsgBase(DiretorioMixin, RetomadaMixin):
    """Filtros do download em lote sobre a tabela do ``cjsg`` (``baixar_acordaos``, ``baixar_inteiros_teores``)."""

    cjsg: TabelaDeEntrada

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarAcordaosBase(BaseModel):
    """Colunas que o ``baixar_acordaos`` acrescenta às da tabela do ``cjsg``."""

    caminho_acordao: str | None = None
    motivo_falha: str | None = None
