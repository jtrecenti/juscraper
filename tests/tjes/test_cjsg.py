"""Integration tests for the TJES scraper.

Os testes comuns do ``cjsg`` e as buscas que eles só leem, uma vez por
classe, vêm de ``tests/_cjsg_integracao.py``. No cjpg, a página 1 de
``"direito"`` pelo ``cjpg`` e pelo ``cjpg_download`` é feita uma vez por módulo, nas fixtures. Cada teste
com filtro, ``paginas`` ou download próprio faz a sua.

Os filtros de seleção conferidos na auditoria de 17/12/2026 (#1127) vão pelo
``*_download``, que dá o total (``total`` da resposta crua) e a página 1 no
mesmo pedido: o total cai em relação ao da página 1 crua de ``"direito"``, e
a página 1 só traz o valor na coluna.
"""
import pandas as pd
import pytest
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts.tjes.client import TJESScraper
from juscraper.courts.tjes.download import _RESPOSTA
from tests._cjsg_integracao import TERMO, CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1


@pytest.fixture(scope="module")
def scraper_cjpg() -> TJESScraper:
    """Raspador do cjpg; o cjsg usa o ``scraper`` da classe ``CJSGComum``."""
    return jus.scraper("tjes")


@pytest.fixture(scope="module")
def cjpg_brutos(scraper_cjpg: TJESScraper) -> list | str:
    """Primeira página de ``"direito"`` pelo ``cjpg_download``, crua."""
    return scraper_cjpg.cjpg_download("direito", paginas=1)


@pytest.fixture(scope="module")
def cjpg_pagina_1(scraper_cjpg: TJESScraper) -> pd.DataFrame:
    """Primeira página de ``"direito"`` pelo ``cjpg``."""
    return scraper_cjpg.cjpg("direito", paginas=1)


@pytest.mark.integration
class TestCJSGTJES(CJSGComum):
    """Tests for TJES cjsg."""

    raspador = TJESScraper
    colunas_minimas = ("processo", "ementa", "relator", "orgao_julgador")

    def test_filtro_data(self, scraper: TJESScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_julgamento_inicio="2024-01-01",
            data_julgamento_fim="2024-06-30",
            paginas=1,
        )
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_filtro_relator(self, scraper: TJESScraper):
        """Relator filter works."""
        df = scraper.cjsg(
            "direito",
            relator="HELIMAR PINTO",
            paginas=1,
        )
        assert len(df) > 0
        assert all(df["relator"] == "HELIMAR PINTO")

    def test_filtro_orgao_julgador(self, scraper: TJESScraper, brutos: list):
        com = scraper.cjsg_download(TERMO, paginas=1, orgao_julgador="Turma Recursal - 1ª Turma")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["orgao_julgador"]) == {"Turma Recursal - 1ª Turma"}

    def test_filtro_classe(self, scraper: TJESScraper, brutos: list):
        com = scraper.cjsg_download(TERMO, paginas=1, classe="Recurso Inominado Cível")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["classe"].str.upper()) == {"RECURSO INOMINADO CÍVEL"}

    def test_filtro_jurisdicao(self, scraper: TJESScraper, brutos: list):
        com = scraper.cjsg_download(TERMO, paginas=1, jurisdicao="Turma Recursal")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["jurisdicao"]) == {"Turma Recursal"}

    def test_filtro_assunto(self, scraper: TJESScraper, brutos: list):
        """O assunto pode ser qualquer um da lista (``lista_assunto``, juntada com "; ")."""
        com = scraper.cjsg_download(TERMO, paginas=1, assunto="Indenização por Dano Moral")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assuntos = scraper.cjsg_parse(com)["lista_assunto"]
        assert len(assuntos) > 0
        assert assuntos.str.contains("Indenização por Dano Moral", na=False).all()

    def test_busca_exata(self, scraper: TJESScraper):
        """A busca exata traz resultados (com ``exact_match=true``, o portal devolvia 0)."""
        df = scraper.cjsg(
            "dano moral",
            busca_exata=True,
            data_julgamento_inicio="2024-03-01",
            data_julgamento_fim="2024-03-31",
            paginas=1,
        )
        assert len(df) > 0

    def test_core_pje2g_mono(self, scraper: TJESScraper):
        """Querying the pje2g_mono core works."""
        df = scraper.cjsg("direito", core="pje2g_mono", paginas=1)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_cjsg_rejects_pje1g(self, scraper: TJESScraper):
        """cjsg raises ValidationError when core='pje1g' (use cjpg instead)."""
        with pytest.raises(ValidationError, match="cjpg"):
            # Core de 1º grau de propósito.
            scraper.cjsg("direito", core="pje1g", paginas=1)


