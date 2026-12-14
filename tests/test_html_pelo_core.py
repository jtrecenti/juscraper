"""O HTML de ``src/juscraper`` é lido pelos helpers de ``juscraper.core.html``.

O #1061 trocou o ``BeautifulSoup(..., "html.parser")`` por ``lxml.html`` e
``cssselect`` em todo o pacote, e os parsers pesados ficaram 5 a 19 vezes mais
rápidos. Este teste reprova o que desfaz isso sem aparecer em nenhum outro:

- ``import bs4`` / ``from bs4 import ...`` e a chamada ``BeautifulSoup(...)``:
  o parse volta a montar a árvore em Python puro;
- ``node.cssselect(...)``: recompila o seletor a cada chamada (e casa o próprio
  nó), enquanto ``css_select``/``css_first`` compilam uma vez por processo;
- ``import cssselect`` fora de ``core/html.py``: o seletor compilado à parte
  escapa do cache.

A medida de tempo fica em ``tests/test_desempenho_dos_parsers.py``. O seletor
sem cache deixa um parser só 1,0 a 1,5 vez mais lento nos samples, abaixo da
margem dela, e por isso a regra é estática. Detalhe em ``CONTRIBUTING.md`` >
**Leitura de HTML (`lxml.html` e `juscraper.core.html`)**.
"""

import ast

from tests._ast_do_pacote import arvores_do_pacote, importa_modulo, nome_chamado, nos_da_arvore

CAMINHO_DO_CORE = "core/html.py"


def _violacoes(rel: str, arvore: ast.AST) -> list[str]:
    achadas = []
    for no in nos_da_arvore(arvore):
        linha = f"{rel}:{getattr(no, 'lineno', '?')}"
        if importa_modulo(no, "bs4"):
            achadas.append(f"{linha}: import do bs4")
        elif importa_modulo(no, "cssselect") and rel != CAMINHO_DO_CORE:
            achadas.append(f"{linha}: import do cssselect fora de {CAMINHO_DO_CORE}")
        elif nome_chamado(no) == "BeautifulSoup":
            achadas.append(f"{linha}: BeautifulSoup(...)")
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
        "soup = BeautifulSoup(html, 'html.parser')\n"
        "linhas = doc.cssselect('tr')\n"
        "ok = css_select(doc, 'tr')\n"
    )

    assert _violacoes("courts/x/parse.py", trecho) == [
        "courts/x/parse.py:1: import do bs4",
        "courts/x/parse.py:2: import do bs4",
        "courts/x/parse.py:3: import do cssselect fora de core/html.py",
        "courts/x/parse.py:4: import do cssselect fora de core/html.py",
        "courts/x/parse.py:5: BeautifulSoup(...)",
        "courts/x/parse.py:6: .cssselect(...) em vez de css_select/css_first",
    ]
    assert _violacoes(CAMINHO_DO_CORE, ast.parse("from cssselect import HTMLTranslator\n")) == []
