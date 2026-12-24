"""O que outros testes usam de ``test_docstring_parity.py``, fora dele para não os acoplar."""

from __future__ import annotations

import re
from functools import cache

import pytest

from tests.schemas._registro import aceita_kwargs, schemas_mapeados

# Captura nomes em backticks duplos (RST inline literal). Cobre tanto
# "* ``foo`` (tipo): ..." quanto "* ``foo`` / ``bar``".
_NAME_RE = re.compile(r"``(\w+)``")

_BULLET_LINE_RE = re.compile(r"^\s*\*\s+")

# Tipo entre parenteses no comeco do texto, que pode ocupar mais de uma linha.
_TYPE_RE = re.compile(r"\(([^)]*)\)")


def _kwargs_bullets(doc: str) -> list[str]:
    """Bullets da seção ``**kwargs:`` da docstring ``doc`` (já sem margem), com as linhas de continuação.

    A região começa em ``**kwargs:`` e termina na primeira linha sem recuo,
    que é a próxima seção (``Aliases deprecados``, ``Raises``, ``Avisos``...).
    """
    in_kwargs = False
    bullets: list[str] = []
    recuo = 0
    for line in doc.splitlines():
        stripped = line.strip()
        if stripped.startswith("**kwargs"):
            in_kwargs = True
            continue
        if not in_kwargs:
            continue
        if stripped and not line.startswith(" "):
            break
        if _BULLET_LINE_RE.match(line):
            recuo = len(line) - len(line.lstrip())
            bullets.append(_BULLET_LINE_RE.sub("", line))
        elif bullets and stripped and len(line) - len(line.lstrip()) > recuo:
            bullets[-1] += "\n" + stripped
    return bullets


def docstring_bullets(doc: str) -> dict[str, str | None]:
    """Map filter names to declared types in the ``**kwargs`` section of ``doc`` (sem margem).

    Em cada bullet, captura apenas os nomes que aparecem **antes** do
    primeiro ``(`` (tipo) ou ``:`` (descrição), para que defaults citados em
    backticks na descrição (ex.: ``True``, ``acordao``) não sejam confundidos
    com nomes de filtro. O tipo é o texto entre os parênteses logo após os
    nomes, ainda que na linha de continuação (ex.: ``int | str``), ou
    ``None`` se o bullet não declara tipo.
    """
    bullets: dict[str, str | None] = {}
    for bullet in _kwargs_bullets(doc):
        primeira, _, resto = bullet.partition("\n")
        cut = min((pos for pos in (primeira.find("("), primeira.find(":")) if pos != -1), default=len(primeira))
        # Os nomes ficam na primeira linha; o tipo pode abrir a continuação.
        tipo = _TYPE_RE.match(primeira[cut:] or resto)
        declared = " ".join(tipo.group(1).split()) if tipo else None
        for name in _NAME_RE.findall(primeira[:cut]):
            bullets.setdefault(name, declared)
    return bullets


@cache
def casos_de_paridade() -> tuple:
    """Um caso por método com ``**kwargs`` e schema mapeado em ``EXPECTED_*_SCHEMAS``.

    O caso fica na classe que define o método: o ``cjsg`` herdado pelos cinco
    eSAJ-puros conta uma vez, em ``EsajSearchScraper``. Método de mixin com dois
    schemas (o ``auth_govbr`` de JusBR e PDPJ) é conferido contra os dois.
    """
    casos = set()
    for par in schemas_mapeados():
        dono = next(classe for classe in par.raspador.__mro__ if par.endpoint in vars(classe))
        if aceita_kwargs(vars(dono)[par.endpoint]):
            casos.add((dono.__module__, dono.__qualname__, par.endpoint, par.modulo, par.classe))
    return tuple(pytest.param(*caso, id=f"{caso[1]}.{caso[2]}-{caso[4]}") for caso in sorted(casos))
