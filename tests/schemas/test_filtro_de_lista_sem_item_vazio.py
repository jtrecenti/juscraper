"""Filtro que aceita lista recusa o item vazio no schema, e o texto solto em branco é "sem filtro".

A convenção (``docs/_dev/schemas.md`` > **Item vazio e texto em branco nos
filtros de lista**) vale para todo campo dos ``Input*`` de
``tests/schemas/_registro.py`` que aceita lista, pela anotação ou pelo
``json_schema_input_type`` de um ``BeforeValidator`` (como :data:`IdFiltro`):

- ``[""]``, ``[<item válido>, " "]``, ``[<item válido>, None]``,
  ``[<item válido>, nan]``, ``[<item válido>, pd.NA]`` e o conjunto
  ``{<item válido>, " "}`` (que o pydantic converte em lista) levantam
  ``ValidationError``; antes, o download descartava o item vazio, e
  ``["", ""]`` buscava sem o filtro;
- ``[]`` devolve ``None`` (salvo ``paginas`` e ``InputBaixarModaisSTM.tipos``,
  que têm contrato próprio);
- o campo que aceita também texto solto devolve ``None`` para ``""`` e ``" "``.

O item válido é o primeiro de :data:`_CANDIDATOS` que o campo aceita numa
lista; o campo de domínio próprio (``Literal``, inteiro), que não aceita
nenhum, recusa o item vazio pelo tipo, e o teste confere só ``[""]``.

Ficam de fora os campos de ids de lote (``IdsDoLote``), em que o item vazio
vira a linha ``entrada_invalida`` sem recusar o lote, e os de números de
processo a consultar (``NumeroDeProcessoConferido``), com guarda própria em
``test_numeros_de_processo.py``.
"""
from __future__ import annotations

import types
from typing import Annotated, Any, Union, get_args, get_origin

import pandas as pd
import pytest
from pydantic import BaseModel, BeforeValidator, ValidationError
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from juscraper.schemas import NumeroDeProcessoConferido
from juscraper.schemas.lote import IdsDoLote
from tests.schemas._registro import payload_minimo, resolve, schemas_mapeados

#: Itens tentados, em ordem, como o item válido de ``[<item>, " "]``.
_CANDIDATOS: tuple[Any, ...] = ("Fulano", "1", 1)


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


def _valida(schema: type[BaseModel], campo: str, valor: object) -> BaseModel:
    return schema.model_validate({**payload_minimo(schema), campo: valor})


def _item_valido(schema: type[BaseModel], campo: str) -> Any | None:
    for candidato in _CANDIDATOS:
        try:
            _valida(schema, campo, [candidato])
        except ValidationError:
            continue
        return candidato
    return None


def test_a_varredura_acha_os_filtros_de_lista():
    """Sem esta conferência, um erro na leitura das anotações esvaziaria a varredura em silêncio."""
    ids = {caso.id for caso in CAMPOS_DE_LISTA}
    esperados = {"InputCJSGTJSP.relator", "InputListarDecisoesFalcao.tribunais", "InputPesquisaPdpj.id_orgao_julgador"}
    assert esperados <= ids
    assert len(ids) > 30


@pytest.mark.parametrize(("schema", "campo"), CAMPOS_DE_LISTA)
def test_item_vazio_na_lista_e_recusado(schema: type[BaseModel], campo: str):
    with pytest.raises(ValidationError):
        _valida(schema, campo, [""])
    item = _item_valido(schema, campo)
    if item is not None:
        for valor in ([item, " "], [item, None], [item, float("nan")], [item, pd.NA], {item, " "}):
            with pytest.raises(ValidationError):
                _valida(schema, campo, valor)


@pytest.mark.parametrize(("schema", "campo"), CAMPOS_DE_LISTA)
def test_lista_vazia_e_sem_filtro(schema: type[BaseModel], campo: str):
    if campo == "paginas" or (schema.__name__, campo) == ("InputBaixarModaisSTM", "tipos"):
        pytest.skip("contrato próprio: lista vazia levanta ValidationError por desenho")
    assert getattr(_valida(schema, campo, []), campo) is None


@pytest.mark.parametrize(("schema", "campo"), CAMPOS_DE_LISTA)
def test_texto_solto_em_branco_e_sem_filtro(schema: type[BaseModel], campo: str):
    info = schema.model_fields[campo]
    if _item_valido(schema, campo) is None or not any(_tem_str(t) for t in _tipos_de_entrada(info)):
        pytest.skip("o campo não aceita texto solto")
    for branco in ("", " "):
        assert getattr(_valida(schema, campo, branco), campo) is None
