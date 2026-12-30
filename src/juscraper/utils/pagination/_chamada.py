"""Identificação do método público e tipos leves compartilhados por paginação e retomada."""
from __future__ import annotations

import os
from typing import NamedTuple

PastaDeRetomada = str | os.PathLike[str]


class Chamada(NamedTuple):
    """O método público que roda o lote, para o aviso e a pasta da retomada, e o tribunal dele.

    Attributes:
        tribunal: Sigla, para a pasta e as mensagens da retomada.
        metodo: Nome qualificado do método público (``"Raspador.baixar"``),
            ou só o endpoint (``"baixar"``).
    """

    tribunal: str
    metodo: str

    @property
    def endpoint(self) -> str:
        """O nome do método sem a classe: ``"Raspador.baixar"`` vira ``"baixar"``."""
        return self.metodo.rsplit(".", 1)[-1]


SEM_CHAMADA = Chamada("", "")
"""A :class:`Chamada` da coleta sem pasta de retomada, que não precisa dizer tribunal nem método."""
