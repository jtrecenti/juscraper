"""Guarda do estado-alvo das docstrings de schema (``docs/_dev/docstrings.md`` > **Estado-alvo e definição de pronto**).

A docstring de ``Input*``/``Output*`` diz numa linha de que método são os
filtros ou as colunas; o resto vai na ``Field(description=...)``, no
``Returns:`` do método ou num comentário. O limite numérico de um filtro é
restrição do campo (``ge``/``le``), e a página de filtros o escreve a partir
dela, sem que a descrição repita o número.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

from pydantic import BaseModel, Field

from juscraper.courts.stf.download import MAX_TAMANHO_PAGINA
from juscraper.courts.stf.schemas import InputListarDecisoesSTF
from tests._tooling import carregar_script
from tests.schemas._registro import schemas_definidos

filtros = carregar_script("docs_filtros", Path(__file__).resolve().parents[2] / "docs" / "_filtros.py")

#: O limite escrito à mão no começo de uma frase da descrição: "De 1 a 250", "Mínimo 1", "máximo 10.000".
#: No meio da frase, "de N a M" é dado do acervo, como os anos dos Tribunais de Alçada do TJRJ.
_LIMITE_NA_DESCRICAO = re.compile(r"(?:^|[.;]\s+)(?:de \d[\d.]* a \d|mínimo:? \d|máximo:? \d)", re.IGNORECASE)


def _schemas_de_entrada_e_saida() -> list[type[BaseModel]]:
    return [s for s in schemas_definidos() if s.__name__.lstrip("_").startswith(("Input", "Output"))]


def test_docstring_de_schema_tem_uma_linha() -> None:
    longas = [
        f"{schema.__module__}.{schema.__name__}: {len(doc.splitlines())} linhas"
        for schema in _schemas_de_entrada_e_saida()
        if (doc := inspect.cleandoc(vars(schema).get("__doc__") or "")).count("\n")
    ]
    assert not longas, (
        "Docstring de Input*/Output* tem uma linha; o que vale para um filtro vai na Field(description=...), "
        "o que vale para uma coluna, no Returns: do método, e o que explica o código, num comentário:\n"
        + "\n".join(longas)
    )


def test_descricao_nao_repete_limite() -> None:
    repetidos = sorted(
        {
            f"{schema.__name__}.{nome}: {info.description!r}"
            for schema in schemas_definidos()
            for nome, info in schema.model_fields.items()
            if info.description and _LIMITE_NA_DESCRICAO.search(info.description)
        }
    )
    assert not repetidos, (
        "O limite numérico vai na restrição do campo (Field(ge=..., le=CONSTANTE)), e a página de filtros o "
        "escreve a partir dela; a descrição não repete o número:\n" + "\n".join(repetidos)
    )


class _Limites(BaseModel):
    os_dois: int = Field(default=1, ge=1, le=10_000)
    so_minimo: int = Field(default=1, ge=1)
    so_maximo: int = Field(default=1, le=40)
    sem_limite: int = 1


def test_pagina_escreve_o_limite() -> None:
    assert [filtros.limite(_Limites, nome) for nome in _Limites.model_fields] == [
        "de 1 a 10.000",
        "mínimo 1",
        "máximo 40",
        None,
    ]
    assert filtros.limite(InputListarDecisoesSTF, "tamanho_pagina") == f"de 1 a {MAX_TAMANHO_PAGINA}"
    assert f"padrão `{MAX_TAMANHO_PAGINA}`, de 1 a {MAX_TAMANHO_PAGINA})" in filtros.markdown()
