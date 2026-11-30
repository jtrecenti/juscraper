"""Validação local sem preencher limites de datas que o STF aceita abertos."""

from datetime import date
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

# Limites ``(inicio, fim)`` de cada eixo de data (``"julgamento"``, ``"publicacao"``), como ``date``.
LimitesDatas = dict[str, tuple[date | None, date | None]]


def search_input(
    schema: type[_Input], method: str, pesquisa: str | None, kwargs: dict[str, Any],
) -> tuple[_Input, LimitesDatas]:
    """Normaliza aliases sem completar os limites de data ausentes.

    Devolve também os limites lidos, em ``date``, para a divisão por data da
    coleta, que assim não relê o texto já convertido para o ``BACKEND_DATE_FORMAT``.
    """
    pesquisa = normalize_pesquisa(pesquisa, **kwargs)
    dates = normalize_datas(**kwargs)
    pop_normalize_aliases(kwargs, include_canonical=True)
    limites = {
        eixo: converter_intervalo_usuario(dates, f"data_{eixo}", schema.BACKEND_DATE_FORMAT)
        for eixo in ("julgamento", "publicacao")
    }
    try:
        entrada = schema(
            pesquisa=pesquisa,
            **{key: value for key, value in dates.items() if value is not None},
            **kwargs,
        )
    except ValidationError as exc:
        raise_on_extra_kwargs(exc, method, schema_cls=schema)
        raise
    return entrada, limites
