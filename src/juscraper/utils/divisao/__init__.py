"""Busca com teto e divisão por data: o portal que corta os resultados de uma busca num teto.

O subpacote se divide por papel, e os raspadores importam daqui:

- :mod:`.busca`: :class:`BuscaComTeto`, a declaração da busca e do portal que a corta, e os tipos do gancho de listas;
- :mod:`.entrada`: :func:`baixar_com_teto`, que escolhe entre a divisão e o laço de páginas comum;
- :mod:`.coleta`: :func:`baixar_dividindo_por_data`, a divisão da busca em janelas de data, e ``hoje``, a data de
  hoje da divisão, que os testes trocam em ``juscraper.utils.divisao.coleta.hoje``;
- :mod:`.listas`: as listas do índice de uma janela, no laço comum e na divisão;
- :mod:`.avisos`: os avisos da divisão.
"""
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
