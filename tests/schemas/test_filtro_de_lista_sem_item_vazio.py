"""Filtro que aceita lista recusa o item vazio no schema, e o texto solto em branco é "sem filtro".

A convenção vale para todo campo dos ``Input*`` de
``tests/schemas/_registro.py`` que aceita lista, pela anotação ou pelo
``json_schema_input_type`` de um ``BeforeValidator`` (como :data:`IdFiltro`):

- ``[""]``, ``[<item válido>, " "]``, ``[<item válido>, None]``,
  ``[<item válido>, nan]``, ``[<item válido>, pd.NA]`` e o conjunto
  ``{<item válido>, " "}`` (que o pydantic converte em lista) levantam
  ``ValidationError``, que no campo com :data:`~juscraper.schemas.types.SemItemVazio`
  diz ``<campo> não aceita item vazio``; antes, o download descartava o item vazio, e
  ``["", ""]`` buscava sem o filtro;
- ``[]`` devolve ``None`` (salvo ``paginas`` e ``InputBaixarModaisSTM.tipos``,
  que têm contrato próprio, e ``InputCJSGTJRO.tipo``, em que o portal sempre
  filtra pelo tipo, e a lista vazia vale o padrão, a ementa e o acórdão);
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

from typing import Any

import pandas as pd
import pytest
from pydantic import BaseModel, ValidationError

from juscraper.schemas.types import SemItemVazio
from tests.schemas._filtro_de_lista_sem_item_vazio import CAMPOS_DE_LISTA, _tem_str, _tipos_de_entrada
from tests.schemas._registro import payload_minimo

#: Itens tentados, em ordem, como o item válido de ``[<item>, " "]``.
_CANDIDATOS: tuple[Any, ...] = ("Fulano", "1", 1)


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
    # O campo com ``SemItemVazio`` diz qual filtro recusou; o de domínio próprio recusa pelo tipo.
    mensagem = f"{campo} não aceita item vazio" if SemItemVazio in schema.model_fields[campo].metadata else None
    with pytest.raises(ValidationError, match=mensagem):
        _valida(schema, campo, [""])
    item = _item_valido(schema, campo)
    if item is not None:
        for valor in ([item, " "], [item, None], [item, float("nan")], [item, pd.NA]):
            with pytest.raises(ValidationError, match=mensagem):
                _valida(schema, campo, valor)
        # Do conjunto, o campo sem texto (de inteiros) recusa o " " pelo tipo, antes de montar a lista.
        de_texto = any(_tem_str(t) for t in _tipos_de_entrada(schema.model_fields[campo]))
        with pytest.raises(ValidationError, match=mensagem if de_texto else None):
            _valida(schema, campo, {item, " "})


# Contratos próprios: ``InputBaixarModaisSTM.tipos`` recusa a lista vazia por desenho; no ``tipo`` do TJRO, a lista
# vazia vale o padrão, porque o portal não busca sem tipo (``test_cjsg_schema.py`` do TJRO).
_LISTA_VAZIA_COM_CONTRATO_PROPRIO = {("InputBaixarModaisSTM", "tipos"), ("InputCJSGTJRO", "tipo")}


def _lista_vazia_e_sem_filtro(schema: type[BaseModel], campo: str) -> bool:
    """Fora ``paginas`` e os campos de :data:`_LISTA_VAZIA_COM_CONTRATO_PROPRIO`."""
    return campo != "paginas" and (schema.__name__, campo) not in _LISTA_VAZIA_COM_CONTRATO_PROPRIO


def _aceita_texto_solto(schema: type[BaseModel], campo: str) -> bool:
    info = schema.model_fields[campo]
    return _item_valido(schema, campo) is not None and any(_tem_str(t) for t in _tipos_de_entrada(info))


_SEM_FILTRO_COM_LISTA_VAZIA = [caso for caso in CAMPOS_DE_LISTA if _lista_vazia_e_sem_filtro(*caso.values)]
_COM_TEXTO_SOLTO = [caso for caso in CAMPOS_DE_LISTA if _aceita_texto_solto(*caso.values)]


@pytest.mark.parametrize(("schema", "campo"), _SEM_FILTRO_COM_LISTA_VAZIA)
def test_lista_vazia_e_sem_filtro(schema: type[BaseModel], campo: str):
    assert getattr(_valida(schema, campo, []), campo) is None


@pytest.mark.parametrize(("schema", "campo"), _COM_TEXTO_SOLTO)
def test_texto_solto_em_branco_e_sem_filtro(schema: type[BaseModel], campo: str):
    for branco in ("", " "):
        assert getattr(_valida(schema, campo, branco), campo) is None
