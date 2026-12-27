"""Busca com teto e divisão por data: o portal que corta os resultados de uma busca num teto.

O subpacote se divide por papel, e os raspadores importam daqui:

- :mod:`.busca`: :class:`BuscaComTeto`, a declaração da busca e do portal que a corta, e os tipos do gancho de listas;
- :mod:`.entrada`: :func:`baixar_com_teto`, que escolhe entre a divisão e o laço de páginas comum;
- :mod:`.coleta`: :func:`baixar_dividindo_por_data`, a divisão da busca em janelas de data, e ``hoje``, a data de
  hoje da divisão, que os testes trocam em ``juscraper.utils.divisao.coleta.hoje``;
- :mod:`.listas`: as listas do índice de uma janela, no laço comum e na divisão;
- :mod:`.avisos`: os avisos da divisão.
"""
from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .avisos import REQUISICOES_SEM_AVISO, SEM_A_DATA
    from .busca import (
        BuscaComTeto,
        ForaDasListas,
        JanelaDaColeta,
        ListaDoIndice,
        ListasDaJanela,
        SubdivisaoAnotada,
        descrever_contagem,
        leitores_json,
        partes_do_corte,
    )
    from .coleta import RespostaInesperadaDaDivisaoError, baixar_dividindo_por_data
    from .entrada import OpcoesDaColeta, baixar_com_teto
else:
    _EXPORTS: dict[str, str] = {
        "REQUISICOES_SEM_AVISO": "juscraper.utils.divisao.avisos",
        "SEM_A_DATA": "juscraper.utils.divisao.avisos",
        "BuscaComTeto": "juscraper.utils.divisao.busca",
        "ForaDasListas": "juscraper.utils.divisao.busca",
        "JanelaDaColeta": "juscraper.utils.divisao.busca",
        "ListaDoIndice": "juscraper.utils.divisao.busca",
        "ListasDaJanela": "juscraper.utils.divisao.busca",
        "SubdivisaoAnotada": "juscraper.utils.divisao.busca",
        "descrever_contagem": "juscraper.utils.divisao.busca",
        "leitores_json": "juscraper.utils.divisao.busca",
        "partes_do_corte": "juscraper.utils.divisao.busca",
        "RespostaInesperadaDaDivisaoError": "juscraper.utils.divisao.coleta",
        "baixar_dividindo_por_data": "juscraper.utils.divisao.coleta",
        "OpcoesDaColeta": "juscraper.utils.divisao.entrada",
        "baixar_com_teto": "juscraper.utils.divisao.entrada",
    }

    def __getattr__(nome: str) -> object:
        """Carrega cada submódulo de divisão por data só quando um símbolo dele é lido."""
        modulo = _EXPORTS.get(nome)
        if modulo is None:
            raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")
        valor = getattr(import_module(modulo), nome)
        globals()[nome] = valor
        return valor


def __dir__() -> list[str]:
    """Lista os símbolos públicos do pacote antes do primeiro acesso."""
    return sorted({*globals(), *__all__})


__all__ = [
    "REQUISICOES_SEM_AVISO",
    "SEM_A_DATA",
    "BuscaComTeto",
    "ForaDasListas",
    "JanelaDaColeta",
    "ListaDoIndice",
    "ListasDaJanela",
    "OpcoesDaColeta",
    "RespostaInesperadaDaDivisaoError",
    "SubdivisaoAnotada",
    "baixar_com_teto",
    "baixar_dividindo_por_data",
    "descrever_contagem",
    "leitores_json",
    "partes_do_corte",
]
