"""O que outros testes usam de ``test_filtro_de_lista_sem_item_vazio.py``, fora dele para não os acoplar."""

from __future__ import annotations

import types
from typing import Annotated, Any, Union, get_args, get_origin

import pytest
from pydantic import BeforeValidator
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from juscraper.schemas import NumeroDeProcessoConferido
from juscraper.schemas.lote import IdsDoLote
from tests.schemas._registro import resolve, schemas_mapeados


def _tem_lista(tipo: object) -> bool:
    if tipo is list or get_origin(tipo) is list:
        return True
    if get_origin(tipo) is Annotated:
        return _tem_lista(get_args(tipo)[0])
    if get_origin(tipo) in (Union, types.UnionType):
        return any(_tem_lista(arg) for arg in get_args(tipo))
    return False


def _tem_str(tipo: object) -> bool:
    if tipo is str:
        return True
    if get_origin(tipo) is Annotated:
        return _tem_str(get_args(tipo)[0])
    if get_origin(tipo) in (Union, types.UnionType):
        return any(_tem_str(arg) for arg in get_args(tipo))
    return False


def _tipos_de_entrada(info: FieldInfo) -> list[object]:
    """A anotação do campo e o ``json_schema_input_type`` dos ``BeforeValidator`` dele."""
    return [info.annotation] + [
        meta.json_schema_input_type
        for meta in info.metadata
        if isinstance(meta, BeforeValidator) and meta.json_schema_input_type is not PydanticUndefined
    ]


def _fora_da_convencao(info: FieldInfo) -> bool:
    """O campo de ids de lote ou de números de processo a consultar, com regra própria para o item vazio."""
    return any(isinstance(meta, (IdsDoLote, NumeroDeProcessoConferido)) for meta in info.metadata)


def _campos_de_lista() -> list[Any]:
    vistos: set[tuple[str, str]] = set()
    casos = []
    for mapeado in schemas_mapeados():
        schema = resolve(mapeado.modulo, mapeado.classe)
        for campo, info in schema.model_fields.items():
            chave = (schema.__name__, campo)
            if chave in vistos or _fora_da_convencao(info) or not any(_tem_lista(t) for t in _tipos_de_entrada(info)):
                continue
            vistos.add(chave)
            casos.append(pytest.param(schema, campo, id=f"{schema.__name__}.{campo}"))
    return casos


CAMPOS_DE_LISTA = _campos_de_lista()
