"""Guarda do estado-alvo dos schemas (`docs/_dev/docstrings.md` > **Estado-alvo e definição de pronto**)."""

from __future__ import annotations

import inspect
import re
from functools import cache

from pydantic import BaseModel, Field

from juscraper.courts.stf.download import MAX_TAMANHO_PAGINA
from juscraper.courts.stf.schemas import InputListarDecisoesSTF
from juscraper.schemas import TamanhoPagina
from tests._ast_do_pacote import RAIZ_PACOTE, arquivos_do_pacote
from tests.schemas._registro import (
    INPUT_SCHEMAS,
    OUTPUT_SCHEMAS,
    metodos_publicos,
    modulos,
    schemas_definidos,
    schemas_mapeados,
)
from tests.schemas.test_docstring_parity import filtros  # o gerador da página, carregado uma vez só
from tests.test_docs_readme_index import ancora

#: O limite escrito à mão no começo de uma frase da descrição: "De 1 a 250", "Mínimo 1", "máximo 10.000".
#: No meio da frase, "de N a M" é dado do acervo, como os anos dos Tribunais de Alçada do TJRJ.
_LIMITE_NA_DESCRICAO = re.compile(r"(?:^|[.;]\s+)(?:de \d[\d.]* a \d|mínimo:? \d|máximo:? \d)", re.IGNORECASE)


def _modelos_do_pacote() -> list[type[BaseModel]]:
    """Todo modelo pydantic definido no pacote, e não só nos módulos de schemas."""
    return [
        obj
        for mod in modulos()
        for obj in vars(mod).values()
        if inspect.isclass(obj) and issubclass(obj, BaseModel) and obj.__module__ == mod.__name__
    ]


def _docstring(modelo: type[BaseModel]) -> str:
    return inspect.cleandoc(vars(modelo).get("__doc__") or "")


def test_docstring_de_modelo_tem_uma_linha() -> None:
    modelos = _modelos_do_pacote()
    assert set(schemas_definidos()) <= set(modelos), "a varredura do pacote perdeu modelos dos módulos de schemas"
    longas = [
        f"{modelo.__module__}.{modelo.__name__}: {len(doc.splitlines())} linhas"
        for modelo in modelos
        if (doc := _docstring(modelo)).count("\n") or not doc
    ]
    assert not longas, (
        "Docstring de modelo pydantic (Input*, Output*, base ou mixin) tem uma linha; o que vale para um filtro "
        "vai na Field(description=...), o que vale para uma coluna, no Returns: do método, e o que explica o "
        "código, num comentário:\n" + "\n".join(longas)
    )


#: ``:meth:`Classe.metodo``` ou só ``:meth:`metodo```, com ou sem o caminho e o ``~`` na frente.
_METODO_CITADO = re.compile(r":meth:`~?(?:[\w.]*?(\w+)\.)?(\w+)`")

_Metodos = tuple[tuple[str, frozenset[str]], ...]


@cache
def _registrados() -> dict[type[BaseModel], tuple[str, _Metodos]]:
    """Schema registrado -> palavra da linha e, por entrada do registro, o método e as classes que o citam.

    A classe pode ser a do raspador da sigla (``TRF1Scraper``) ou a que define o
    método (``PJeAPIScraper``): as duas dizem de que método são os filtros.
    """
    registrados: dict[type[BaseModel], tuple[str, _Metodos]] = {}
    for palavra, mapa in (("Filtros", INPUT_SCHEMAS), ("Colunas", OUTPUT_SCHEMAS)):
        for par in schemas_mapeados(mapa):
            dono = metodos_publicos(par.raspador)[par.endpoint].rsplit(".", 1)[0]
            _, metodos = registrados.get(par.schema, (palavra, ()))
            registrados[par.schema] = (palavra, (*metodos, (par.endpoint, frozenset({par.raspador.__name__, dono}))))
    return registrados


def _problema_da_linha(doc: str, palavra: str, metodos: _Metodos) -> str | None:
    if not doc.startswith(f"{palavra} de :meth:`"):
        return f"não começa com '{palavra} de :meth:'"
    citados = _METODO_CITADO.findall(doc)
    classe, nome = citados[0]
    if not any(nome == endpoint and classe in classes for endpoint, classes in metodos):
        return f"o primeiro :meth: ({classe}.{nome}) não é o método registrado"
    faltam = sorted({endpoint for endpoint, _ in metodos} - {nome for _, nome in citados})
    return f"não cita {', '.join(faltam)}" if faltam else None


def test_linha_do_schema_registrado_diz_o_metodo() -> None:
    erradas = [
        f"{schema.__module__}.{schema.__name__}: {problema}: {doc!r}"
        for schema, (palavra, metodos) in _registrados().items()
        if (problema := _problema_da_linha(doc := _docstring(schema), palavra, metodos))
    ]
    assert not erradas, (
        "O schema registrado em tests/schemas/_registro.py diz de que método são os filtros ou as colunas, como "
        "em 'Filtros de :meth:`TJMTScraper.cjsg`.', e cita com :meth: cada método do registro:\n"
        + "\n".join(erradas)
    )


def test_linha_da_base_diz_filtros_ou_colunas() -> None:
    erradas = [
        f"{schema.__module__}.{schema.__name__}: {doc!r}"
        for schema in schemas_definidos()
        if schema not in _registrados()
        for prefixo, palavra in (("Input", "Filtro"), ("Output", "Coluna"))
        if schema.__name__.lstrip("_").startswith(prefixo) and not (doc := _docstring(schema)).startswith(palavra)
    ]
    assert not erradas, "Base Input* começa com 'Filtro', e base Output*, com 'Coluna':\n" + "\n".join(erradas)


#: O tipo na descrição: ``date``/``datetime`` em qualquer lugar, ou um nome de tipo abrindo a frase.
_TIPO_NA_DESCRICAO = re.compile(
    r"``(?:date|datetime)``|^(?:Lista|String|Inteiro|Booleano|Número inteiro|``(?:str|int|bool|list|float)``)\b"
)


def test_descricao_nao_repete_o_tipo() -> None:
    repetidos = sorted(
        {
            f"{schema.__name__}.{nome}: {info.description!r}"
            for schema in schemas_definidos()
            for nome, info in schema.model_fields.items()
            if info.description and _TIPO_NA_DESCRICAO.search(info.description)
        }
    )
    assert not repetidos, (
        "A página de filtros mostra o tipo ao lado da descrição, que não o repete:\n" + "\n".join(repetidos)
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
