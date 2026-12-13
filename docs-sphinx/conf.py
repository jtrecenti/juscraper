"""Configuração do Sphinx da prova de conceito (ver docs-sphinx/README.md).

Lê as mesmas docstrings Google, em português, que o quartodoc lê hoje; nada em
``src/`` muda para este build.
"""
from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

AQUI = Path(__file__).parent
RAIZ = AQUI.parent

project = "juscraper"
author = "Julio Trecenti"
copyright = "2025, Julio Trecenti"
language = "pt_BR"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.intersphinx",
    "sphinx.ext.viewcode",
    "sphinxcontrib.autodoc_pydantic",
    "sphinx_copybutton",
    "myst_nb",
]

# --- docstrings -----------------------------------------------------------
napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_use_rtype = False
napoleon_attr_annotations = True
# Seções próprias do projeto: a primeira ganha o estilo de "Warns", e as
# duas de alias, o de parâmetros. Para o quartodoc, ``Avisos:`` existe porque
# ``Warns:`` derruba o build; aqui as duas funcionam.
napoleon_custom_sections = [
    ("Avisos", "Warns"),
    ("Aliases deprecados", "params_style"),
    ("Exemplo", "Examples"),
]


def _titulo_do_exemplo(*evento: Any) -> None:
    """Troca ``Examples: Exemplo`` (título à moda do griffe) pela seção ``Exemplo:``.

    O evento ``autodoc-process-docstring`` passa seis argumentos; só o último,
    a lista de linhas da docstring, importa aqui.
    """
    lines: list[str] = evento[-1]
    for i, linha in enumerate(lines):
        if linha.strip() == "Examples: Exemplo":
            lines[i] = linha.replace("Examples: Exemplo", "Exemplo:")


class _App(Protocol):
    """O pedaço de ``sphinx.application.Sphinx`` usado aqui (o Sphinx fica fora do ambiente do mypy)."""

    def connect(self, event: str, callback: Callable[..., None], priority: int = 500) -> int: ...


def setup(app: _App) -> None:
    """Liga o gancho do título dos exemplos, antes do napoleon (prioridade 500)."""
    app.connect("autodoc-process-docstring", _titulo_do_exemplo, priority=400)


autodoc_member_order = "bysource"
autodoc_typehints = "description"
autodoc_typehints_format = "short"
autodoc_default_options = {
    "members": True,
    "inherited-members": True,
    "show-inheritance": True,
}

# --- schemas pydantic -----------------------------------------------------
autodoc_pydantic_model_show_json = False
autodoc_pydantic_model_show_config_summary = True
autodoc_pydantic_model_show_validator_summary = True
autodoc_pydantic_model_show_field_summary = True
autodoc_pydantic_model_member_order = "bysource"
autodoc_pydantic_field_list_validators = True
autodoc_pydantic_field_show_constraints = False

# --- referências cruzadas -------------------------------------------------
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "pandas": ("https://pandas.pydata.org/docs/", None),
    "pydantic": ("https://docs.pydantic.dev/latest/", None),
    "requests": ("https://requests.readthedocs.io/en/latest/", None),
}
# Cada link quebrado vira aviso, e ``-W`` transforma aviso em erro. Na prova
# de conceito, o build roda sem ``-W`` para contar os avisos (README).
nitpicky = True

# --- notebooks ------------------------------------------------------------
# Os notebooks já têm as saídas gravadas e não são executados de novo.
nb_execution_mode = "off"
myst_enable_extensions = ["colon_fence", "deflist"]

# Os notebooks ficam em docs/notebooks/, fora desta pasta; o Sphinx só lê o
# que está dentro dela, então a cópia acontece a cada build.
_NOTEBOOKS = ["tjsp.ipynb"]
(AQUI / "exemplos").mkdir(exist_ok=True)
for _nb in _NOTEBOOKS:
    shutil.copy2(RAIZ / "docs" / "notebooks" / _nb, AQUI / "exemplos" / _nb)

exclude_patterns = ["_build", "README.md"]

# --- HTML -----------------------------------------------------------------
html_theme = "furo"
html_title = "juscraper"
html_theme_options = {
    "light_css_variables": {
        "color-brand-primary": "#005f73",
        "color-brand-content": "#005f73",
    },
    "source_repository": "https://github.com/jtrecenti/juscraper/",
    "source_branch": "main",
    "source_directory": "docs-sphinx/",
}
