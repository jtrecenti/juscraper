"""Type aliases reutilizados pelos schemas pydantic (refs #232).

Centraliza coercoes que aparecem em multiplos endpoints. Cada alias usa
``Annotated[..., BeforeValidator(...)]`` para colar a coercao no field, em vez
de duplicar helpers ``coerce_*`` no caller (padrao novo no projeto, alinhado a
pydantic v2).

Tipos disponiveis:

- :data:`InteiroSemBool` — inteiro que rejeita ``bool`` (inclusive
  ``numpy.bool_``) antes da coercao do pydantic, mantendo a coercao de strings
  numericas. Base de :data:`TamanhoPagina`; use direto quando o endpoint tem
  dominio proprio que o ``ge=1`` atropelaria na mensagem (Falcao: 5 ou 10).
- :data:`TamanhoPagina` — :data:`InteiroSemBool` positivo. Limites proprios do
  endpoint entram como ``Field(...)`` no campo.
- :data:`NoneUsaOPadrao` — ``NoneUsaOPadrao[T]``: o campo aceita ``None`` e o
  troca pelo padrao do campo.
- :data:`IdFiltro` — IDs internos do tribunal que aceitam ``int``, ``str`` ou
  ``list[int | str]``. Coage para ``str | None``, montando CSV quando lista;
  recusa id vazio (:func:`_coerce_id_filtro`). Use em campos cujo backend
  interpreta CSV (``classeTreeSelection.values``, ``assuntosTreeSelection.values``,
  ``secoesTreeSelection.values``, ``varasTreeSelection.values``, o
  ``idOrgaoJulgador`` do PDPJ) ou que o raspador separa em itens (seleção
  múltipla do eSAJ).
- :data:`SemItemVazio` — marca de ``Annotated`` para o filtro que aceita lista
  e não é id (nomes, siglas, códigos de domínio próprio): recusa item vazio na
  lista e faz do texto solto em branco "sem filtro" (:func:`_sem_item_vazio`).
- :data:`NomeOuLista` — filtro de nomes (ou de valores de um catálogo) que aceita
  vários: um nome ou uma lista, guardado como ``list[str] | None``, com a regra
  de :data:`SemItemVazio`. O download leva os nomes ao valor do portal por
  :class:`~juscraper.utils.opcoes.Opcoes`.
- :data:`BuscarEm` — onde procurar ``pesquisa``: ``"ementa"`` ou
  ``"inteiro_teor"`` (ver ``docs/api-conventions.qmd``). Tribunal com valor
  proprio declara o seu ``Literal`` (STM: ``"numero"``).
- :data:`PaginasNormalizadas` — ``paginas`` depois da normalizacao, opaca
  (:class:`~juscraper.utils.pagination.Paginas`); tipo de
  :attr:`PaginasMixin.paginas_normalizadas`.
- :data:`DataConvertida` — data que o raspador converte de ``date``/``datetime``
  para o texto do backend antes do pydantic.

Campo que aceita mais do que a anotacao declara o tipo de entrada em
``json_schema_input_type`` (no ``BeforeValidator`` do campo ou no
``field_validator(mode="before")``): e dali que ``docs/_filtros.py`` tira o tipo
da pagina de filtros e o teste de paridade, o das docstrings.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from numbers import Integral
from typing import Annotated, Literal, TypeVar

import numpy as np
from pydantic import (
    BeforeValidator,
    Field,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    ValidationInfo,
    ValidatorFunctionWrapHandler,
    WrapValidator,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import PydanticUseDefault, core_schema

from ..core.celula import celula_vazia
from ..utils.pagination import Paginas
from ..utils.params import _FORMATOS_ACEITOS_TEXTO


def _coerce_id_filtro(value: object) -> str | None:
    """Coage ``int | str | list[int | str] | None`` para ``str | None`` (CSV).

    ``None``, lista vazia e texto em branco (``""``, ``" "``) viram ``None``,
    "sem filtro", como em :func:`_sem_item_vazio`. Lista nao vazia vira CSV,
    sem os espacos em volta de cada id. Levanta ``ValueError`` (que o pydantic
    embrulha em ``ValidationError``) para tipo nao suportado e para id vazio ou
    so de espacos na lista ou entre virgulas (``"94,,1"``): o raspador separa
    o CSV em itens, e o vazio mandaria a busca com menos filtros do que o
    pedido, ou sem filtro nenhum.
    """
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        if not value:
            return None
        csv = ",".join(_id_como_texto(v) for v in value)
    elif isinstance(value, str) and not value.strip():
        return None
    else:
        csv = _id_como_texto(value)
    ids = [id_.strip() for id_ in csv.split(",")]
    if "" in ids:
        raise ValueError(
            f"IdFiltro não aceita id vazio ou só de espaços (recebeu {value!r}); "
            "para buscar sem o filtro, passe None."
        )
    return ",".join(ids)


def _id_como_texto(value: object) -> str:
    """Um id como texto: ``str`` ou inteiro (``numpy.int64`` de ``list(serie)`` incluso).

    O vazio de coluna (``None``, ``NaN``, ``pd.NA``) sai ``""``, que
    :func:`_coerce_id_filtro` recusa como id vazio. O ``bool`` do Python e
    ``Integral`` (``classe=True`` viraria ``"True"``) e sai recusado, como o
    ``numpy.bool_``, que nao e; o ``float`` tambem (``94.0`` vem da coluna de
    ids com valor faltando).
    """
    if isinstance(value, str):
        return value
    if celula_vazia(value):
        return ""
    if isinstance(value, bool) or not isinstance(value, Integral):
        raise ValueError(  # noqa: TRY004 - o pydantic só converte ValueError em ValidationError
            f"IdFiltro aceita int, str, list ou None — recebeu {type(value).__name__} ({value!r})"
        )
    return str(int(value))


def _sem_item_vazio(valor: object, handler: ValidatorFunctionWrapHandler, info: ValidationInfo) -> object:
    """Texto solto em branco e lista vazia viram ``None``; item vazio na lista é recusado.

    ``""`` e ``" "`` soltos e ``[]`` são "sem filtro", como em
    :data:`IdFiltro`. O item vazio da lista (texto em branco, ``None``,
    ``NaN``, ``pd.NA``: :func:`~juscraper.core.celula.celula_vazia`) levanta
    ``ValueError``, que o pydantic embrulha em ``ValidationError``: o download
    o descartaria, e ``["", ""]`` buscaria sem o filtro. A conferência roda
    antes da validação do campo, para o ``None`` da lista sair com esta
    mensagem e não com a de tipo, e de novo na lista validada, que o pydantic
    também monta de ``set``, ``frozenset`` e gerador.
    """
    if isinstance(valor, str) and not valor.strip():
        return handler(None)
    if isinstance(valor, (list, tuple)):
        _recusar_item_vazio(valor, info)
    resultado = handler(valor)
    if isinstance(resultado, list):
        if not resultado:
            return handler(None)
        _recusar_item_vazio(resultado, info)
    return resultado


def _recusar_item_vazio(itens: list[object] | tuple[object, ...], info: ValidationInfo) -> None:
    vazios = [posicao for posicao, item in enumerate(itens, start=1) if celula_vazia(item)]
    if vazios:
        raise ValueError(
            f"{info.field_name} não aceita item vazio ou só de espaços na lista "
            f"(item {', '.join(map(str, vazios))} de {list(itens)!r}); para buscar sem o filtro, passe None."
        )


def _reject_bool(value: object) -> object:
    """Rejeita ``bool`` sem impedir a coercao de strings numericas para int.

    ``numpy.bool_`` nao herda de ``bool``, mas o pydantic o coage para ``int``
    do mesmo jeito; por isso entra na checagem.
    """
    if isinstance(value, (bool, np.bool_)):
        # O pydantic só converte ValueError em ValidationError.
        raise ValueError("esperado um inteiro, não bool.")  # noqa: TRY004 - ver acima
    return value


# O tipo base e o de saida (o validador sempre devolve ``str | None``), para
# quem le o campo validado nao precisar de ``cast``. ``json_schema_input_type``
# mantem no JSON schema de entrada as formas aceitas.
IdFiltro = Annotated[
    str | None,
    BeforeValidator(_coerce_id_filtro, json_schema_input_type=int | str | list[int | str] | None),
]
SemItemVazio = WrapValidator(_sem_item_vazio)
"""Marca de ``Annotated`` do filtro de lista que não é id: ``Annotated[list[str] | None, SemItemVazio]``.

