"""Integration tests for the TJPI scraper."""
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from juscraper.common.cnj import CNJ_FORMATADO
from juscraper.common.texto import html_para_texto, sem_acento
from juscraper.courts.tjpi.client import TJPIScraper
from juscraper.courts.tjpi.download import _contagem
from tests._baixar_um import baixar_um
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
            data_publicacao_inicio="2025-03-01",
            data_publicacao_fim="2025-03-31",
            paginas=1,
        )
        assert len(df) > 0
        assert all(tipo.startswith("Decisão Terminativa") for tipo in df["tipo"])
        assert df["data_publicacao"].between(date(2025, 3, 1), date(2025, 3, 31)).all()

    # Filtros conferidos na auditoria de 17/12/2026 (#1127): o total cai em relação ao da página 1 crua de
    # ``TERMO`` (fixture ``brutos``), lido no rótulo "de um total de N jurisprudência(s)", e a página 1 com o
    # filtro traz o valor na coluna, que vem da citação no fim do texto de cada decisão.

    @staticmethod
    def _confere(scraper: TJPIScraper, brutos: list, coluna: str, filtro: str, valor: str) -> None:
        # Em minúsculas e sem acento, que o portal responde com zero: o raspador confere o nome na lista dele.
        com = scraper.cjsg_download(TERMO, paginas=1, **{filtro: sem_acento(valor).lower()})
        assert 0 < total_da_pagina_1(_contagem, com) < total_da_pagina_1(_contagem, brutos)
        assert set(scraper.cjsg_parse(com)[coluna].str.upper()) == {valor.upper()}

    def test_filtro_relator(self, scraper: TJPIScraper, brutos: list) -> None:
        """14.171 de 211.360 em 18/12/2026."""
        self._confere(scraper, brutos, "relator", "relator", "AGRIMAR RODRIGUES DE ARAUJO")

    def test_filtro_classe(self, scraper: TJPIScraper, brutos: list) -> None:
        """20.073 de 211.360 em 18/12/2026."""
        self._confere(scraper, brutos, "classe", "classe", "AGRAVO DE INSTRUMENTO")

    def test_filtro_orgao(self, scraper: TJPIScraper, brutos: list) -> None:
        """26.065 de 211.360 em 18/12/2026."""
        self._confere(scraper, brutos, "orgao_julgador", "orgao", "1ª Câmara Especializada Cível")

    def test_baixar_acordaos(self, scraper: TJPIScraper, tmp_path: Path) -> None:
        """O inteiro teor de um acórdão, que a busca não traz, e o de uma decisão terminativa."""
        acordao = scraper.cjsg(TERMO, paginas=1, tipo="Acórdão").head(1)
        assert acordao["inteiro_teor"].isna().all()
        caminho = baixar_um(scraper.baixar_acordaos, tmp_path, id_documento=acordao["id_documento"].iloc[0])
        terminativa = scraper.cjsg(TERMO, paginas=1, tipo="Decisão Terminativa").head(1)
        baixados = scraper.baixar_acordaos(pd.concat([acordao, terminativa], ignore_index=True), diretorio=tmp_path)
        assert baixados["motivo_falha"].isna().all()
        assert baixados["caminho_acordao"].iloc[0] == caminho
        texto = html_para_texto(Path(caminho).read_text(encoding="utf-8")) or ""
        assert acordao["processo"].iloc[0] in texto
        assert len(texto) > 2 * len(acordao["ementa"].iloc[0])
