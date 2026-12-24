"""O HTML de ``src/juscraper`` é lido pelos helpers de ``juscraper.core.html``.

O #1061 trocou o ``BeautifulSoup(..., "html.parser")`` por ``lxml.html`` e
``cssselect`` em todo o pacote, e os parsers pesados ficaram 5 a 19 vezes mais
rápidos. Este teste reprova o que desfaz isso sem aparecer em nenhum outro:

- o import do ``bs4`` e do ``lxml.html.soupparser``, que o usa por baixo: o
  parse volta a montar a árvore em Python puro;
- ``node.cssselect(...)``, que recompila o seletor a cada chamada, e o import
  do ``cssselect`` ou do ``lxml.cssselect`` fora de ``core/html.py``, que
  compila o seletor fora do cache de ``css_select``/``css_first``.

A regra é estática, e não só de tempo, porque com o seletor recompilado a cada chamada os parsers
medidos ficam só 1,0 a 1,5 vez mais lentos, abaixo da margem de ``tests/test_desempenho_dos_parsers.py``.
O parser do ``lxml`` chamado direto, fora de ``core/html.py``, fica no gate
``test_so_core_html_chama_o_parser_do_lxml`` (``tests/core/test_html.py``).
"""

import ast

from tests._ast_do_pacote import arvores_do_pacote, importa_modulo, nos_da_arvore

CAMINHO_DO_CORE = "core/html.py"
PROIBIDOS = ("bs4", "lxml.html.soupparser")
SO_NO_CORE = ("cssselect", "lxml.cssselect")


def _violacoes(rel: str, arvore: ast.AST) -> list[str]:
    achadas = []
    for no in nos_da_arvore(arvore):
        if isinstance(no, ast.Import | ast.ImportFrom):
            if proibido := next((m for m in PROIBIDOS if importa_modulo(no, m)), None):
                achadas.append(f"{rel}:{no.lineno}: import do {proibido}")
            elif rel != CAMINHO_DO_CORE and (fora := next((m for m in SO_NO_CORE if importa_modulo(no, m)), None)):
                achadas.append(f"{rel}:{no.lineno}: import do {fora} fora de {CAMINHO_DO_CORE}")
        elif isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute) and no.func.attr == "cssselect":
            achadas.append(f"{rel}:{no.lineno}: .cssselect(...) em vez de css_select/css_first")
    return achadas


def test_html_do_pacote_passa_por_core_html():
    achadas = [v for rel, arvore in arvores_do_pacote().items() for v in _violacoes(rel, arvore)]

    assert not achadas, (
        "Leia o HTML com parse_html, css_select e css_first de juscraper.core.html "
        "(sem bs4, sem node.cssselect, sem importar o cssselect fora de core/html.py):\n" + "\n".join(achadas)
    )


def test_regra_acha_cada_forma_proibida():
    trecho = ast.parse(
        "import bs4\n"
        "from bs4 import BeautifulSoup\n"
        "import cssselect\n"
        "from cssselect import HTMLTranslator\n"
        "from lxml.html import soupparser\n"
        "from lxml.cssselect import CSSSelector\n"
        "linhas = doc.cssselect('tr')\n"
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
        "courts/x/parse.py:7: .cssselect(...) em vez de css_select/css_first",
    ]
    assert _violacoes(CAMINHO_DO_CORE, ast.parse("from cssselect import HTMLTranslator\n")) == []
