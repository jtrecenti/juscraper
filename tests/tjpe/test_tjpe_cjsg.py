"""Integration tests for the TJPE scraper."""
from datetime import date

import pandas as pd
import pytest

from juscraper.courts.tjpe.client import TJPEScraper
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPE(CJSGComum):
    """Tests for cjsg of TJPE."""

    raspador = TJPEScraper
    colunas_minimas = ("processo", "relator", "ementa", "data_julgamento")

    def test_monocraticas_tem_coluna_ementa(self, scraper: TJPEScraper):
        """Monocráticas saem com a coluna ``ementa``, ausente (o bloco não tem ementa).

        "dano moral" tem monocráticas nos físicos. Nos eletrônicos, a busca
        sem data chega ao teto de 1000 documentos só com acórdãos, e com
        ``paginas=1`` (sem divisão) o resultado sai vazio com o aviso do teto
        (01/12/2026). Se este teste cai no ``UserWarning`` de "Nenhum
        documento encontrado" e os de acórdãos passam, a pesquisa de
        monocráticas está fora do ar no portal (madrugada de 29/11/2026):
        confira no portal e rode de novo.
        """
        df = scraper.cjsg("dano moral", paginas=1, tipo_decisao="monocraticas", meio_tramitacao="FISICO")
        assert len(df) > 0
        assert df["ementa"].map(pd.isna).all()

    def test_data_de_julgamento_filtra(self, scraper: TJPEScraper):
        """Cada decisão sai com a data pedida (27 acórdãos em 01/12/2026, os mesmos do navegador).

        De madrugada (01/12/2026), a pesquisa do portal respondeu "Nenhum
        documento encontrado" a esta busca, com a busca só por termo
        respondendo: se o teste cai nesse ``UserWarning``, confira no portal e
        rode de novo.
        """
        df = scraper.cjsg("dano", paginas=1, data_julgamento_inicio="15/01/2025", data_julgamento_fim="15/01/2025")
        assert len(df) > 0
        assert set(df["data_julgamento"]) == {date(2025, 1, 15)}

    @pytest.mark.parametrize("meio", ["FISICO", "ELETRONICO"])
    def test_meio_tramitacao_filtra(self, scraper: TJPEScraper, meio: str):
        """Com o meio de tramitação, cada decisão sai com o meio pedido."""
        df = scraper.cjsg("", paginas=1, classe="202", meio_tramitacao=meio)
        assert len(df) > 0
        assert set(df["meio_tramitacao"]) == {meio}

    def test_sem_meio_traz_os_dois_meios(self, scraper: TJPEScraper):
        """Sem ``meio_tramitacao``, as linhas vêm das duas buscas, a dos físicos e a dos eletrônicos.

        Com a opção "Ambos" do portal, os agravos (``classe="202"``) vinham só
        físicos (535, contra 1000 eletrônicos, em 01/12/2026).
        """
        df = scraper.cjsg("", paginas=1, classe="202")
        assert set(df["meio_tramitacao"]) == {"FISICO", "ELETRONICO"}
