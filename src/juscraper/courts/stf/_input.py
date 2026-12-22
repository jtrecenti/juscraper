"""Validação local sem preencher limites de datas que o STF aceita abertos."""

from typing import Any, TypeVar

from pydantic import ValidationError

from juscraper.utils.params import (
    IntervaloDeDatas,
    converter_intervalo_usuario,
    normalize_datas,
    pop_datas_canonicas,
    raise_on_extra_kwargs,
)

from .schemas import _InputFiltrosSTF

_Input = TypeVar("_Input", bound=_InputFiltrosSTF)

# Limites ``(inicio, fim)`` de cada eixo de data (``"julgamento"``, ``"publicacao"``), como ``date``.
LimitesDatas = dict[str, IntervaloDeDatas]


def search_input(
    schema: type[_Input], method: str, pesquisa: str | None, kwargs: dict[str, Any],
) -> tuple[_Input, LimitesDatas]:
    """Valida a entrada sem completar os limites de data ausentes.

    Devolve também os limites lidos, em ``date``, para a divisão por data da
    coleta, que assim não relê o texto já convertido para o ``BACKEND_DATE_FORMAT``.
    """
    dates = normalize_datas(**kwargs)
    pop_datas_canonicas(kwargs)
    limites = {
        eixo: converter_intervalo_usuario(dates, f"data_{eixo}", schema.BACKEND_DATE_FORMAT)
        for eixo in ("julgamento", "publicacao")
    }
    try:
        # ``model_validate``: o ``None`` de ``pesquisa`` vira ``"*"`` no schema, que o construtor tipado não aceita.
        entrada = schema.model_validate(
            {"pesquisa": pesquisa, **{key: value for key, value in dates.items() if value is not None}, **kwargs}
        )
    except ValidationError as exc:
        raise_on_extra_kwargs(exc, method, schema_cls=schema)
        raise
    return entrada, limites
