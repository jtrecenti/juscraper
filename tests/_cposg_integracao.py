"""Teste de integração comum do ``cposg`` do eSAJ.

Cada tribunal herda de :class:`CposgComumEsaj` em ``tests/<sigla>/test_cposg_integration.py``, com o marker
``integration``, e declara ``sigla``, ``cnj`` (o processo dos samples) e ``cnj_inexistente``.
"""
from pathlib import Path
from typing import ClassVar

import pytest

import juscraper as jus


class CposgComumEsaj:
    """Um processo com recurso e um número que o 2º grau não tem, no mesmo lote."""

    sigla: ClassVar[str]
    cnj: ClassVar[str]
    cnj_inexistente: ClassVar[str]

    def test_cposg_le_o_recurso_e_separa_o_nao_encontrado(self, tmp_path: Path) -> None:
        scraper = jus.scraper(self.sigla, download_path=str(tmp_path))

        with pytest.warns(UserWarning, match=f"{self.cnj_inexistente}: nao_encontrado"):
            tabela = scraper.cposg([self.cnj, self.cnj_inexistente])

        lidas = tabela[tabela["id_cnj"] == self.cnj]
        assert lidas["motivo_falha"].isna().all()
        assert lidas["classe"].notna().all()
        assert (lidas["movimentacoes"].map(len) > 0).all()
        assert tabela[tabela["id_cnj"] == self.cnj_inexistente]["motivo_falha"].tolist() == ["nao_encontrado"]
