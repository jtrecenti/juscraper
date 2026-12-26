"""Configuração do Sphinx do site da documentação (https://jtrecenti.github.io/juscraper/).

As páginas escritas à mão ficam em ``docs/*.md`` (MyST, o Markdown do Sphinx);
a referência, a página de cada tribunal e o corpo da página de filtros são
gerados do código a cada build por ``docs/_gerar.py``. Para ver o site
enquanto edita, veja ``CONTRIBUTING.md`` > **Documentação**.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sphinx.application import Sphinx

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(RAIZ))

import _gerar  # noqa: E402 - depende do sys.path acima
import _otimizacoes_sphinx  # noqa: E402 - depende do sys.path acima
from sphinxcontrib.autodoc_pydantic.directives.autodocumenters import PydanticFieldDocumenter  # noqa: E402 - idem
from sphinxcontrib.autodoc_pydantic.inspection import FieldInspector  # noqa: E402 - idem

# O subprocesso ``llms-markdown`` roda logo depois do HTML com os arquivos já gerados.
_tags_sphinx = globals().get("tags")
if _tags_sphinx is None or not _tags_sphinx.has("sphinx_llm_markdown"):
    _gerar.gerar_tudo()

project = "juscraper"
author = "Julio Trecenti"
copyright = "2025, Julio Trecenti"
language = "pt_BR"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.intersphinx",
    "sphinxcontrib.autodoc_pydantic",
    "sphinxcontrib.mermaid",
    "sphinx_copybutton",
    "sphinx_design",
    "myst_nb",
    # Para assistentes de IA: llms.txt, llms-full.txt e uma versão .md de cada página (página "Usar com IA").
    "sphinx_llm.txt",
    "sphinx_sitemap",
    "sphinxext.opengraph",
    # O .nojekyll, para o GitHub Pages servir as pastas que começam com "_" (_static, _sources).
    "sphinx.ext.githubpages",
]

# --- páginas ---------------------------------------------------------------------
root_doc = "index"
# ``_gerado/`` só entra por ``{include}`` nas páginas; ``captcha/`` e ``status/`` são lidos no GitHub.
exclude_patterns = ["_build", "_gerado", "captcha", "status", "**/.ipynb_checkpoints", "README.md"]
myst_enable_extensions = ["colon_fence", "deflist", "fieldlist", "attrs_inline"]
# Âncora de cada título até o nível 3, sem acento: "Onde rodar" vira #onde-rodar.
myst_heading_anchors = 3


# Pelo caminho, e não pela função: o Sphinx guarda a configuração em cache, e só função
# importável de um módulo sobrevive ao pickle.
myst_heading_slug_func = "_gerar.ancora"
# Os notebooks têm as saídas gravadas e não rodam de novo no build.
nb_execution_mode = "off"
nb_merge_streams = True

# --- docstrings -------------------------------------------------------------------
napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_use_rtype = False
napoleon_attr_annotations = True
# `Attributes:` vira lista de campos: como diretiva `.. attribute::`, repetiria a entrada que o
# autodoc já faz da propriedade de mesmo nome (o `resultado` do ColetaParcialError).
napoleon_use_ivar = True
# Seções próprias do projeto: ``Avisos:`` com o estilo de "Warns" e os aliases como parâmetros.
napoleon_custom_sections = [
    ("Avisos", "Warns"),
    ("Aliases deprecados", "params_style"),
    ("Exemplo", "Examples"),
]

# O autodoc-pydantic (sem manutenção desde 2024) só reconhece os modelos com o autodoc de antes do
# Sphinx 9; sem isto, os schemas saem como classes comuns, sem a lista de campos.
autodoc_use_legacy_class_based = True
autodoc_member_order = "bysource"
autodoc_typehints = "description"
autodoc_typehints_format = "short"
autodoc_class_signature = "separated"
# Sem ``members`` aqui: o valor daqui passaria por cima da lista que o ``_gerar.py`` dá a cada schema.
autodoc_default_options = {"show-inheritance": True}

# --- schemas pydantic ----------------------------------------------------------------
# Sem isto, o autodoc-pydantic troca por "todos" a lista de campos que o ``_gerar.py`` põe em ``:members:``.
autodoc_pydantic_model_members = False
autodoc_pydantic_model_show_json = False
autodoc_pydantic_model_show_config_summary = False
autodoc_pydantic_model_show_validator_summary = False
autodoc_pydantic_model_show_validator_members = False
# O resumo dos campos mostra o tipo depois da validação, que engana (``classe (str | None)``
# aceita lista); a linha de cada campo mostra o tipo declarado.
autodoc_pydantic_model_show_field_summary = False
autodoc_pydantic_model_member_order = "bysource"
autodoc_pydantic_field_list_validators = False
autodoc_pydantic_field_show_constraints = True

# --- referências cruzadas ---------------------------------------------------------------
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "pandas": ("https://pandas.pydata.org/docs/", None),
    "pydantic": ("https://pydantic.dev/docs/validation/latest/", None),
    "requests": ("https://requests.readthedocs.io/en/latest/", None),
}
# Sem ``nitpicky``: as docstrings citam classes internas (as bases das famílias, os mixins dos
# schemas), que ficam fora da referência e saem como código, sem link. O que o ``-W`` do CI
# reprova é o resto: link entre páginas, âncora que não existe, índice e docstring malformados.
nitpicky = False

# --- diagramas ------------------------------------------------------------------------
# O Mermaid desenha no navegador e troca de cores com o modo claro ou escuro do tema (sem
# ``theme`` aqui, que travaria a troca); ``loose`` deixa os nós do diagrama de cada tribunal
# virarem links para a referência.
mermaid_init_config = {"startOnLoad": False, "securityLevel": "loose"}
mermaid_height = "auto"
mermaid_fullscreen = False

# --- busca, compartilhamento e IA ------------------------------------------------------
# Sem ``{link}``, o ``language = "pt_BR"`` poria "pt_BR/" em toda URL do sitemap.
sitemap_url_scheme = "{link}"
ogp_site_url = "https://jtrecenti.github.io/juscraper/"
ogp_site_name = "juscraper"
# A imagem de pré-visualização gerada pede o matplotlib, que o extra docs não instala.
ogp_social_cards = {"enable": False}
llms_txt_full_build = True
# Sequencial: reaproveita as doctrees do build HTML (sem reler os 122 documentos nem criar jupyter_execute/).
llms_txt_build_parallel = False
# Só o sufixo canônico ``.html.md`` (documentado em ``para-ias.md`` e ligado pelo ``llms.txt``), sem duplicar ``.md``.
llms_txt_suffix_mode = "append"
llms_txt_description = (
    "Biblioteca Python que coleta jurisprudência, processos e documentos de tribunais brasileiros "
    "e de bases nacionais do Judiciário (DataJud, PDPJ, Jus.br), devolvendo tabelas do pandas. "
    'Ponto de entrada: juscraper.scraper("<sigla>"), por exemplo jus.scraper("tjsp").cjsg("dano moral").'
)
# O Markdown para IAs guarda o fonte do que ele não sabe converter (diagramas Mermaid, cartões),
# em vez de omitir em silêncio.
llms_txt_preserve_unknown_nodes = True
llms_txt_suppress_unknown_node_warnings = True

# --- HTML ------------------------------------------------------------------------------------
html_theme = "furo"
html_title = "juscraper"
# Só o CSS entra em `_static/`: os prints de `_static/prints/` já vão para `_images/` via `{figure}`,
# e copiar a pasta inteira duplicava 3,7 MB sem nenhuma referência no HTML gerado.
html_static_path = ["_static/juscraper.css"]
html_css_files = ["juscraper.css"]
# O tema já aponta para o repositório no GitHub e o `llms.txt` publica `.html.md`; `_sources/` não é referenciado.
html_copy_source = False
html_show_sourcelink = False
html_baseurl = "https://jtrecenti.github.io/juscraper/"
html_theme_options = {
    "light_css_variables": {
        "color-brand-primary": "#005f73",
        "color-brand-content": "#005f73",
    },
    "dark_css_variables": {
        "color-brand-primary": "#4fb3c8",
        "color-brand-content": "#4fb3c8",
    },
    "source_repository": "https://github.com/jtrecenti/juscraper/",
    "source_branch": "main",
    "source_directory": "docs/",
    "footer_icons": [
        {
            "name": "GitHub",
            "url": "https://github.com/jtrecenti/juscraper",
            "html": "GitHub",
            "class": "",
        },
    ],
}
copybutton_prompt_text = r">>> |\.\.\. |\$ "
copybutton_prompt_is_regexp = True


# --- ganchos ---------------------------------------------------------------------------------

#: Link Markdown escrito numa docstring: ``[texto](destino)``.
_LINK_MD = re.compile(r"\[([^\]\n]+)\]\(([^)\s]+)\)")


def _link_rst(casamento: re.Match[str]) -> str:
    """Traduz o link Markdown da docstring para rST: a seção de filtros vira ``:ref:``, o resto, link comum."""
    texto, destino = casamento.group(1), casamento.group(2)
    if destino.startswith("../filtros.md#"):
        return f":ref:`{texto} <{destino.split('#', 1)[1]}>`"
    if destino.startswith("../") and ".md" in destino:
        destino = destino.replace(".md", ".html", 1)
    return f"`{texto} <{destino}>`__"


def _docstring(*evento: Any) -> None:
    """Ajusta a docstring antes do napoleon: título ``Examples: Exemplo`` e links em Markdown.

    O evento ``autodoc-process-docstring`` passa seis argumentos; só o último,
    a lista de linhas da docstring, importa aqui.
    """
    linhas: list[str] = evento[-1]
    for i, original in enumerate(linhas):
        titulo = original.strip() == "Examples: Exemplo"
        linha = original.replace("Examples: Exemplo", "Exemplo:") if titulo else original
        linhas[i] = _LINK_MD.sub(_link_rst, linha)


def _campos_dos_schemas() -> None:
    """Faz a entrada de cada campo depender só do schema, e não do que o processo já documentou.

    A cada campo, o autodoc copia para o schema as anotações das classes de base, para ler tipos escritos
    em comentário, que os schemas não têm. A cópia muda o schema para as páginas seguintes, e o que sai
    passa a depender da ordem delas e do ``-j``. Sem ela, o autodoc resolve o tipo, e ``InteiroSemBool``
    viraria ``Annotated[int, _ValidadorComum(func=...)]``: por isso, o tipo vem da classe que declara o campo.
    """
    acrescentar = PydanticFieldDocumenter.add_line

    def com_o_tipo_do_fonte(self: PydanticFieldDocumenter, line: str, source: str, *lineno: int) -> None:
        if line.startswith("   :type: "):
            nome = self.pydantic_field_name
            tipo = next(c.__annotations__[nome] for c in self.parent.__mro__ if nome in c.__annotations__)
            line = f"   :type: {tipo}" if isinstance(tipo, str) else line
        acrescentar(self, line, source, *lineno)

    PydanticFieldDocumenter.add_line = com_o_tipo_do_fonte
    PydanticFieldDocumenter.update_annotations = lambda _documentador, _schema: None


#: As restrições que a lista "Constraints" de cada campo publica: os limites e tamanhos do pydantic.
_LIMITES = frozenset({"ge", "gt", "le", "lt", "multiple_of", "min_length", "max_length"})


def _so_limites_nas_restricoes() -> None:
    """Tira da lista "Constraints" os metadados dos validadores internos, como ``func`` e ``recusa``.

    O autodoc-pydantic publica todo atributo de todo metadado do campo. Os dos validadores não ajudam quem lê,
    e o endereço de memória das funções (``<function _reject_bool at 0x...>``) muda a cada build.
    """
    todas = FieldInspector.get_constraints

    def so_limites(self: FieldInspector, field_name: str) -> dict[str, Any]:
        return {chave: valor for chave, valor in todas(self, field_name).items() if chave in _LIMITES}

    FieldInspector.get_constraints = so_limites


def setup(app: Sphinx) -> None:
    """Liga o ajuste das docstrings antes do napoleon (prioridade 500), as correções dos campos e as otimizações."""
    _campos_dos_schemas()
    _so_limites_nas_restricoes()
    app.connect("autodoc-process-docstring", _docstring, priority=400)
    _otimizacoes_sphinx.ativar(app)
