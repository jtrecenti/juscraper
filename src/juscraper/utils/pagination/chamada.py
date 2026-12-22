"""O método público que roda uma coleta e o tribunal dele, que viajam juntos."""

from __future__ import annotations

from typing import NamedTuple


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
