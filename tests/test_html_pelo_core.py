"""O HTML de ``src/juscraper`` é lido pelos helpers de ``juscraper.core.html``.

O #1061 trocou o ``BeautifulSoup(..., "html.parser")`` por ``lxml.html`` e
``cssselect`` em todo o pacote, e os parsers pesados ficaram 5 a 19 vezes mais
rápidos. Este teste reprova o que desfaz isso sem aparecer em nenhum outro:

- o ``bs4`` (import ou ``BeautifulSoup(...)``) e o ``lxml.html.soupparser``,
  que o usa por baixo: o parse volta a montar a árvore em Python puro;
- ``node.cssselect(...)``: recompila o seletor a cada chamada (e casa o próprio
  nó), enquanto ``css_select``/``css_first`` compilam uma vez por processo;
- o ``cssselect`` ou o ``lxml.cssselect`` (``CSSSelector(...)``) fora de
  ``core/html.py``: o seletor compilado à parte escapa do cache.

A medida de tempo fica em ``tests/test_desempenho_dos_parsers.py``. O seletor
sem cache deixa um parser só 1,0 a 1,5 vez mais lento nos samples, abaixo da
margem dela, e por isso a regra é estática. Detalhe em ``CONTRIBUTING.md`` >
**Leitura de HTML (`lxml.html` e `juscraper.core.html`)**.
"""

import ast

from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_da_arvore

CAMINHO_DO_CORE = "core/html.py"
PROIBIDOS = ("bs4", "lxml.html.soupparser")
SO_NO_CORE = ("cssselect", "lxml.cssselect")


def _modulos(no: ast.AST) -> list[str]:
    """Os nomes completos que ``no`` importa (``from lxml import cssselect`` dá ``lxml.cssselect``)."""
    if isinstance(no, ast.Import):
        return [alias.name for alias in no.names]
    if isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
        return [no.module, *(f"{no.module}.{alias.name}" for alias in no.names)]
    return []


def _de(modulo: str, pacotes: tuple[str, ...]) -> str | None:
    return next((p for p in pacotes if modulo == p or modulo.startswith(f"{p}.")), None)


def _violacoes(rel: str, arvore: ast.AST) -> list[str]:
    achadas = []
    for no in nos_da_arvore(arvore):
        linha = f"{rel}:{getattr(no, 'lineno', '?')}"
        modulos = _modulos(no)
        if proibido := next(filter(None, (_de(m, PROIBIDOS) for m in modulos)), None):
            achadas.append(f"{linha}: import do {proibido}")
        elif rel != CAMINHO_DO_CORE and (fora := next(filter(None, (_de(m, SO_NO_CORE) for m in modulos)), None)):
            achadas.append(f"{linha}: import do {fora} fora de {CAMINHO_DO_CORE}")
        elif nome_chamado(no) in {"BeautifulSoup", "CSSSelector"}:
            achadas.append(f"{linha}: {nome_chamado(no)}(...)")
        elif isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute) and no.func.attr == "cssselect":
            achadas.append(f"{linha}: .cssselect(...) em vez de css_select/css_first")
    return achadas


def test_html_do_pacote_passa_por_core_html():
    achadas = [v for rel, arvore in arvores_do_pacote().items() for v in _violacoes(rel, arvore)]

    assert not achadas, (
        "Leia o HTML com parse_html, css_select e css_first de juscraper.core.html "
        "(CONTRIBUTING.md > Leitura de HTML):\n" + "\n".join(achadas)
    )


def test_regra_acha_cada_forma_proibida():
    trecho = ast.parse(
        "import bs4\n"
        "from bs4 import BeautifulSoup\n"
        "import cssselect\n"
        "from cssselect import HTMLTranslator\n"
        "from lxml.html import soupparser\n"
        "from lxml.cssselect import CSSSelector\n"
        "soup = BeautifulSoup(html, 'html.parser')\n"
        "linhas = doc.cssselect('tr')\n"
        "celulas = CSSSelector('td')(doc)\n"
        "import lxml.html\n"
        "from lxml.html import fragments_fromstring\n"
        "ok = css_select(doc, 'tr')\n"
    )

    assert _violacoes("courts/x/parse.py", trecho) == [
        "courts/x/parse.py:1: import do bs4",
        "courts/x/parse.py:2: import do bs4",
        "courts/x/parse.py:3: import do cssselect fora de core/html.py",
        "courts/x/parse.py:4: import do cssselect fora de core/html.py",
        "courts/x/parse.py:5: import do lxml.html.soupparser",
        "courts/x/parse.py:6: import do lxml.cssselect fora de core/html.py",
        "courts/x/parse.py:7: BeautifulSoup(...)",
        "courts/x/parse.py:8: .cssselect(...) em vez de css_select/css_first",
        "courts/x/parse.py:9: CSSSelector(...)",
    ]
    assert _violacoes(CAMINHO_DO_CORE, ast.parse("from cssselect import HTMLTranslator\n")) == []
