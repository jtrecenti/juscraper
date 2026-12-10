"""``diretorio`` aceita texto ou :class:`~pathlib.Path` em todo schema e método público.

Os schemas com o campo o herdam de :class:`juscraper.schemas.DiretorioMixin`;
o método público que recebe ``diretorio`` declara um tipo com ``str`` e
``Path``. Um ``diretorio: str | None`` novo reprova aqui: o editor e o mypy de
quem usa recusariam o ``Path`` que o método aceita.
"""
from __future__ import annotations

import inspect
import typing
from pathlib import Path

import pytest
from pydantic import ValidationError

from juscraper.schemas import DiretorioMixin, DownloadPecasMixin
from tests.schemas._registro import metodos_publicos, payload_minimo, raspadores, schemas_definidos

SCHEMAS_COM_DIRETORIO = [schema for schema in schemas_definidos() if "diretorio" in schema.model_fields]


def _junto_com_diretorio(schema: type) -> dict[str, object]:
    """Nos métodos que baixam peças, ``diretorio`` só vale com ``download_pecas=True`` (aviso ou erro sem ele)."""
    return {"download_pecas": True} if issubclass(schema, DownloadPecasMixin) else {}


def _metodos_com_diretorio() -> list[tuple[str, object]]:
    casos = {}
    for raspador in raspadores().values():
        for nome, chave in metodos_publicos(raspador).items():
            metodo = getattr(raspador, nome)
            if "diretorio" in inspect.signature(metodo).parameters:
                casos[chave] = metodo
    return sorted(casos.items())


METODOS_COM_DIRETORIO = _metodos_com_diretorio()


def test_ha_schemas_e_metodos_com_diretorio():
    """Sem casos, os testes abaixo passariam vazios."""
    assert len(SCHEMAS_COM_DIRETORIO) >= 6
    assert len(METODOS_COM_DIRETORIO) >= 20


@pytest.mark.parametrize("schema", SCHEMAS_COM_DIRETORIO, ids=lambda schema: schema.__qualname__)
def test_schema_com_diretorio_herda_o_mixin(schema):
    assert issubclass(schema, DiretorioMixin), f"{schema.__qualname__}: herdar DiretorioMixin, sem redeclarar o campo"
    assert schema.model_fields["diretorio"].annotation == DiretorioMixin.model_fields["diretorio"].annotation


@pytest.mark.parametrize("schema", SCHEMAS_COM_DIRETORIO, ids=lambda schema: schema.__qualname__)
def test_schema_aceita_path_e_texto_e_recusa_numero(schema, tmp_path):
    payload = {**payload_minimo(schema), **_junto_com_diretorio(schema)}
    assert schema.model_validate({**payload, "diretorio": tmp_path}).diretorio == tmp_path
    assert schema.model_validate({**payload, "diretorio": "pdfs/"}).diretorio == "pdfs/"
    with pytest.raises(ValidationError, match="diretorio"):
        schema.model_validate({**payload, "diretorio": 1})


@pytest.mark.parametrize(("chave", "metodo"), METODOS_COM_DIRETORIO, ids=[chave for chave, _ in METODOS_COM_DIRETORIO])
def test_metodo_publico_declara_diretorio_com_path(chave, metodo):
    anotacao = typing.get_type_hints(metodo)["diretorio"]
    tipos = typing.get_args(anotacao) or (anotacao,)
    assert {str, Path} <= set(tipos), f"{chave}: diretorio deve ser str | Path (| None), e não {anotacao}"
