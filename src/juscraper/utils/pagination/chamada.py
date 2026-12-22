"""O método público que roda uma coleta e o tribunal dele, que viajam juntos."""

from __future__ import annotations

from typing import NamedTuple


class Chamada(NamedTuple):
    """O método público que roda o lote e o tribunal dele.

    O ``metodo`` abre o aviso das falhas (:func:`~juscraper.core.lote.baixar_em_lote`) e, no
    :attr:`endpoint`, a pasta da retomada o grava com o ``tribunal``
    (:func:`~juscraper.utils.pagination.baixar_com_retomada`).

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
