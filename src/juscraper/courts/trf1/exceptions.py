"""Avisos próprios do TRF1."""
from __future__ import annotations

from ...core.exceptions import ProcessoEmOutroTribunalWarning


class ProcessosDeMinasNoTRF6Warning(ProcessoEmOutroTribunalWarning):
    """A consulta do TRF1 recebeu números da Justiça Federal de Minas Gerais (``4.01.38xx``).

    Minas passou ao TRF6 em agosto de 2022, e os processos mantiveram o número. No TRF1, parte deles não
    aparece, e a maioria aparece numa cópia parada naquele ano; o andamento atual está no TRF6
    (ver ``docs/condutas-dos-sistemas.md``).

    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=ProcessosDeMinasNoTRF6Warning)``.
    """
