"""Guarda do estado-alvo dos schemas (`docs/_dev/docstrings.md` > **Estado-alvo e definição de pronto**)."""

from __future__ import annotations

import inspect
import re

from pydantic import BaseModel, Field

from juscraper.courts.stf.download import MAX_TAMANHO_PAGINA
from juscraper.courts.stf.schemas import InputListarDecisoesSTF
from juscraper.schemas import TamanhoPagina
from tests._ast_do_pacote import RAIZ_PACOTE, arquivos_do_pacote
from tests.schemas._registro import schemas_definidos
from tests.schemas.test_docstring_parity import filtros  # o gerador da página, carregado uma vez só
from tests.test_docs_readme_index import ancora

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
    os_dois: TamanhoPagina = Field(default=10, ge=5, le=10_000)
    so_minimo: int = Field(default=1, ge=1)
    so_maximo: int = Field(default=1, le=40)
    sem_limite: int = 1


def test_pagina_escreve_o_limite() -> None:
    assert [filtros.limite(_Limites, nome) for nome in _Limites.model_fields] == [
        "de 5 a 10.000",
        "mínimo 1",
        "máximo 40",
        None,
    ]
    limite_do_stf = filtros.limite(InputListarDecisoesSTF, "tamanho_pagina")
    assert limite_do_stf == f"de 1 a {MAX_TAMANHO_PAGINA}"
    assert f"padrão `{MAX_TAMANHO_PAGINA}`, {limite_do_stf})" in filtros.markdown()


#: Título de seção, com o id explícito (``{#...}``) quando houver.
_TITULO = re.compile(r"^#+ (.+?)(?: \{#([\w-]+)\})?$", re.MULTILINE)


def test_remissao_as_convencoes_aponta_para_secao_que_existe() -> None:
    convencoes = (RAIZ_PACOTE.parents[1] / "docs" / "api-conventions.qmd").read_text(encoding="utf-8")
    ids = {explicito or ancora(titulo) for titulo, explicito in _TITULO.findall(convencoes)}
    citados = [
        f"{rel}: #{alvo}"
        for arquivo, rel in arquivos_do_pacote()
        for alvo in re.findall(r"api-conventions\.qmd#([\w-]+)", arquivo.read_text(encoding="utf-8"))
    ]
    assert citados, "a varredura não achou nenhuma remissão às convenções"
    quebrados = [citado for citado in citados if citado.rsplit("#", 1)[1] not in ids]
    assert not quebrados, "Remissão a uma seção que não existe em docs/api-conventions.qmd:\n" + "\n".join(quebrados)
