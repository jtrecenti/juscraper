"""Otimizações do build do site, ligadas pelo ``docs/conf.py``, que não mudam o que é publicado.

Cada uma troca, no processo do build, uma função do Sphinx ou de extensão que refaz a mesma conta a cada
página. ``tests/test_docs_otimizacoes.py`` compara um site gerado com e sem elas.
"""

from __future__ import annotations

import posixpath
import tempfile
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import furo
from bs4 import BeautifulSoup
from sphinx.environment.adapters.toctree import TocTree
from sphinx.errors import PycodeError
from sphinx.pycode import ModuleAnalyzer
from sphinx.search.pt import SearchPortuguese
from sphinx_llm.txt import MarkdownGenerator

if TYPE_CHECKING:
    from sphinx.application import Sphinx

#: Quanto do começo de cada página basta para achar o primeiro parágrafo; sem ele, vale a página inteira.
PREFIXO_DA_DESCRICAO = 1_536
#: O que o ``sphinx_llm`` devolve quando não acha parágrafo.
SEM_DESCRICAO = "Page content"


def _descricao_pelo_comeco() -> None:
    """A descrição de cada página no ``llms.txt`` sai do começo do arquivo e é calculada uma vez."""
    extrair = MarkdownGenerator.extract_description_from_markdown

    def extrair_do_comeco(md_file: Path) -> str:
        with md_file.open(encoding="utf-8") as arquivo:
            comeco = arquivo.read(PREFIXO_DA_DESCRICAO)
        with tempfile.TemporaryDirectory() as pasta:
            trecho = Path(pasta) / "trecho.html.md"
            trecho.write_text(comeco[:comeco.rfind("\n") + 1], encoding="utf-8")
            descricao = extrair(trecho)
        return str(extrair(md_file) if descricao == SEM_DESCRICAO else descricao)

    MarkdownGenerator.extract_description_from_markdown = staticmethod(extrair_do_comeco)
    MarkdownGenerator.get_page_description = cache(MarkdownGenerator.get_page_description)


def _pular_markdown_sem_mudanca(app: Sphinx) -> None:
    """Sem página nova, alterada ou removida, os arquivos para IA do build anterior continuam valendo."""
    gerar, juntar = MarkdownGenerator.build_markdown_files, MarkdownGenerator.combine_builds
    pular = False

    def conferir(_app: Sphinx, _env: object, *mudancas: set[str]) -> list[str]:
        nonlocal pular
        pular = not any(mudancas) and all((Path(app.outdir) / n).is_file() for n in ("llms.txt", "llms-full.txt"))
        return []

    def gerar_se_mudou(self: MarkdownGenerator, app: Sphinx, exception: Exception | None) -> None:
        if not pular:
            gerar(self, app, exception)

    def juntar_se_mudou(self: MarkdownGenerator, app: Sphinx, exception: Exception | None) -> None:
        if not pular:
            juntar(self, app, exception)

    app.connect("env-get-outdated", conferir)
    MarkdownGenerator.build_markdown_files = gerar_se_mudou
    MarkdownGenerator.combine_builds = juntar_se_mudou


def _lembrar_modulo_sem_analise() -> None:
    """O módulo que o ``pycode`` não consegue analisar falha uma vez, e não a cada classe documentada."""
    analisar = ModuleAnalyzer.analyze
    erros: dict[str, PycodeError] = {}

    def analisar_uma_vez(self: ModuleAnalyzer) -> None:
        if self.modname in erros:
            raise erros[self.modname].with_traceback(None)
        try:
            analisar(self)
        except PycodeError as erro:
            erros[self.modname] = erro
            raise

    ModuleAnalyzer.analyze = analisar_uma_vez


def _lembrar_radicais() -> None:
    """O radical de cada palavra vale para o site todo; o Sphinx refaz o cache a cada página."""
    radical = SearchPortuguese.stem
    radicais: dict[str, str] = {}

    def radical_guardado(self: SearchPortuguese, word: str) -> str:
        if word not in radicais:
            radicais[word] = radical(self, word)
        return radicais[word]

    SearchPortuguese.stem = radical_guardado


def _navegacao_da_pagina(menu: str, uri: str) -> str:
    """Marca a página ``uri`` no menu do site e refaz os links a partir da pasta dela, como o ``toctree`` do Sphinx."""
    sopa = BeautifulSoup(menu, "html.parser")
    pasta = posixpath.dirname(uri)
    for link in sopa.find_all("a"):
        destino = str(link["href"])
        if destino == uri:
            link["href"] = "#"
            link["class"] = " ".join(["current", *link.get_attribute_list("class")])
            for pai in link.find_parents(["ul", "li"]):
                classes = [classe for classe in pai.get_attribute_list("class") if classe]
                if "current" not in classes:
                    pai["class"] = " ".join([*classes, "current"])
        elif pasta and "://" not in destino:
            link["href"] = posixpath.relpath(destino, start=pasta)
    return str(sopa)


def _montar_menu_uma_vez(app: Sphinx) -> None:
    """O Sphinx resolve o menu lateral uma vez, e não em cada página (o que custa o quadrado do número delas)."""

    @cache
    def menu() -> str:
        # Página que não existe: nenhum item sai marcado, e os links partem da raiz.
        arvore = TocTree(app.env).get_toctree_for(
            "__menu__", app.builder, collapse=False, titles_only=True, maxdepth=-1, includehidden=True
        )
        return str(app.builder.render_partial(arvore)["fragment"]) if arvore else ""

    def navegacao(context: dict[str, Any]) -> str:
        if "toctree" not in context:
            return ""
        uri = app.builder.get_target_uri(context["pagename"])
        return str(furo.get_navigation_tree(_navegacao_da_pagina(menu(), uri)))

    furo._compute_navigation_tree = navegacao  # noqa: SLF001 - o Furo não tem gancho público para o menu


def ativar(app: Sphinx) -> None:
    """Liga as otimizações; o build do Markdown para IA, que não monta páginas HTML, só usa a do ``pycode``."""
    _lembrar_modulo_sem_analise()
    if app.tags.has("sphinx_llm_markdown"):
        return
    _lembrar_radicais()
    _montar_menu_uma_vez(app)
    _descricao_pelo_comeco()
    _pular_markdown_sem_mudanca(app)
