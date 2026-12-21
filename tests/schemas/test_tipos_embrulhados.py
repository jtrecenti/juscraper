"""``InteiroSemBool``, ``TamanhoPagina`` e ``NoneUsaOPadrao`` embrulhados em outro ``Annotated``.

Do pydantic 2.9 (o piso) ao 2.11, o campo com ``Field()`` dentro do ``Annotated`` e outro
``= Field(...)`` atribuído junta os dois e guarda só um metadado de cada classe:
um segundo ``BeforeValidator`` apagava a recusa de ``bool`` e ``True`` passava
como 1 (run 50717944736, #1185). Os validadores comuns têm classe própria, e os
casos abaixo reprovam no piso se ela voltar a ser ``BeforeValidator``.
Ver ``docs/_dev/schemas.md`` > **Tipos comuns embrulhados**.
"""
from __future__ import annotations

from typing import Annotated

import numpy as np
import pytest
from pydantic import BaseModel, BeforeValidator, Field, ValidationError

from juscraper.schemas import BuscarEm, InteiroSemBool, NoneUsaOPadrao, TamanhoPagina


def _repassa(valor: object) -> object:
    return valor


class _TamanhoComOutroValidador(BaseModel):
    tamanho: Annotated[TamanhoPagina, BeforeValidator(_repassa)] = Field(default=10, le=40)


class _TamanhoNoneUsaOPadrao(BaseModel):
    tamanho: NoneUsaOPadrao[TamanhoPagina] = Field(default=10, le=40)


class _InteiroComFieldDentro(BaseModel):
    numero: Annotated[InteiroSemBool, BeforeValidator(_repassa), Field(ge=1)] = Field(default=3, le=40)


class _NoneComOutroValidador(BaseModel):
    buscar_em: Annotated[NoneUsaOPadrao[BuscarEm], BeforeValidator(_repassa), Field(description="x")] = Field(
        default="ementa"
    )


_CAMPOS_INTEIROS: list[tuple[type[BaseModel], str]] = [
    (_TamanhoComOutroValidador, "tamanho"),
    (_TamanhoNoneUsaOPadrao, "tamanho"),
    (_InteiroComFieldDentro, "numero"),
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


def test_none_usa_o_padrao() -> None:
    assert _TamanhoNoneUsaOPadrao.model_validate({"tamanho": None}).tamanho == 10
    assert _TamanhoNoneUsaOPadrao.model_validate({"tamanho": 20}).tamanho == 20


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
    assert inteiro == {"type": "integer", "minimum": 1, "maximum": 40}
    assert {"type": "null"} not in _TamanhoNoneUsaOPadrao.model_json_schema(mode="serialization")["properties"][
        "tamanho"
    ].get("anyOf", [])
