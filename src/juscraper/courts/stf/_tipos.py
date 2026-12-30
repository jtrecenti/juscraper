"""Tipos leves do STF, lidos sem carregar os schemas."""
from __future__ import annotations

from typing import Literal, TypeAlias, get_args

Aba: TypeAlias = Literal["informacoes", "partes", "andamentos", "decisoes", "deslocamentos"]
ABAS: tuple[Aba, ...] = get_args(Aba)
"""As abas da página do processo que ``consultar_processos`` lê, na ordem do portal."""
