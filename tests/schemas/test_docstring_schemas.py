"""Guarda das docstrings e descrições dos schemas: o schema é a fonte única do filtro e da coluna."""

from __future__ import annotations

import inspect
import re
from collections.abc import Collection
from functools import cache

import pytest
from pydantic import BaseModel, Field

from juscraper.aggregators.datajud.mappings import TIPOS_MOVIMENTACAO
from juscraper.aggregators.datajud.schemas import InputListarProcessosDataJud
from juscraper.aggregators.falcao.schemas import (
    COLECOES,
    ORDENACOES,
    TAMANHOS_PERMITIDOS,
    InputListarDecisoesFalcao,
)
from juscraper.courts.stf.download import MAX_TAMANHO_PAGINA
from juscraper.courts.stf.schemas import InputListarDecisoesSTF
from juscraper.courts.tjes.schemas import CAMPOS_POR_CORE, ORDENACOES_POR_CORE, InputCJSGTJES
from juscraper.courts.tjpa.schemas import ORIGENS, TIPOS, InputCJSGTJPA
from juscraper.schemas import TamanhoPagina
from juscraper.utils.opcoes import PELO_NOME_DA_OPCAO
from tests._ast_do_pacote import RAIZ_PACOTE, arquivos_do_pacote
from tests._tooling import carregar_script
from tests.schemas._filtros_docs import filtros
from tests.schemas._registro import (
    INPUT_SCHEMAS,
    OUTPUT_SCHEMAS,
    metodos_publicos,
    modelos_definidos,
    modulos,
    schemas_definidos,
    schemas_mapeados,
)

#: O limite escrito à mão no começo de uma frase da descrição: "De 1 a 250", "Mínimo 1", "máximo 10.000".
#: No meio da frase, "de N a M" é dado do acervo, como os anos dos Tribunais de Alçada do TJRJ.
_LIMITE_NA_DESCRICAO = re.compile(r"(?:^|[.;]\s+)(?:de \d[\d.]* a \d|mínimo:? \d|máximo:? \d)", re.IGNORECASE)


def _docstring(modelo: type[BaseModel]) -> str:
    return inspect.cleandoc(vars(modelo).get("__doc__") or "")


def test_docstring_de_modelo_tem_uma_linha() -> None:
    longas = [
        f"{modelo.__module__}.{modelo.__name__}: {len(doc.splitlines())} linhas"
        for modelo in modelos_definidos(modulos())  # o pacote inteiro, e não só os módulos de schemas
        if (doc := _docstring(modelo)).count("\n") or not doc
    ]
    assert not longas, (
        "Docstring de modelo pydantic (Input*, Output*, base ou mixin) tem uma linha; o que vale para um filtro "
        "vai na Field(description=...), o que vale para uma coluna, no Returns: do método, e o que explica o "
        "código, num comentário:\n" + "\n".join(longas)
    )


#: ``:meth:`Classe.metodo``` ou só ``:meth:`metodo```, com ou sem o caminho e o ``~`` na frente.
_METODO_CITADO = re.compile(r":meth:`~?(?:[\w.]*?(\w+)\.)?(\w+)`")


@cache
def _registrados() -> dict[type[BaseModel], tuple[str, dict[str, set[str]]]]:
    """Schema registrado -> palavra da linha e, por método do registro, as classes que o citam.

    A classe pode ser a do raspador da sigla (``TRF1Scraper``) ou a que define o
    método (``PJeAPIScraper``): as duas dizem de que método são os filtros.
    """
    registrados: dict[type[BaseModel], tuple[str, dict[str, set[str]]]] = {}
    for palavra, mapa in (("Filtros", INPUT_SCHEMAS), ("Colunas", OUTPUT_SCHEMAS)):
        for par in schemas_mapeados(mapa):
            dono = metodos_publicos(par.raspador)[par.endpoint].rsplit(".", 1)[0]
            classes = registrados.setdefault(par.schema, (palavra, {}))[1].setdefault(par.endpoint, set())
            classes |= {par.raspador.__name__, dono}
    return registrados


