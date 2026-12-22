"""``TamanhoPagina`` e ``NoneUsaOPadrao`` embrulhados em outro ``Annotated``, e o JSON schema dos schemas.

Reprova no piso do pydantic se a classe própria dos validadores sumir. Ver
``docs/_dev/schemas.md`` > **Tipos comuns embrulhados**.
"""
from __future__ import annotations

import typing
from typing import Annotated

import numpy as np
import pytest
from pydantic import BaseModel, BeforeValidator, Field, ValidationError
from pydantic.errors import PydanticInvalidForJsonSchema

from juscraper.schemas import BuscarEm, NoneUsaOPadrao, TamanhoPagina
from juscraper.schemas import types as tipos_comuns
from tests.schemas._registro import schemas_mapeados


def _repassa(valor: object) -> object:
    return valor


class _TamanhoComOutroValidador(BaseModel):
    tamanho: Annotated[TamanhoPagina, BeforeValidator(_repassa)] = Field(default=10, le=40)


class _TamanhoNoneUsaOPadrao(BaseModel):
    tamanho: NoneUsaOPadrao[TamanhoPagina] = Field(default=10, le=40)


class _NoneComOutroValidador(BaseModel):
    buscar_em: Annotated[NoneUsaOPadrao[BuscarEm], BeforeValidator(_repassa), Field(description="x")] = Field(
        default="ementa"
    )


_CAMPOS_INTEIROS: list[tuple[type[BaseModel], str]] = [
    (_TamanhoComOutroValidador, "tamanho"),
    (_TamanhoNoneUsaOPadrao, "tamanho"),
]


@pytest.mark.parametrize(("modelo", "campo"), _CAMPOS_INTEIROS, ids=[m.__name__ for m, _ in _CAMPOS_INTEIROS])
@pytest.mark.parametrize("booleano", [True, np.True_], ids=["bool", "numpy_bool"])
def test_recusa_bool_sobrevive_ao_embrulho(modelo: type[BaseModel], campo: str, booleano: object) -> None:
    with pytest.raises(ValidationError, match="não bool"):
        modelo(**{campo: booleano})


@pytest.mark.parametrize(("modelo", "campo"), _CAMPOS_INTEIROS, ids=[m.__name__ for m, _ in _CAMPOS_INTEIROS])
def test_limites_sobrevivem_ao_embrulho(modelo: type[BaseModel], campo: str) -> None:
    assert getattr(modelo(**{campo: "7"}), campo) == 7
    for fora in (0, 41):
        with pytest.raises(ValidationError):
            modelo(**{campo: fora})


def test_none_usa_o_padrao_ao_lado_de_outro_validador() -> None:
    assert _NoneComOutroValidador.model_validate({"buscar_em": None}).buscar_em == "ementa"
    assert _NoneComOutroValidador.model_validate({"buscar_em": "inteiro_teor"}).buscar_em == "inteiro_teor"
    with pytest.raises(ValidationError):
        _NoneComOutroValidador.model_validate({"buscar_em": "tudo"})


def test_none_usa_o_padrao_no_json_schema() -> None:
    """A entrada aceita ``null``, com os limites do campo; a saída nunca é ``null``."""
    entrada = _TamanhoNoneUsaOPadrao.model_json_schema(mode="validation")["properties"]["tamanho"]
    inteiro, nulo = entrada["anyOf"]
    assert nulo == {"type": "null"}
    assert (inteiro["type"], inteiro["maximum"]) == ("integer", 40)
    assert {"type": "null"} not in _TamanhoNoneUsaOPadrao.model_json_schema(mode="serialization")["properties"][
        "tamanho"
    ].get("anyOf", [])


class _TamanhoComLimiteProprio(BaseModel):
    tamanho: TamanhoPagina = Field(default=10, ge=5)


def test_limite_proprio_do_campo_prevalece_sobre_o_piso_do_tipo() -> None:
    """O ``ge`` do campo (``ge=5`` do ComunicaCNJ, ``ge=10`` do DataJud) não cede ao piso do tipo."""
    with pytest.raises(ValidationError):
        _TamanhoComLimiteProprio(tamanho=3)


def test_tipos_comuns_nao_usam_before_validator_comum() -> None:
    """Todo ``BeforeValidator`` de ``schemas/types.py`` é um ``_ValidadorComum``, que não some ao lado de outro."""
    comuns = [
        (nome, metadado)
        for nome, tipo in vars(tipos_comuns).items()
        if typing.get_origin(tipo) is Annotated
        for metadado in tipo.__metadata__
        if type(metadado) is BeforeValidator
    ]
    assert not comuns


def test_campo_none_usa_o_padrao_tem_default() -> None:
    """Sem ``default``, o ``None`` levantaria ``SchemaError`` em vez de virar o padrão."""
    marca = typing.get_args(NoneUsaOPadrao)[1]
    sem_default = [
        (par.schema.__name__, nome)
        for par in schemas_mapeados()
        for nome, campo in par.schema.model_fields.items()
        if marca in campo.metadata and campo.is_required()
    ]
    assert not sem_default


def _chaves_cruas(no: object) -> list[str]:
    """Chaves de restrição do pydantic (``ge``, ``gt``...) que vazaram para o JSON schema, que não as conhece.

    Os filhos de ``properties`` e ``$defs`` são nomes de campo e de modelo, e não chaves de restrição.
    """
    if isinstance(no, list):
        return [cru for valor in no for cru in _chaves_cruas(valor)]
    if not isinstance(no, dict):
        return []
    crus = [chave for chave in no if chave in {"ge", "gt", "le", "lt"}]
    for chave, valor in no.items():
        filhos = valor.values() if chave in {"properties", "$defs"} and isinstance(valor, dict) else [valor]
        crus += [cru for filho in filhos for cru in _chaves_cruas(filho)]
    return crus


def test_json_schema_sem_restricao_crua() -> None:
    """Restrição que fica depois de um validador sai crua (``"ge": 1``), e não como ``minimum``.

    Os schemas com campo ``DataFrame`` não geram JSON schema e ficam de fora.
    """
    crus = []
    for par in schemas_mapeados():
        for modo in ("validation", "serialization"):
            try:
                js = par.schema.model_json_schema(mode=modo)
            except PydanticInvalidForJsonSchema:
                continue
            crus += [(par.schema.__name__, modo, cru) for cru in _chaves_cruas(js)]
    assert not crus
