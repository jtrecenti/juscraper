"""A lista "Filtros disponíveis:" de cada notebook de ``docs/notebooks/`` só cita campos do schema do ``cjsg``.

O ``nbmake`` só executa as células de código: o notebook do TJPB listava
``nr_processo`` e ``id_classe_judicial`` depois de os filtros mudarem de nome.
"""

import json
import re
from pathlib import Path

import pytest

from tests.schemas._registro import EXPECTED_COURT_SCHEMAS, resolve

NOTEBOOKS = Path(__file__).resolve().parents[1] / "docs" / "notebooks"
_ENTRE_PARENTESES = re.compile(r"\([^)]*\)")


def _listas() -> dict[str, str]:
    return {
        caminho.stem: linha
        for caminho in sorted(NOTEBOOKS.glob("*.ipynb"))
        for celula in json.loads(caminho.read_text(encoding="utf-8"))["cells"]
        if celula["cell_type"] == "markdown"
        for linha in "".join(celula["source"]).splitlines()
        if linha.startswith("Filtros disponíveis:")
    }


LISTAS = _listas()


def test_ha_listas_para_conferir():
    # Quem muda a frase de um destes notebooks o tira da conferência; quem a põe em outro, acrescenta a sigla.
    assert set(LISTAS) == {"tjes", "tjpb", "tjpi", "tjrn", "tjro", "tjrr", "tjsc", "trf2", "trf4"}


@pytest.mark.parametrize("sigla", LISTAS)
def test_filtros_listados_existem_no_schema(sigla):
    # Entre parênteses vêm os valores aceitos, e depois do ponto, outros assuntos, como as colunas.
    lista = _ENTRE_PARENTESES.sub("", LISTAS[sigla]).split(".")[0]
    citados = set(re.findall(r"`([^`]+)`", lista))
    assert citados, f"{sigla}.ipynb: nenhum filtro lido em {lista!r}"
    schema = resolve(*EXPECTED_COURT_SCHEMAS[sigla, "cjsg"])
    assert citados <= set(schema.model_fields), f"{sigla}.ipynb cita filtros que {schema.__name__} não tem"
