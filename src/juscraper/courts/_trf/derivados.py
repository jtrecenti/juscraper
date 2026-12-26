"""A busca por "Processo referência" dividida por data de autuação, para passar do que uma página mostra.

A página não tem paginador: mostra no máximo 30 processos no TJPE, e um só no TRF5, seja qual for a contagem. O
filtro "Data de Autuação" combina com o do processo referência, e cada período mostra os seus.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any, NamedTuple

LIMITE_DE_BUSCAS = 30
"""Quantas buscas por período se fazem para um número antes de o dar por incompleto.

Em 25/12/2026, 6 buscas trouxeram os 31 derivados de um processo do TJPE. No TRF5, 14 dos 18 de outro tinham a
mesma data, e nenhuma divisão os separa; depois de umas 50 buscas em poucos minutos, o portal respondeu 429.
"""


class PaginaDeDerivados(NamedTuple):
    """O que uma busca mostra: os processos, pelo código do PJe, e a contagem, ``None`` quando ela para no limite."""

    derivados: dict[str, dict[str, Any]]
    total: int | None

    @property
    def completa(self) -> bool:
        """Se a página mostra todos os processos que conta."""
        return self.total == len(self.derivados)


BuscaPorPeriodo = Callable[[date | None, date | None], PaginaDeDerivados | None]
"""Os derivados autuados de uma data até outra, ``None`` no lado sem limite; ``None`` no lugar da página, a falha."""


def dividir_por_data(
    pagina: PaginaDeDerivados, buscar: BuscaPorPeriodo, inicio: date, fim: date,
) -> tuple[dict[str, dict[str, Any]], bool]:
    """Os derivados da ``pagina`` e os que ela não mostra, e se vieram todos.

    ``inicio`` e ``fim`` só orientam a divisão: o primeiro período não tem começo, nem o último, fim. A falha de
    uma busca e o :data:`LIMITE_DE_BUSCAS` param a divisão e mantêm o que já veio.
    """
    divisao = _Divisao(buscar, inicio, fim)
    divisao.achados.update(pagina.derivados)
    completos = divisao.resolver(pagina, inicio, fim) is not None
    return divisao.achados, completos


class _Divisao:
    """A divisão de uma busca; ``achados`` junta os processos de todas as páginas."""

    def __init__(self, buscar: BuscaPorPeriodo, inicio: date, fim: date) -> None:
        self.achados: dict[str, dict[str, Any]] = {}
        self._buscar = buscar
        self._inicio, self._fim = inicio, fim
        self._restantes = LIMITE_DE_BUSCAS

    def resolver(self, pagina: PaginaDeDerivados, inicio: date, fim: date) -> set[str] | None:
        """Os códigos de todos os processos do período de ``pagina``; ``None`` se faltou algum."""
        if pagina.completa:
            return set(pagina.derivados)
        if inicio >= fim:
            return None
        meio = inicio + (fim - inicio) // 2
        recentes = self._periodo(meio + timedelta(days=1), fim)
        if recentes is None:
            return None
        dos_recentes = self.resolver(recentes, meio + timedelta(days=1), fim)
        antigos = self._o_que_sobra(pagina, recentes, dos_recentes) or self._periodo(inicio, meio)
        if antigos is None:
            return None
        dos_antigos = self.resolver(antigos, inicio, meio)
        return None if dos_recentes is None or dos_antigos is None else dos_recentes | dos_antigos

    @staticmethod
    def _o_que_sobra(
        pagina: PaginaDeDerivados, recentes: PaginaDeDerivados, codigos: set[str] | None,
    ) -> PaginaDeDerivados | None:
        """A página do período antigo pela conta, que poupa a busca dele; ``None`` quando a conta não a dá.

        ``codigos`` são os de todos os ``recentes``, ou ``None`` se faltou algum.
        """
        if recentes.total == 0:
            return pagina
        if pagina.total is None or recentes.total is None:
            return None
        total = pagina.total - recentes.total
        if codigos is None:
            return PaginaDeDerivados({}, 0) if total == 0 else None
        sobra = {codigo: derivado for codigo, derivado in pagina.derivados.items() if codigo not in codigos}
        return PaginaDeDerivados(sobra, total)

    def _periodo(self, inicio: date, fim: date) -> PaginaDeDerivados | None:
        """A busca do período; ``None`` depois da falha ou do limite, sem outro pedido."""
        if not self._restantes:
            return None
        self._restantes -= 1
        pagina = self._buscar(None if inicio == self._inicio else inicio, None if fim == self._fim else fim)
        if pagina is None:
            self._restantes = 0
        else:
            self.achados.update(pagina.derivados)
        return pagina
