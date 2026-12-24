"""Os casos de ``test_signature_types.py``: cada campo do schema que é parâmetro explícito do método.

``tests/schemas/test_signature_types.py`` confere a anotação de cada caso, e
``tests/schemas/test_signature_types_gates.py``, que toda data canônica dos métodos públicos é um caso.
"""
from __future__ import annotations

import inspect
import typing
from collections.abc import Callable
from functools import cache

from pydantic import BaseModel
from pydantic.fields import FieldInfo

from tests.schemas._registro import is_stub, schemas_mapeados


class Caso(typing.NamedTuple):
    schema: type[BaseModel]
    sigla: str
    metodo_nome: str
    campo: str
    metodo: Callable[..., object]
    info: FieldInfo
    parametro: inspect.Parameter


@cache
def casos() -> tuple[Caso, ...]:
    """Campos do schema que sao parametro explicito do endpoint ou do ``_download``.

    O endpoint e obrigatorio (``test_schema_coverage_gates`` garante que existe e nao
    e stub); so o ``<endpoint>_download`` pode faltar.
    """
    achados: list[Caso] = []
    for par in schemas_mapeados():
        schema = par.schema
        metodos = {par.endpoint: getattr(par.raspador, par.endpoint)}
        download = getattr(par.raspador, f"{par.endpoint}_download", None)
        if download is not None and not is_stub(download):
            metodos[f"{par.endpoint}_download"] = download
        for nome, metodo in metodos.items():
            parametros = inspect.signature(metodo).parameters
            achados.extend(
                Caso(schema, par.sigla, nome, campo, metodo, info, parametros[campo])
                for campo, info in schema.model_fields.items()
                if campo in parametros
            )
    return tuple(achados)
