"""``IdsDoLote``: um id ou uma coleção de ids de um lote, guardada como lista, sem conferir os itens.

Os campos que o usam têm os testes de comportamento no próprio tribunal
(``tests/tjsp/test_cpopg_schema.py``, ``tests/tse/test_inteiro_teor_schema.py``,
``tests/stm/``); aqui fica o tipo em si.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated, Any

import pandas as pd
import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError
from pydantic.fields import FieldInfo

from juscraper.schemas.lote import IdsDoLote, Recusa
from juscraper.utils.pagination import ImpressaoNaIdentidade
from tests.schemas._registro import INPUT_SCHEMAS, schemas_mapeados


def _tabela(df: pd.DataFrame) -> list[Any]:
    return list(df["id"])


class _Padrao(BaseModel):
    ids: Annotated[list[Any], IdsDoLote(str, recusa=Recusa("ids recusados", coluna="id")), ImpressaoNaIdentidade()]


def _dica_do_texto(valor: object) -> str:
    return "; use outro método" if isinstance(valor, str) else ""


class _SoColecao(BaseModel):
    ids: Annotated[
        list[Any],
        IdsDoLote(int, recusa=Recusa("ids só em coleção", coluna="id", dica=_dica_do_texto), id_solto=False),
    ]


class _ComTabela(BaseModel):
    ids: Annotated[
        list[Any],
        IdsDoLote(str | None, recusa=None, item=lambda v: str(v).strip(), tabela=_tabela),
    ]


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [("a", ["a"]), (["a", None, 3], ["a", None, 3]), (("a",), ["a"]), (pd.Series(["a", "b"]), ["a", "b"]), ([], [])],
)
def test_id_ou_colecao_vira_lista_sem_conferir_os_itens(entrada: object, esperado: list[Any]):
    assert _Padrao.model_validate({"ids": entrada}).ids == esperado


_DICA_DA_COLUNA = r'; para a tabela, passe a coluna dos ids, como df\["id"\]'


@pytest.mark.parametrize(
    ("entrada", "resto"),
    [
        (pd.DataFrame({"id": ["a"]}), "DataFrame" + _DICA_DA_COLUNA),
        ({"id": "a"}, "dict" + _DICA_DA_COLUNA),
        (b"a", "bytes"),
        (bytearray(b"a"), "bytearray"),
        (memoryview(b"a"), "memoryview"),
        (3, "int"),
        (None, "NoneType"),
    ],
)
def test_padrao_recusa_o_que_nao_e_colecao_de_ids_com_typeerror(entrada: object, resto: str):
    """A mensagem diz o tipo recebido e, à tabela e ao dicionário, a coluna a passar."""
    with pytest.raises(TypeError, match=rf"^ids recusados, não {resto}\.$"):
        _Padrao.model_validate({"ids": entrada})


@pytest.mark.parametrize(
    ("entrada", "resto"),
    [("1", "str; use outro método"), (1, "int"), ({"id": 1}, "dict" + _DICA_DA_COLUNA)],
)
def test_dica_da_recusa_vale_fora_da_tabela(entrada: object, resto: str):
    """A ``dica`` da :class:`Recusa` cobre o que não é tabela nem dicionário; estes recebem a da coluna."""
    with pytest.raises(TypeError, match=rf"^ids só em coleção, não {resto}\.$"):
        _SoColecao.model_validate({"ids": entrada})


def test_item_e_tabela():
    assert _ComTabela.model_validate({"ids": [" a ", 1]}).ids == ["a", "1"]
    assert _ComTabela.model_validate({"ids": " a "}).ids == ["a"]
    assert _ComTabela.model_validate({"ids": pd.DataFrame({"id": ["x", "y"]})}).ids == ["x", "y"]


@pytest.mark.parametrize("entrada", [{"id": "a"}, b"a", bytearray(b"a"), memoryview(b"a"), 3, None])
def test_sem_recusa_levanta_validation_error(entrada: object):
    with pytest.raises(ValidationError, match="não é id nem coleção de ids"):
        _ComTabela.model_validate({"ids": entrada})


def test_sem_recusa_nem_tabela_o_dataframe_nao_vira_os_nomes_das_colunas():
    # ``list[Any]`` do pydantic aceitaria o DataFrame, pelos nomes das colunas.
    with pytest.raises(ValidationError, match="não é id nem coleção de ids: DataFrame"):
        TypeAdapter(Annotated[list[Any], IdsDoLote(str, recusa=None)]).validate_python(pd.DataFrame({"id": ["a"]}))


def test_assinatura_anota_as_formas_aceitas():
    assert IdsDoLote(str, recusa=None).assinatura == str | Iterable[str]
    assert IdsDoLote(int, recusa=None, id_solto=False).assinatura == Iterable[int]
    assert IdsDoLote(str, recusa=None, tabela=_tabela).assinatura == pd.DataFrame | str | Iterable[str]


def test_marca_do_campo_convive_com_impressao_na_identidade():
    campo = _Padrao.model_fields["ids"]
    assert isinstance(IdsDoLote.no_campo(campo), IdsDoLote)
    assert ImpressaoNaIdentidade.no_campo(campo)

    class _SemMarca(BaseModel):
        ids: list[Any]

    assert IdsDoLote.no_campo(_SemMarca.model_fields["ids"]) is None


_NAO_SAO_COLECAO = {
    "dataframe": pd.DataFrame({"id": ["a"]}),
    "dict": {"id": "a"},
    "bytes": b"a",
    "bytearray": bytearray(b"a"),
    "memoryview": memoryview(b"a"),
}


def _campos_do_registro() -> list[tuple[str, FieldInfo, IdsDoLote]]:
    """``(Schema.campo, campo, marca)`` de cada campo com ``IdsDoLote`` dos schemas de entrada mapeados."""
    schemas = dict.fromkeys(par.schema for par in schemas_mapeados(INPUT_SCHEMAS))
    return [
        (f"{schema.__name__}.{nome}", campo, marca)
        for schema in schemas
        for nome, campo in schema.model_fields.items()
        if (marca := IdsDoLote.no_campo(campo)) is not None
    ]


def _validar(campo: FieldInfo, entrada: object) -> object:
    tipo: Any = Annotated[campo.annotation, *campo.metadata]
    return TypeAdapter(tipo).validate_python(entrada)


@pytest.mark.parametrize(
    ("campo", "entrada"),
    [
        pytest.param(campo, entrada, id=f"{nome}-{nome_da_entrada}")
        for nome, campo, marca in _campos_do_registro()
        for nome_da_entrada, entrada in _NAO_SAO_COLECAO.items()
        # O DataFrame fica de fora no campo que o lê por ``tabela``.
        if not (marca.tabela is not None and isinstance(entrada, pd.DataFrame))
    ],
)
def test_campo_do_registro_nao_percorre_o_que_nao_e_colecao(campo: FieldInfo, entrada: object):
    """Nenhum campo de lote lê a tabela, o dicionário ou os bytes pelas colunas, chaves ou bytes.

    O que não é coleção levanta o ``TypeError`` da ``recusa`` ou, sem ela, ``ValidationError``.
    """
    with pytest.raises((TypeError, ValidationError)):
        _validar(campo, entrada)


@pytest.mark.parametrize(
    ("nome", "campo", "recusa", "entrada"),
    [
        pytest.param(nome, campo, marca.recusa, entrada, id=f"{nome}-{type(entrada).__name__}")
        for nome, campo, marca in _campos_do_registro()
        if marca.recusa is not None
        for entrada in (_NAO_SAO_COLECAO["dataframe"], _NAO_SAO_COLECAO["dict"])
        if not (marca.tabela is not None and isinstance(entrada, pd.DataFrame))
    ],
)
def test_recusa_do_registro_diz_o_campo_o_tipo_e_a_coluna(nome: str, campo: FieldInfo, recusa: Recusa, entrada: object):
    """Todo campo com ``recusa`` responde à tabela e ao dicionário com a mesma forma de mensagem.

    O texto começa pelo nome do parâmetro, diz o tipo recebido e dá a coluna a
    passar (``df["<coluna>"]``).
    """
    with pytest.raises(TypeError) as erro:
        _validar(campo, entrada)
    mensagem = str(erro.value)
    assert mensagem.startswith(nome.split(".")[1] + " "), mensagem
    assert f", não {type(entrada).__name__};" in mensagem, mensagem
    assert f'como df["{recusa.coluna}"].' in mensagem, mensagem
