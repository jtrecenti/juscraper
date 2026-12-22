"""O gerador da página de filtros (``docs/_filtros.py``), carregado uma vez para os testes de ``tests/schemas``."""
from __future__ import annotations

from pathlib import Path

from tests._tooling import carregar_script

#: Seções, âncoras e tipo aceito de cada filtro (``tipo_de_entrada``). Fora de ``_registro.py``: o gerador o importa.
filtros = carregar_script("docs_filtros", Path(__file__).resolve().parents[2] / "docs" / "_filtros.py")