Vai por último no ``Annotated``, para envolver os outros validadores do campo:
vê o valor cru antes deles e a lista validada depois.
"""


def _nome_vira_lista(valor: object) -> object:
    """Um nome solto vira lista; o nome em branco e o item vazio, :data:`SemItemVazio` já tratou."""
    return [valor] if isinstance(valor, str) else valor


NomeOuLista = Annotated[
    list[str] | None,
    BeforeValidator(_nome_vira_lista, json_schema_input_type=str | list[str] | None),
    SemItemVazio,
]
"""Um nome ou uma lista de nomes: ``relator="Fulano"`` e ``relator=["Fulano", "Beltrano"]``.

Guardado como lista; o nome em branco é filtro ausente, e o item vazio na
lista é recusado (:data:`SemItemVazio`). Regra em ``docs/_dev/schemas.md`` >
**Filtros pelo nome da opção**.
"""


class _RecusaBool(BeforeValidator):
    """O ``BeforeValidator`` de :data:`InteiroSemBool`, com classe própria.

    Do pydantic 2.9 ao 2.11, o campo com ``Field()`` no ``Annotated`` e ``= Field(...)``
    atribuído guarda um metadado só de cada classe, e outro ``BeforeValidator``
    apagaria este. Ver ``docs/_dev/schemas.md`` > **Tipos comuns embrulhados**.
    """


_RECUSA_BOOL = _RecusaBool(_reject_bool)
InteiroSemBool = Annotated[int, _RECUSA_BOOL]
# O ``ge=1`` antes da recusa de ``bool``, colado no ``int``: depois dela, o JSON
# schema sairia com ``"ge": 1``, que não é chave de JSON schema, no lugar de ``"minimum": 1``.
TamanhoPagina = Annotated[int, Field(ge=1), _RECUSA_BOOL]


def _none_usa_o_padrao(valor: object) -> object:
    if valor is None:
        raise PydanticUseDefault
    return valor


@dataclass(frozen=True)
class _MarcaNoneUsaOPadrao:
    """Marca de :data:`NoneUsaOPadrao`, com classe própria pelo mesmo motivo de :class:`_RecusaBool`."""

    def __get_pydantic_core_schema__(self, origem: object, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        return core_schema.no_info_before_validator_function(_none_usa_o_padrao, handler(origem))

    def __get_pydantic_json_schema__(
        self, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        tipo = handler(schema)
        return {"anyOf": [tipo, {"type": "null"}]} if handler.mode == "validation" else tipo


_T = TypeVar("_T")
NoneUsaOPadrao = Annotated[_T, _MarcaNoneUsaOPadrao()]
"""``NoneUsaOPadrao[T]``: ``T`` ou ``None``, que vira o padrão do campo.

