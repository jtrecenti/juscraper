"""O fim da busca no portal cujo total de resultados não dá o número de páginas (TJRJ).

O total informado vale como o mínimo de páginas, e cada página diz se vem outra (``ha_mais``, das
:class:`~juscraper.utils.pagination.laco.OpcoesDoLaco`). Na pasta de ``retomada=``, a página grava no ``cursor`` a
seguinte, ou :data:`SEM_SEGUINTE` na última. A gravada antes de isso existir não tem ``cursor``: a que o total dava
por última, ou alguma depois dela, é pedida de novo, e é ela que diz se a busca continua.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, TypeVar

if TYPE_CHECKING:
    from .retomada import PaginaGravada

_Pagina = TypeVar("_Pagina")

#: O ``cursor`` da última página da busca.
SEM_SEGUINTE = 0


@dataclass
class FimDaBusca(Generic[_Pagina]):
    """A última página da busca, conhecida quando uma página lida ou gravada diz que não vem outra."""

    ha_mais: Callable[[_Pagina], bool]
    ultima: int | None = None

    def ler(self, pagina: int, conteudo: _Pagina) -> int:
        """Lê na página se vem outra; devolve o número da seguinte ou :data:`SEM_SEGUINTE`."""
        if self.ha_mais(conteudo):
            return pagina + 1
        self.ultima = pagina
        return SEM_SEGUINTE

    def passou(self, pagina: int) -> bool:
        """Se a ``pagina`` vem depois da última conhecida."""
        return self.ultima is not None and pagina > self.ultima


def ultima_gravada(gravadas: dict[int, PaginaGravada]) -> int | None:
    """A página gravada que disse ser a última da busca; ``None`` se nenhuma disse."""
    return min((numero for numero, gravada in gravadas.items() if gravada.cursor == SEM_SEGUINTE), default=None)


def com_a_seguinte_conhecida(gravadas: dict[int, PaginaGravada], n_pags: int) -> dict[int, PaginaGravada]:
    """As ``gravadas`` menos as que, de ``n_pags`` (o mínimo de páginas) em diante, não dizem se vem outra."""
    return {
        numero: gravada
        for numero, gravada in gravadas.items()
        if numero < n_pags or gravada.cursor is not None
    }