@pytest.mark.integration
class TestCJPGTJES:
    """Tests for TJES cjpg (first instance)."""

    def test_busca_simples(self, cjpg_pagina_1):
        """Simple cjpg search returns results."""
        assert isinstance(cjpg_pagina_1, pd.DataFrame)
        assert len(cjpg_pagina_1) > 0

    def test_colunas_esperadas(self, cjpg_pagina_1):
        """cjpg result contains expected minimum columns."""
        colunas_minimas = {"processo", "ementa", "relator"}
        assert colunas_minimas.issubset(set(cjpg_pagina_1.columns))

    def test_download_e_parse(self, scraper_cjpg: TJESScraper, cjpg_brutos: list):
        """cjpg_download + cjpg_parse works (a página crua da fixture ``cjpg_brutos``)."""
        df = scraper_cjpg.cjpg_parse(cjpg_brutos)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_filtro_relator(self, scraper_cjpg: TJESScraper, cjpg_brutos: list):
        com = scraper_cjpg.cjpg_download("direito", paginas=1, relator="ALCENIR JOSE DEMO")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, cjpg_brutos)
        assert set(scraper_cjpg.cjpg_parse(com)["relator"]) == {"ALCENIR JOSE DEMO"}

    def test_filtro_orgao_julgador(self, scraper_cjpg: TJESScraper, cjpg_brutos: list):
        orgao = "Juízo de Direito do 1º Juizado Especial Cível, Criminal e da Fazenda Pública de São Mateus"
        com = scraper_cjpg.cjpg_download("direito", paginas=1, orgao_julgador=orgao)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, cjpg_brutos)
        assert set(scraper_cjpg.cjpg_parse(com)["orgao_julgador"]) == {orgao}

    def test_filtro_classe(self, scraper_cjpg: TJESScraper, cjpg_brutos: list):
        """A coluna traz a classe em maiúsculas."""
        com = scraper_cjpg.cjpg_download("direito", paginas=1, classe="Procedimento do Juizado Especial Cível")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, cjpg_brutos)
        assert set(scraper_cjpg.cjpg_parse(com)["classe"].str.upper()) == {"PROCEDIMENTO DO JUIZADO ESPECIAL CÍVEL"}

    def test_filtro_assunto(self, scraper_cjpg: TJESScraper, cjpg_brutos: list):
        """O assunto pode ser qualquer um da lista (``lista_assunto``, juntada com "; ")."""
        com = scraper_cjpg.cjpg_download("direito", paginas=1, assunto="Indenização por Dano Moral")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, cjpg_brutos)
        assuntos = scraper_cjpg.cjpg_parse(com)["lista_assunto"]
        assert len(assuntos) > 0
        assert assuntos.str.contains("Indenização por Dano Moral", na=False).all()

    def test_busca_exata(self, scraper_cjpg: TJESScraper):
        """A busca exata traz resultados (com ``exact_match=true``, o portal devolvia 0)."""
        df = scraper_cjpg.cjpg(
            "dano moral",
            busca_exata=True,
            data_julgamento_inicio="2024-03-01",
            data_julgamento_fim="2024-03-31",
            paginas=1,
        )
        assert len(df) > 0
