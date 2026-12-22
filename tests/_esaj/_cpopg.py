"""Samples e marca comuns aos testes do parse do ``cpopg`` da família eSAJ."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from juscraper.courts._esaj.cpopg_parse import cpopg_parse_single_html
from tests._helpers import caminho_do_sample

# As tabelas do cpopg HTML, na ordem pública.
TABELAS = [
    "basicos", "partes", "movimentacoes", "peticoes_diversas",
    "audiencias", "historico_classes", "incidentes", "delegacia",
]
# Os samples gravados sem as movimentações (a página da busca, no TJSP) avisam disso na leitura.
SEM_MOVIMENTACOES = pytest.mark.filterwarnings("ignore:.*não traz as movimentações:UserWarning")


def sample(sigla: str, nome: str) -> Path:
    """O caminho do sample ``nome`` do ``cpopg`` de ``sigla``."""
    return caminho_do_sample(sigla, f"cpopg/{nome}")


def ler(sigla: str, nome: str) -> dict[str, pd.DataFrame]:
    """As tabelas que o parse da família lê do sample ``nome`` do ``cpopg`` de ``sigla``."""
    return cpopg_parse_single_html(str(sample(sigla, nome)))
