"""``diretorio`` aceita texto ou :class:`~pathlib.Path` em todo schema e método público.

Os schemas com o campo o herdam de :class:`juscraper.schemas.DiretorioMixin`;
o método público que recebe ``diretorio`` declara um tipo com ``str`` e
``Path``, o que confere ``tests/schemas/test_diretorio_aceita_path_gates.py``.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.schemas import DiretorioMixin, DownloadPecasMixin
from tests.schemas._registro import payload_minimo, schemas_definidos

SCHEMAS_COM_DIRETORIO = [schema for schema in schemas_definidos() if "diretorio" in schema.model_fields]


def _junto_com_diretorio(schema: type) -> dict[str, object]:
    """Nos métodos que baixam peças, ``diretorio`` só vale com ``download_pecas=True`` (aviso ou erro sem ele)."""
    return {"download_pecas": True} if issubclass(schema, DownloadPecasMixin) else {}


def test_ha_schemas_com_diretorio():
    """Sem casos, os testes abaixo passariam vazios."""
    assert len(SCHEMAS_COM_DIRETORIO) >= 6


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
