"""Integration tests for the TJPI scraper."""
import pandas as pd
import pytest

from juscraper.common.cnj import CNJ_FORMATADO
from juscraper.courts.tjpi.client import TJPIScraper
from juscraper.courts.tjpi.download import _contagem
from tests._cjsg_integracao import TERMO, CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1


@pytest.mark.integration
class TestCJSGTJPI(CJSGComum):
    """Tests for cjsg of TJPI."""

    raspador = TJPIScraper
    colunas_minimas = ("processo", "ementa")

    def test_processo_no_formato_cnj(self, pagina_1: pd.DataFrame) -> None:
        """O CNJ vem do título de cada resultado; o texto da decisão nem sempre o traz com rótulo."""
        assert pagina_1["processo"].str.fullmatch(CNJ_FORMATADO, na=False).all(), pagina_1["processo"].tolist()

    def test_filtro_tipo(self, scraper: TJPIScraper) -> None:
        """``tipo`` com o valor do formulário traz só esse tipo ("Decisao Terminativa", sem acento, dava 0)."""
        df = scraper.cjsg(
            "dano moral",
            tipo="Decisão Terminativa",
            data_julgamento_inicio="2025-03-01",
            data_julgamento_fim="2025-03-31",
            paginas=1,
        )
        assert len(df) > 0
        assert all(tipo.startswith("Decisão Terminativa") for tipo in df["tipo"])

    # Filtros conferidos na auditoria de 17/12/2026 (#1127): o total cai em relação ao da página 1 crua de
    # ``TERMO`` (fixture ``brutos``), lido no rótulo "de um total de N jurisprudência(s)". A página não tem
    # coluna de relator nem de órgão, e a de classe só sai quando a decisão traz o rótulo "CLASSE:": a página 1
    # com o filtro confere o valor no ``inteiro_teor``, onde a auditoria o achou em 25/25 linhas.

    @staticmethod
    def _confere_no_inteiro_teor(df: pd.DataFrame, valor: str) -> None:
        inteiro_teor = df["inteiro_teor"]
        assert len(inteiro_teor) > 0
        assert inteiro_teor.str.contains(valor, case=False, regex=False, na=False).all()

    def test_filtro_relator(self, scraper: TJPIScraper, brutos: list) -> None:
        """O relator, só no ``inteiro_teor``: 14.171 de 211.360 e 25/25 linhas em 18/12/2026."""
        relator = "AGRIMAR RODRIGUES DE ARAUJO"
        com = scraper.cjsg_download(TERMO, paginas=1, relator=relator)
        assert 0 < total_da_pagina_1(_contagem, com) < total_da_pagina_1(_contagem, brutos)
        self._confere_no_inteiro_teor(scraper.cjsg_parse(com), relator)

    def test_filtro_classe(self, scraper: TJPIScraper, brutos: list) -> None:
        """A classe: 20.073 de 211.360 e 25/25 linhas no ``inteiro_teor`` em 18/12/2026.

        A coluna ``classe`` vem vazia na maior parte das linhas (16/25 na auditoria, 24/25 em 18/12/2026):
        a que vier tem de ser a pedida.
        """
        classe = "AGRAVO DE INSTRUMENTO"
        com = scraper.cjsg_download(TERMO, paginas=1, classe=classe)
        assert 0 < total_da_pagina_1(_contagem, com) < total_da_pagina_1(_contagem, brutos)
        df = scraper.cjsg_parse(com)
        self._confere_no_inteiro_teor(df, classe)
        if "classe" in df:
            assert set(df["classe"].dropna().str.upper()) <= {classe}

    def test_filtro_orgao(self, scraper: TJPIScraper, brutos: list) -> None:
        """O órgão, só no ``inteiro_teor``: 26.065 de 211.360 e 25/25 linhas em 18/12/2026."""
        orgao = "1ª Câmara Especializada Cível"
        com = scraper.cjsg_download(TERMO, paginas=1, orgao=orgao)
        assert 0 < total_da_pagina_1(_contagem, com) < total_da_pagina_1(_contagem, brutos)
        self._confere_no_inteiro_teor(scraper.cjsg_parse(com), orgao)
