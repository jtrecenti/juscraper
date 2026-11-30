"""Validação local sem preencher limites de datas que o STF aceita abertos."""

from typing import Any, TypeVar

from pydantic import ValidationError

from juscraper.utils.params import (
    converter_intervalo_usuario,
    normalize_datas,
    normalize_pesquisa,
    pop_normalize_aliases,
    raise_on_extra_kwargs,
)

from .schemas import _InputFiltrosSTF

_Input = TypeVar("_Input", bound=_InputFiltrosSTF)


def search_input(schema: type[_Input], method: str, pesquisa: str | None, kwargs: dict[str, Any]) -> _Input:
    """Normaliza aliases sem completar os limites de data ausentes."""
    pesquisa = normalize_pesquisa(pesquisa, **kwargs)
    dates = normalize_datas(**kwargs)
    pop_normalize_aliases(kwargs, include_canonical=True)
    for rotulo in ("data_julgamento", "data_publicacao"):
        converter_intervalo_usuario(dates, rotulo, schema.BACKEND_DATE_FORMAT)
    try:
        return schema(
            pesquisa=pesquisa,
            **{key: value for key, value in dates.items() if value is not None},
            **kwargs,
        )
    except ValidationError as exc:
        raise_on_extra_kwargs(exc, method, schema_cls=schema)
        raise