def _problema_da_linha(doc: str, palavra: str, metodos: dict[str, set[str]]) -> str | None:
    if not doc.startswith(f"{palavra} de :meth:`"):
        return f"não começa com '{palavra} de :meth:'"
    citados = _METODO_CITADO.findall(doc)
    if not citados:
        return "o :meth: do começo não cita um método (``Classe.metodo``, sem parênteses nem título)"
    classe, nome = citados[0]
    if classe not in metodos.get(nome, ()):
        return f"o primeiro :meth: ({classe}.{nome}) não é o método registrado"
    faltam = sorted(metodos.keys() - {nome for _, nome in citados})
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
    registrados = _registrados()
    erradas = [
        f"{schema.__module__}.{schema.__name__}: {doc!r}"
        for schema in schemas_definidos()
        if schema not in registrados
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


#: Título de seção até o nível 3, os que ganham âncora automática do MyST.
_TITULO = re.compile(r"^#{1,3} (.+?)$", re.MULTILINE)
#: Rótulo explícito do MyST, na linha antes do título: ``(id)=``.
_ROTULO = re.compile(r"^\(([\w.-]+)\)=$", re.MULTILINE)


def test_remissao_as_convencoes_aponta_para_secao_que_existe() -> None:
    raiz = RAIZ_PACOTE.parents[1]
    ancora = carregar_script("_gerar", raiz / "docs" / "_gerar.py").ancora  # a regra do myst_heading_slug_func
    convencoes = (raiz / "docs" / "api-conventions.md").read_text(encoding="utf-8")
    ids = {ancora(titulo) for titulo in _TITULO.findall(convencoes)} | set(_ROTULO.findall(convencoes))
    citados = [
        f"{rel}: #{alvo}"
        for arquivo, rel in arquivos_do_pacote()
        for alvo in re.findall(r"api-conventions\.md#([\w-]+)", arquivo.read_text(encoding="utf-8"))
    ]
    assert citados, "a varredura não achou nenhuma remissão às convenções"
    quebrados = [citado for citado in citados if citado.rsplit("#", 1)[1] not in ids]
    assert not quebrados, "Remissão a uma seção que não existe em docs/api-conventions.md:\n" + "\n".join(quebrados)


#: A regra comum de **Filtros pelo nome da opção**, contada com palavras próprias na descrição: o nome da
#: opção, os nomes parecidos que a recusa sugere. Quem a descreve remete à seção (item 4).
_REGRA_DO_NOME_DA_OPCAO = re.compile(r"nomes? da[s]? opç|nomes? parecid|sugere (?:o|os) nomes?", re.IGNORECASE)


def _repete_a_regra_do_nome_da_opcao(descricao: str) -> bool:
    return bool(_REGRA_DO_NOME_DA_OPCAO.search(descricao)) and PELO_NOME_DA_OPCAO not in descricao


def _abre_com_o_nome_do_campo(nome: str, descricao: str) -> bool:
    return re.match(rf"``{re.escape(nome)}``(?!\s*(?:[=(]|e\b|ou\b|,))|{re.escape(nome)}\b[:,]", descricao) is not None


@pytest.mark.parametrize(
    ("descricao", "repete"),
    [
        ("Nome do relator, pelo nome da opção do formulário; nomes parecidos são sugeridos.", True),
        (f"Categorias de movimentação, {PELO_NOME_DA_OPCAO}: ``a``.", False),
        ("Nome exato, em maiúsculas, como na coluna ``relator``.", False),
    ],
)
def test_predicado_da_regra_do_nome_da_opcao(descricao: str, *, repete: bool) -> None:
    assert _repete_a_regra_do_nome_da_opcao(descricao) is repete


@pytest.mark.parametrize(
    ("nome", "descricao", "repete"),
    [
        ("comarca", "``comarca``: o foro.", True),
        ("comarca", "comarca: o foro.", True),
        ("comarca", "Com acento, como na coluna ``comarca``.", False),
        ("tipo", "``tipo`` ou ``classe``, o que o portal aceita.", False),
    ],
)
def test_predicado_do_nome_na_descricao(nome: str, descricao: str, *, repete: bool) -> None:
    assert _abre_com_o_nome_do_campo(nome, descricao) is repete


def test_descricao_cita_a_regra_comum_por_remissao() -> None:
    repetem = sorted(
        {
            f"{schema.__name__}.{nome}: {info.description!r}"
            for schema in schemas_definidos()
            for nome, info in schema.model_fields.items()
            if info.description and _repete_a_regra_do_nome_da_opcao(info.description)
        }
    )
    assert not repetem, (
        "O filtro que segue a regra de 'Filtros pelo nome da opção' remete a ela com PELO_NOME_DA_OPCAO "
        "(utils/opcoes.py), em vez de repeti-la:\n" + "\n".join(repetem)
    )


def test_descricao_nao_abre_com_o_nome_do_campo() -> None:
    repetem = sorted(
        {
            f"{schema.__name__}.{nome}: {info.description!r}"
            for schema in schemas_definidos()
            for nome, info in schema.model_fields.items()
            if info.description and _abre_com_o_nome_do_campo(nome, info.description)
        }
    )
    assert not repetem, (
        "A página de filtros mostra o nome ao lado da descrição, que não o repete:\n" + "\n".join(repetem)
    )


#: Campo cuja ``Field(description=...)`` sai de uma tabela do código (item 6): schema, campo e as chaves da tabela
#: que a descrição lista. O que a tabela ganha aparece na página sem mexer na descrição; uma descrição
#: escrita à mão deixaria de acompanhá-la, e este teste reprova.
_DESCRICOES_DE_TABELA: list[tuple[type[BaseModel], str, Collection[str]]] = [
    (InputCJSGTJES, "core", tuple(CAMPOS_POR_CORE.keys() - {"pje1g"})),
    (InputCJSGTJES, "ordenacao", tuple(ORDENACOES_POR_CORE.keys() - {"pje1g"})),
    (InputListarDecisoesFalcao, "colecao", COLECOES),
    (InputListarDecisoesFalcao, "tamanho_pagina", tuple(map(str, TAMANHOS_PERMITIDOS))),
    (InputListarDecisoesFalcao, "ordenacao", ORDENACOES),
    (InputListarProcessosDataJud, "tipos_movimentacao", TIPOS_MOVIMENTACAO),
    (InputCJSGTJPA, "origem", ORIGENS),
    (InputCJSGTJPA, "tipo", TIPOS),
]


@pytest.mark.parametrize(
    ("schema", "campo", "chaves"),
    [pytest.param(*caso, id=f"{caso[0].__name__}.{caso[1]}") for caso in _DESCRICOES_DE_TABELA],
)
def test_descricao_lista_a_tabela_do_codigo(schema: type[BaseModel], campo: str, chaves: Collection[str]) -> None:
    descricao = schema.model_fields[campo].description or ""
    faltam = sorted(chave for chave in chaves if f"``{chave}``" not in descricao)
    assert not faltam, f"{schema.__name__}.{campo}: a descrição não lista {faltam} da tabela do código: {descricao!r}"