Usam-no ``buscar_em`` do TJDFT e do TJSC e ``tamanho_pagina`` do TJDFT. O campo
precisa de ``default``: sem ele, o ``None`` levanta ``SchemaError`` em vez de
``ValidationError``. O valor validado é sempre ``T``; a página de filtros e o
JSON schema de entrada mostram ``T | None``.
"""

BuscarEm = Literal["ementa", "inteiro_teor"]

PaginasNormalizadas = Paginas | None
"""``paginas`` depois da validacao: ``None`` (todas) ou :class:`~juscraper.utils.pagination.Paginas`, opaca."""


def _ja_convertida(valor: object) -> object:
    return valor


DataConvertida = Annotated[
    str | None,
    BeforeValidator(_ja_convertida, json_schema_input_type=str | date | None),
    Field(
        description="Dia inclusive. Aceita "
        + ", ".join(f"``{formato}``" for formato in _FORMATOS_ACEITOS_TEXTO.split(", "))
        + ", ``date`` ou ``datetime``."
    ),
]
"""Data já no texto do backend, que o método público aceita também como ``date``/``datetime``.

O validador não converte nada: a conversão é do raspador, que conhece o formato
do backend (``coerce_brazilian_date`` no pipeline de entrada, ou um
``model_validator`` do schema). Ele só declara o tipo de entrada.
"""
