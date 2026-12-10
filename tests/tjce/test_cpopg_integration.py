"""Integração do ``cpopg`` do TJCE, com os documentos públicos das movimentações.

O processo é o dos samples de ``tests/_esaj/test_cpopg_familia_contract.py``
(``CPOPG_CNJ`` de ``tests/fixtures/capture/tjce.py``). Rodar com
``uv run pytest tests/tjce/test_cpopg_integration.py -m integration``.
"""
from pathlib import Path

import pytest

import juscraper as jus
from tests.fixtures.capture.tjce import CPOPG_CNJ

pytestmark = pytest.mark.integration


def test_cpopg_baixa_o_processo_e_os_documentos_publicos(tmp_path):
    scraper = jus.scraper("tjce", download_path=str(tmp_path / "download"))

    tabelas = scraper.cpopg(CPOPG_CNJ, download_pecas=True, diretorio=tmp_path / "pecas")

    assert tabelas["basicos"][["id_processo", "motivo_falha"]].values.tolist() == [[CPOPG_CNJ, None]]
    assert len(tabelas["movimentacoes"]) > 20
    caminhos = tabelas["movimentacoes"]["caminho_documento"].dropna().unique()
    assert len(caminhos) > 0
    assert all(Path(caminho).read_bytes().startswith(b"%PDF") for caminho in caminhos)
