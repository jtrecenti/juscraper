"""Gate da assinatura: todo parâmetro de data canônica de um método público tem o campo no schema.

A anotação de cada parâmetro com campo no schema fica em ``tests/schemas/test_signature_types.py``.
"""
from __future__ import annotations

import inspect

from juscraper.common.datas import DATE_CANONICAL
from tests.schemas._registro import raspadores
from tests.schemas._signature_types import casos


def test_toda_data_canonica_dos_metodos_tem_o_campo_no_schema():
    """Parametro de ``DATE_CANONICAL`` de qualquer metodo publico e conferido pela regra do schema.

    Sem o campo no schema (metodo fora do registro, ``_download`` sem o campo), a assinatura ficaria
    sem ninguem que confira o ``date`` que o pipeline aceita.
    """
    conferidos = {(c.sigla, c.metodo_nome, c.campo) for c in casos()}
    soltos = [
        f"{sigla}.{nome}({parametro})"
        for sigla, cls in raspadores().items()
        for nome, metodo in inspect.getmembers(cls, inspect.isfunction)
        if not nome.startswith("_")
        for parametro in DATE_CANONICAL
        if parametro in inspect.signature(metodo).parameters and (sigla, nome, parametro) not in conferidos
    ]
    assert not soltos, f"parametro de data canonica sem campo no schema: {soltos}"
