"""Integração do ``cjpg`` e do download da sentença do TJSP contra o portal.

Rodar com ``uv run pytest tests/tjsp/test_cjpg_integration.py -m integration``.
"""
from pathlib import Path

import pandas as pd
import pytest

from juscraper.courts.tjsp.client import TJSPScraper
from tests._baixar_um import baixar_um
from tests._cjsg_integracao import FiltrosDoCjpgEsaj, sem_zero_falso

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def cjpg_direito(tjsp: TJSPScraper) -> pd.DataFrame:
    """Páginas 1 e 2 de ``'direito'`` no cjpg, lidas pela paginação e pelo download da sentença.

    A busca tem milhões de sentenças: vazia, é o zero falso do portal, que
    sobreviveu às consultas de ``tentativas_no_zero`` (#1089), e não um
    defeito do teste que a usa.
    """
    return sem_zero_falso(tjsp.cjpg("direito", paginas=range(1, 3)), "cjpg('direito')")


def test_cjpg_pagina_duas_paginas(cjpg_direito):
    # Até 20: a ordem instável do portal pode pôr a mesma sentença nas duas páginas, e a repetida sai.
    assert 10 < len(cjpg_direito) <= 20
    assert set(cjpg_direito.columns) >= {"processo", "classe", "inteiro_teor", "cd_documento"}
    assert cjpg_direito[["cd_processo", "cd_foro", "cd_documento"]].notna().all().all()


def test_cjpg_com_intervalo_de_julgamento(tjsp: TJSPScraper):
    df = sem_zero_falso(
        tjsp.cjpg(
            "direito", data_disponibilizacao_inicio="01/01/2023", data_disponibilizacao_fim="31/12/2023", paginas=1,
        ),
        "cjpg('direito') em 2023",
    )
    assert len(df) <= 10  # a sentença que a página repete sai


def test_baixar_sentenca_pelos_codigos_da_primeira_linha(tjsp: TJSPScraper, cjpg_direito, tmp_path):
    linha = cjpg_direito.iloc[0]
    caminho = baixar_um(
        tjsp.baixar_sentencas,
        str(tmp_path),
        cd_processo=linha.cd_processo,
        cd_foro=linha.cd_foro,
        cd_documento=linha.cd_documento,
        nm_alias=linha.nm_alias,
    )
    assert Path(caminho).read_bytes().startswith(b"%PDF")


def test_baixar_sentencas_da_primeira_linha(tjsp: TJSPScraper, cjpg_direito, tmp_path):
    resultado = tjsp.baixar_sentencas(cjpg_direito.head(1), diretorio=str(tmp_path))
    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_sentenca"].iloc[0]).read_bytes().startswith(b"%PDF")


class TestFiltrosDoCjpgTJSP(FiltrosDoCjpgEsaj):
    """Ids conferidos em 22/12/2026, nas sentenças de 10/03/2025.

    O total do ``cjpg`` do TJSP muda entre duas consultas iguais, até uns 4% (``docs/condutas-dos-sistemas.md``):
    em 22/12/2026, o Termo Circunstanciado deu 355 e, minutos depois, 357 sentenças no dia.
    """

    dia = "10/03/2025"
    folga_da_soma = 0.05
    classes = (("8652", "Termo Circunstanciado"), ("8556", "Despejo por Falta de Pagamento Cumulado Com Cobrança"))
    assuntos = (("10311", "Irredutibilidade de Vencimentos"), ("6107", "Auxílio-Acidente (Art. 86)"))
    varas = (("100-12", "12ª Vara Cível"), ("161-3", "3ª Vara Cível"))

    @pytest.fixture
    def scraper(self, tjsp: TJSPScraper) -> TJSPScraper:
        return tjsp
