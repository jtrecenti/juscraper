"""Testes de integração comuns do ``cpopg`` do eSAJ, com os documentos públicos, e do ``vinculos``.

Cada tribunal herda de :class:`CpopgComumEsaj` numa classe ``TestCpopg<SIGLA>``
em ``tests/<sigla>/test_cpopg_integration.py``, com o marker ``integration``,
e declara ``sigla`` e ``cnj`` (o ``CPOPG_CNJ`` de
``tests/fixtures/capture/<sigla>.py``, o processo dos samples de
``tests/_esaj/test_cpopg_familia_contract.py``). Rodar com
``uv run pytest tests/<sigla>/test_cpopg_integration.py -m integration``.
"""
from pathlib import Path
from typing import ClassVar

import juscraper as jus


class CpopgComumEsaj:
    """O processo de ``cnj`` lido com as movimentações e os PDFs públicos."""

    sigla: ClassVar[str]
    cnj: ClassVar[str]

    def test_cpopg_baixa_o_processo_e_os_documentos_publicos(self, tmp_path: Path) -> None:
        scraper = jus.scraper(self.sigla, download_path=str(tmp_path / "download"))

        tabelas = scraper.cpopg(self.cnj, download_pecas=True, diretorio=tmp_path / "pecas")

        assert tabelas["basicos"][["processo", "motivo_falha"]].values.tolist() == [[self.cnj, None]]
        assert len(tabelas["movimentacoes"]) > 20
        caminhos = tabelas["movimentacoes"]["caminho_documento"].dropna().unique()
        assert len(caminhos) > 0
        assert all(Path(caminho).read_bytes().startswith(b"%PDF") for caminho in caminhos)

    def test_vinculos_le_a_pagina_do_processo(self, tmp_path: Path) -> None:
        vinculos = jus.scraper(self.sigla, download_path=str(tmp_path)).vinculos(self.cnj)

        assert set(vinculos["id_cnj"]) == {self.cnj}
        # O 2º grau, consultado também, pode não ter o número.
        do_primeiro = vinculos[vinculos["fonte"] == "cpopg"]
        assert set(do_primeiro["situacao"]) <= {"vinculado", "sem_vinculo"}
