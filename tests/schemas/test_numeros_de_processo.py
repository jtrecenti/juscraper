"""Campo de números de processo a consultar confere o número no schema (``NumeroDeProcessoConferido``).

A regra vale
para todo campo dos ``Input*`` de ``tests/schemas/_registro.py`` com nome de
número de processo (:data:`_NOMES`) que aceita lista, pela anotação ou por
``IdsDoLote``:

- o campo declara :class:`~juscraper.schemas.NumeroDeProcessoConferido`;
- o número solto vazio, em branco, sem os dígitos do campo ou com letras
  levanta ``ValidationError``, e o válido passa;
- na lista, o campo de lote (``IdsDoLote``) aceita o item inválido, que a
  consulta faz linha ``entrada_invalida`` sem pedido (os testes de contrato de
  cada tribunal conferem), e guarda a célula vazia como ``None``; o campo sem
  lote (DataJud, que não tem uma linha por número) confere cada item, em toda
  coleção que o tipo aceita, e levanta.

Antes, nove desses campos não conferiam nada, e o DataJud conferia no client,
com um aviso, e ignorava o processo.
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable
from typing import Any

import pandas as pd
import pytest
from pydantic import BaseModel, ValidationError
from pydantic.fields import FieldInfo

from juscraper.common.celula import celula_vazia
from juscraper.schemas import NumeroDeProcessoConferido
from juscraper.schemas.lote import IdsDoLote
from tests._tooling import exigir_sem_sobra
from tests.schemas._filtro_de_lista_sem_item_vazio import _tem_lista
from tests.schemas._registro import payload_minimo, resolve, schemas_mapeados

#: Nomes de campo de número de processo nos ``Input*``.
_NOMES = frozenset({"id_cnj", "numero_processo", "numeros_processo", "processo", "processos"})

#: Campos com esses nomes que não recebem o número CNJ, com o motivo.
_SEM_NUMERO_CNJ = {
    ("InputListarPecasSTF", "processos"): "o STF acha o processo pela classe e número ou pelo incidente",
    ("InputConsultarProcessosSTF", "processos"): "o STF acha o processo pela classe e número ou pelo incidente",
}

_CNJ = "1000000-00.2024.8.26.0100"
#: Número solto que nenhum campo aceita: vazio, em branco, curto, só letras, com letra junto dos 20 dígitos
#: e com os 20 dígitos fora do ASCII (de largura cheia), que ``clean_cnj`` guardaria.
_INVALIDOS = ("", " ", "123", "abc", f"{_CNJ}x", "１０００００００００２０２４８２６０１００")
#: As coleções que o pydantic aceita como ``list``, além da própria lista.
_COLECOES: tuple[Callable[[list[Any]], Iterable[Any]], ...] = (list, tuple, set, frozenset, deque, pd.Series, iter)


def _e_lote(info: FieldInfo) -> bool:
    return IdsDoLote.no_campo(info) is not None


def _campos() -> list[Any]:
    vistos: set[tuple[str, str]] = set(_SEM_NUMERO_CNJ)
    casos = []
    for mapeado in schemas_mapeados():
        schema = resolve(mapeado.modulo, mapeado.classe)
        for campo, info in schema.model_fields.items():
            chave = (schema.__name__, campo)
            if chave in vistos or campo not in _NOMES or not (_e_lote(info) or _tem_lista(info.annotation)):
                continue
            vistos.add(chave)
            casos.append(pytest.param(schema, campo, id=f"{schema.__name__}.{campo}"))
    return casos


CAMPOS = _campos()


def _valida(schema: type[BaseModel], campo: str, valor: object) -> BaseModel:
    return schema.model_validate({**payload_minimo(schema), campo: valor})


def _marca(schema: type[BaseModel], campo: str) -> NumeroDeProcessoConferido | None:
    return NumeroDeProcessoConferido.no_campo(schema.model_fields[campo])


def test_a_varredura_acha_as_consultas():
    """Sem esta conferência, um erro na leitura das anotações esvaziaria a varredura em silêncio."""
    ids = {caso.id for caso in CAMPOS}
    esperados = {
        "InputCPOPGEsaj.id_cnj",
        "InputCPOSGTJMG.id_cnj",
        "InputCpopgTRF.id_cnj",
        "InputCposgTRF1.id_cnj",
        "InputCpopgTRF6.id_cnj",
        "InputCPOPGJusBR.id_cnj",
        "InputCnjPdpj.id_cnj",
        "InputListarProcessosDataJud.numero_processo",
        "InputContarProcessosDataJud.numero_processo",
    }
    assert esperados <= ids
    assert len(ids) >= 13


def test_excecoes_ainda_existem():
    campos = {(resolve(m.modulo, m.classe).__name__, c) for m in schemas_mapeados() for c in m.schema.model_fields}
    exigir_sem_sobra("_SEM_NUMERO_CNJ", _SEM_NUMERO_CNJ, campos)


@pytest.mark.parametrize(("schema", "campo"), CAMPOS)
def test_campo_declara_a_conferencia(schema: type[BaseModel], campo: str):
    marca = _marca(schema, campo)
    assert marca is not None, f"{schema.__name__}.{campo}: declare NumeroDeProcessoConferido no Annotated"
    # Sem lote, não há linha entrada_invalida: o item inválido tem de ser recusado no schema.
    assert marca.na_lista is not _e_lote(schema.model_fields[campo])


@pytest.mark.parametrize(("schema", "campo"), CAMPOS)
def test_numero_solto_invalido_levanta(schema: type[BaseModel], campo: str):
    _valida(schema, campo, _CNJ)
    for invalido in _INVALIDOS:
        with pytest.raises(ValidationError):
            _valida(schema, campo, invalido)


@pytest.mark.parametrize(("schema", "campo"), CAMPOS)
def test_item_invalido_da_lista(schema: type[BaseModel], campo: str):
    for invalido in (*_INVALIDOS, None, float("nan")):
        if _e_lote(schema.model_fields[campo]):
            guardado = None if celula_vazia(invalido) else invalido
            assert getattr(_valida(schema, campo, [_CNJ, invalido]), campo) == [_CNJ, guardado]
        else:
            for colecao in _COLECOES:
                _valida(schema, campo, colecao([_CNJ]))
                with pytest.raises(ValidationError):
                    _valida(schema, campo, colecao([_CNJ, invalido]))
