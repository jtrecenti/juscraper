"""``IdsDoLote``: um id ou uma coleção de ids de um lote, guardada como lista, sem conferir os itens.

Os campos que o usam têm os testes de comportamento no próprio tribunal
(``tests/tjsp/test_cpopg_schema.py``, ``tests/tse/test_inteiro_teor_schema.py``,
``tests/stm/``); aqui fica o tipo em si.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Annotated, Any

import pandas as pd
import pytest
from pydantic import BaseModel, ValidationError

from juscraper.schemas.lote import IdsDoLote
from juscraper.utils.pagination import ImpressaoNaIdentidade


def _tabela(df: pd.DataFrame) -> list[Any]:
    return list(df["id"])


class _Padrao(BaseModel):
    ids: Annotated[list[Any], IdsDoLote(str, recusa="recusado"), ImpressaoNaIdentidade()]


class _SoColecao(BaseModel):
    ids: Annotated[list[Any], IdsDoLote(int, recusa=lambda v: f"não {type(v).__name__}", id_solto=False)]


class _ComTabela(BaseModel):
    ids: Annotated[
        list[Any],
        IdsDoLote(str | None, recusa=None, item=lambda v: str(v).strip(), tabela=_tabela, recusados=(Mapping,)),
    ]


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [("a", ["a"]), (["a", None, 3], ["a", None, 3]), (("a",), ["a"]), (pd.Series(["a", "b"]), ["a", "b"]), ([], [])],
)
def test_id_ou_colecao_vira_lista_sem_conferir_os_itens(entrada: object, esperado: list[Any]):
    assert _Padrao.model_validate({"ids": entrada}).ids == esperado


@pytest.mark.parametrize("entrada", [pd.DataFrame({"id": ["a"]}), {"id": "a"}, b"a", bytearray(b"a"), 3, None])
def test_padrao_recusa_o_que_nao_e_colecao_de_ids_com_typeerror(entrada: object):
    with pytest.raises(TypeError, match=r"^recusado$"):
        _Padrao.model_validate({"ids": entrada})


@pytest.mark.parametrize(("entrada", "tipo"), [("1", "str"), (1, "int")])
def test_sem_id_solto_recusa_o_texto_com_a_mensagem_da_funcao(entrada: object, tipo: str):
    with pytest.raises(TypeError, match=rf"^não {tipo}$"):
        _SoColecao.model_validate({"ids": entrada})


def test_item_e_tabela():
    assert _ComTabela.model_validate({"ids": [" a ", 1]}).ids == ["a", "1"]
    assert _ComTabela.model_validate({"ids": " a "}).ids == ["a"]
    assert _ComTabela.model_validate({"ids": pd.DataFrame({"id": ["x", "y"]})}).ids == ["x", "y"]
    assert _ComTabela.model_validate({"ids": b"a"}).ids == ["97"]  # fora de ``recusados``: percorrido


@pytest.mark.parametrize("entrada", [{"id": "a"}, 3])
def test_sem_recusa_o_valor_segue_ao_pydantic(entrada: object):
    with pytest.raises(ValidationError):
        _ComTabela.model_validate({"ids": entrada})


def test_assinatura_anota_as_formas_aceitas():
    assert IdsDoLote(str, recusa="").assinatura == str | Iterable[str]
    assert IdsDoLote(int, recusa="", id_solto=False).assinatura == Iterable[int]
    assert IdsDoLote(str, recusa="", tabela=_tabela).assinatura == pd.DataFrame | str | Iterable[str]


def test_marca_do_campo_convive_com_impressao_na_identidade():
    campo = _Padrao.model_fields["ids"]
    assert isinstance(IdsDoLote.no_campo(campo), IdsDoLote)
    assert ImpressaoNaIdentidade.no_campo(campo)
    assert IdsDoLote.no_campo(_SoColecao.model_fields["ids"]) is not None

    class _SemMarca(BaseModel):
        ids: list[Any]

    assert IdsDoLote.no_campo(_SemMarca.model_fields["ids"]) is None
