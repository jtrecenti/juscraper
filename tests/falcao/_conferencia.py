"""Casos do Falcão no gate de comportamento da conferência de páginas (``tests/_conferencia.py``)."""
from __future__ import annotations

from juscraper.aggregators.falcao.client import FalcaoScraper
from tests._conferencia import CasoDeConferencia, json_do_sample, sem_chave

CASOS = (
    CasoDeConferencia(
        "sem quantidadeTotal",
        json_do_sample("falcao", "pesquisa/acordaos_normal.json"),
        sem_chave("quantidadeTotal"),
        lambda dados: FalcaoScraper._total_da_resposta(dados, 10),  # noqa: SLF001 - contagem do laço próprio
    ),
)
