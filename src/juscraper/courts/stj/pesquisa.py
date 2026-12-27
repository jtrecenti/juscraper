"""O termo de busca, na sintaxe da pesquisa do STJ, levado à do índice local (FTS5, do SQLite)."""
from __future__ import annotations

import contextlib
import re
import sqlite3
from collections.abc import Iterator

from juscraper.common.texto import normalizar_texto

TOKENIZADOR = "unicode61 remove_diacritics 2"
"""Como o índice parte o texto em palavras: sem diferença de caixa nem de acento."""

_PARTES = re.compile(r'"([^"]*)"(\$?)|([()])|([^\s()"]+)')
_ASPAS = str.maketrans(dict.fromkeys("“”„‟«»", '"'))  # as que o Word e o teclado do Mac põem no lugar de "
_OPERADORES = {"e": "AND", "and": "AND", "ou": "OR", "or": "OR", "não": "NOT", "nao": "NOT", "not": "NOT"}
_DE_PROXIMIDADE = re.compile(r"(?:adj|prox)\d*", re.IGNORECASE)


def _termo(texto: str, *, prefixo: bool) -> str | None:
    """A palavra ou frase entre aspas do FTS5; ``None`` para o que não tem letra nem número, que ele não indexa."""
    if "$" in texto:
        raise ValueError(f"pesquisa: o $ só vale no fim da palavra, como em terceiriz$; veio {texto!r}.")
    if not any(caractere.isalnum() for caractere in texto):
        return None
    return f'"{texto}"' + ("*" if prefixo else "")


def _palavra(texto: str) -> str | None:
    if _DE_PROXIMIDADE.fullmatch(texto):
        raise ValueError(
            f"pesquisa: o operador de proximidade {texto!r} da pesquisa do STJ não existe na busca local. Use aspas "
            'para a expressão exata ("dano moral") ou, para procurar essa palavra, ponha-a entre aspas.'
        )
    return _termo(texto.removesuffix("$"), prefixo=texto.endswith("$"))


def _simbolos(pesquisa: str) -> list[str]:
    """Os termos, operadores e parênteses, já na sintaxe do FTS5, sem o ``AND`` implícito."""
    simbolos: list[str] = []
    for achado in _PARTES.finditer(pesquisa):
        frase, prefixo, parentese, palavra = achado.groups()
        if parentese:
            simbolos.append(parentese)
        elif palavra and (operador := _OPERADORES.get(palavra.lower())):
            if operador == "NOT" and simbolos and simbolos[-1] == "AND":  # "a e não b"
                simbolos.pop()
            simbolos.append(operador)
        elif termo := _palavra(palavra) if palavra else _termo(frase, prefixo=bool(prefixo)):
            simbolos.append(termo)
    return simbolos


def _com_e_implicito(simbolos: list[str]) -> str:
    partes: list[str] = []
    for simbolo in simbolos:
        abre = simbolo == "(" or simbolo.startswith('"')
        if abre and partes and (partes[-1] == ")" or partes[-1].startswith('"')):
            partes.append("AND")
        partes.append(simbolo)
    return " ".join(partes)


@contextlib.contextmanager
def _tabela_vazia() -> Iterator[sqlite3.Connection]:
    with contextlib.closing(sqlite3.connect(":memory:")) as conn:
        conn.execute(f"CREATE VIRTUAL TABLE t USING fts5(x, tokenize='{TOKENIZADOR}')")
        yield conn


def conferir_sqlite() -> None:
    """Levanta ``RuntimeError`` se o SQLite do Python em uso não tem o FTS5."""
    try:
        with _tabela_vazia():
            pass
    except sqlite3.OperationalError as exc:
        raise RuntimeError(
            f"O SQLite deste Python ({sqlite3.sqlite_version}) não tem o FTS5, de que a busca do STJ precisa. "
            "O Python do python.org, o do conda e o do uv o trazem."
        ) from exc


def traduzir(pesquisa: str) -> str:
    """``pesquisa`` como expressão do FTS5, conferida pelo próprio SQLite.

    Raises:
        ValueError: Aspas ou parênteses sem par, operador sem termo dos dois
            lados, ou nada a procurar.

    Examples: Exemplo
        >>> traduzir('"dano moral" (voo ou aére$) não bagagem')
        '"dano moral" AND ( "voo" OR "aére"* ) NOT "bagagem"'
    """
    texto = normalizar_texto(pesquisa).translate(_ASPAS)
    if texto.count('"') % 2:
        raise ValueError(f"pesquisa: aspas sem par em {pesquisa!r}.")
    expressao = _com_e_implicito(_simbolos(texto))
    if not expressao:
        raise ValueError(f"pesquisa: {pesquisa!r} não tem nenhuma palavra; para buscar só pelos filtros, omita-a.")
    with _tabela_vazia() as conn:
        try:
            conn.execute("SELECT 1 FROM t WHERE t MATCH ?", (expressao,)).fetchall()
        except sqlite3.OperationalError as exc:
            raise ValueError(
                f"pesquisa: não deu para ler {pesquisa!r}. Confira os parênteses e se cada e, ou e não está entre dois "
                "termos."
            ) from exc
    return expressao
