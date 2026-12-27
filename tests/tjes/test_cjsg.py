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
from collections.abc import Callable
from datetime import time
from functools import cache

import pandas as pd
import pytest
from pydantic import ValidationError

import juscraper as jus
from juscraper.common.cnj import CNJ_FORMATADO
from juscraper.courts.tjes.client import TJESScraper
from juscraper.courts.tjes.download import _RESPOSTA
from tests._cjsg_integracao import TERMO, CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1

MARCO_DE_2014 = {"data_julgamento_inicio": "2014-03-01", "data_julgamento_fim": "2014-03-31"}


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


@pytest.fixture(scope="module")
def sem_filtro() -> Callable[[str], list]:
    """Página 1 crua de ``"dano moral"`` sem filtro em cada core, baixada uma vez por módulo.

    Traz o ``total`` e as contagens por nome de cada campo (``facets``).
    """
    scraper = jus.scraper("tjes")

    @cache
    def pagina(core: str) -> list:
        if core == "pje1g":
            brutos = scraper.cjpg_download("dano moral", paginas=1, tamanho_pagina=1)
        else:
            brutos = scraper.cjsg_download("dano moral", core=core, paginas=1, tamanho_pagina=1)
        assert isinstance(brutos, list)
        return brutos

    return pagina


@pytest.fixture(scope="module")
def total_sem_filtro(sem_filtro: Callable[[str], list]) -> Callable[[str], int]:
    """Total de ``"dano moral"`` sem filtro em cada core."""
    return lambda core: total_da_pagina_1(_RESPOSTA, sem_filtro(core))


def _conferir_filtro(total_sem_filtro: int, com_filtro: list | str, parse, coluna: str, valor: str) -> None:
    """O filtro reduz o total, e a página 1 traz só ``valor`` na ``coluna``."""
    assert isinstance(com_filtro, list)
    assert 0 < com_filtro[0]["total"] < total_sem_filtro
    df = parse(com_filtro)
    assert len(df) > 0
    # O índice guarda parte dos nomes com espaço nas pontas ("TERCEIRA CÂMARA CÍVEL "), e a coluna sai aparada.
    assert set(df[coluna]) == {valor}


@pytest.mark.integration
class TestCJSGTJES(CJSGComum):
    """Tests for TJES cjsg."""

    raspador = TJESScraper
    colunas_minimas = ("processo", "ementa", "relator", "orgao_julgador")

    def test_filtro_data(self, scraper: TJESScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_juntada_inicio="2024-01-01",
            data_juntada_fim="2024-06-30",
            paginas=1,
        )
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_filtro_relator(self, scraper: TJESScraper):
        """Relator filter works."""
        df = scraper.cjsg(
            "direito",
            relator="Helimar Pinto",
            paginas=1,
        )
        assert len(df) > 0
        assert all(df["relator"] == "HELIMAR PINTO")

    def test_filtro_orgao_julgador(self, scraper: TJESScraper, brutos: list):
        com = scraper.cjsg_download(TERMO, paginas=1, orgao_julgador="turma recursal - 1ª turma")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["orgao_julgador"]) == {"Turma Recursal - 1ª Turma"}

    def test_filtro_classe(self, scraper: TJESScraper, brutos: list):
        """A classe sem acento e em minúsculas dava 0; a grafia que o portal repete em maiúsculas vai como veio."""
        apelacao = scraper.cjsg_download(TERMO, paginas=1, classe="apelacao civel")
        assert set(scraper.cjsg_parse(apelacao)["classe"]) == {"APELAÇÃO CÍVEL"}
        com = scraper.cjsg_download(TERMO, paginas=1, classe="Recurso Inominado Cível")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["classe"].str.upper()) == {"RECURSO INOMINADO CÍVEL"}

    def test_so_as_turmas_recursais(self, scraper: TJESScraper, brutos: list):
        com = scraper.cjsg_download(TERMO, paginas=1, segundo_grau=False, turmas_recursais=True)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["instancia"]) == {"turma_recursal"}

    def test_filtro_assunto(self, scraper: TJESScraper, brutos: list):
        """O assunto pode ser qualquer um da lista (``lista_assunto``, juntada com "; ")."""
        com = scraper.cjsg_download(TERMO, paginas=1, assunto="indenizacao por dano moral")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assuntos = scraper.cjsg_parse(com)["lista_assunto"]
        assert len(assuntos) > 0
        assert assuntos.str.contains("Indenização por Dano Moral", na=False).all()

    def test_busca_exata(self, scraper: TJESScraper):
        """A busca exata traz resultados (com ``exact_match=true``, o portal devolvia 0)."""
        df = scraper.cjsg(
            "dano moral",
            busca_exata=True,
            data_juntada_inicio="2024-03-01",
            data_juntada_fim="2024-03-31",
            paginas=1,
        )
        assert len(df) > 0

    @pytest.mark.parametrize(
        ("core", "relator"),
        [("legado", "ADALTO DIAS TRISTÃO"), ("turma_recursal_legado", "PAULO ABIGUENEM ABIB")],
    )
    def test_filtro_relator_nos_cores_legados(self, scraper: TJESScraper, total_sem_filtro, core, relator):
        """Nos cores legados, o relator filtra pelo campo do core.

        Com ``magistrado``, o valor virava busca no texto: em 18/12/2026, 7 de
        50 linhas de ADALTO DIAS TRISTÃO no ``legado``.
        """
        com_filtro = scraper.cjsg_download("dano moral", core=core, relator=relator.lower(), paginas=1)
        _conferir_filtro(total_sem_filtro(core), com_filtro, scraper.cjsg_parse, "relator", relator)

    @pytest.mark.parametrize("orgao", ["TERCEIRA CÂMARA CÍVEL", "SEGUNDA CÂMARA CÍVEL"])
    def test_orgao_julgador_do_legado_conta_como_a_faceta(self, scraper: TJESScraper, sem_filtro, orgao):
        """O total com o órgão é a contagem dele na busca sem filtro, com ou sem espaço no índice.

        Em 20/12/2026, pelo parâmetro ``orgao_julgador``, "TERCEIRA CÂMARA CÍVEL",
        guardado com um espaço no fim, dava zero, e "SEGUNDA CÂMARA CÍVEL", 3.752
        das 8.677 decisões de "dano moral" na faceta: o servidor juntava o órgão
        ao termo sem parênteses, e o Solr lia "moral E órgão".
        """
        brutos = sem_filtro("legado")
        facetas = brutos[0]["facets"]["facet_fields"]["orgao_julgador"]
        contagem = sum(n for nome, n in zip(facetas[0::2], facetas[1::2], strict=True) if nome.strip() == orgao)
        com_filtro = scraper.cjsg_download("dano moral", core="legado", orgao_julgador=orgao, paginas=1)
        _conferir_filtro(total_da_pagina_1(_RESPOSTA, brutos), com_filtro, scraper.cjsg_parse, "orgao_julgador", orgao)
        assert total_da_pagina_1(_RESPOSTA, com_filtro) == contagem

    def test_datas_nao_encolhem_o_termo(self, scraper: TJESScraper):
        """Com as datas, "dano moral" traz mais que "moral": o termo vai entre parênteses.

        O servidor junta as datas ao termo com AND; sem os parênteses, "dano
        moral" virava "moral E datas", e os dois totais saíam iguais (6.634 no
        ``pje2g`` em 20/12/2026, contra 11.415 com os parênteses).
        """
        datas = {"data_juntada_inicio": "2024-01-01", "data_juntada_fim": "2024-06-30"}
        dano_moral = scraper.cjsg_download("dano moral", paginas=1, tamanho_pagina=1, **datas)
        moral = scraper.cjsg_download("moral", paginas=1, tamanho_pagina=1, **datas)
        assert total_da_pagina_1(_RESPOSTA, dano_moral) > total_da_pagina_1(_RESPOSTA, moral)

    def test_filtro_classe_na_turma_recursal_legado(self, scraper: TJESScraper, total_sem_filtro):
        """A classe do ``turma_recursal_legado`` filtra pelo ``classe_processo``; no outro campo, virava texto."""
        classe = "Embargos de Declaração"
        com_filtro = scraper.cjsg_download("dano moral", core="turma_recursal_legado", classe=classe, paginas=1)
        _conferir_filtro(total_sem_filtro("turma_recursal_legado"), com_filtro, scraper.cjsg_parse, "classe", classe)

    def test_processo_e_data_da_turma_recursal_legado(self, scraper: TJESScraper):
        """O core manda o CNJ sem os zeros à esquerda; ``processo`` sai formatado.

        O que não sai formatado é o número que não é CNJ do TJES, só com dígitos
        (número antigo dos Juizados ou dígito verificador errado na fonte). O período é o do julgamento.
        """
        df = scraper.cjsg("dano moral", core="turma_recursal_legado", paginas=1, **MARCO_DE_2014)
        assert {(dia.year, dia.month) for dia in df["data_julgamento"]} == {(2014, 3)}
        assert (df["data_hora_julgamento"].dt.time != time.min).all()
        processos = df["processo"]
        formatados = processos.str.fullmatch(CNJ_FORMATADO)
        assert formatados.any(), processos.tolist()
        assert processos[~formatados].str.fullmatch(r"\d+").all(), processos[~formatados].tolist()

    def test_processo_e_data_do_legado(self, scraper: TJESScraper):
        """O core junta o número antigo ao CNJ com " | "; ``processo`` sai só com o CNJ.

        Em 26/12/2026, todo número de março de 2014 trazia um CNJ, e a página 1
        de "dano moral" trazia números com e sem o antigo. O período é o do julgamento.
        """
        df = scraper.cjsg("dano moral", core="legado", paginas=1, **MARCO_DE_2014)
        assert {(dia.year, dia.month) for dia in df["data_julgamento"]} == {(2014, 3)}
        assert df["processo"].str.fullmatch(CNJ_FORMATADO, na=False).all(), df["processo"].tolist()
        assert df["numero_antigo"].notna().any(), df["numero_antigo"].tolist()

    def test_core_pje2g_mono(self, scraper: TJESScraper):
        """Querying the pje2g_mono core works."""
        df = scraper.cjsg("direito", core="pje2g_mono", paginas=1)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_cjsg_rejects_pje1g(self, scraper: TJESScraper):
        """The cjsg search raises ValidationError when core='pje1g' (use cjpg instead)."""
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
        """The cjpg result contains expected minimum columns."""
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
            data_juntada_inicio="2024-03-01",
            data_juntada_fim="2024-03-31",
            paginas=1,
        )
        assert len(df) > 0

    def test_filtro_comarca(self, scraper_cjpg: TJESScraper, total_sem_filtro):
        """``comarca`` restringe o ``cjpg`` à comarca pedida, que a coluna ``comarca`` confere."""
        com_filtro = scraper_cjpg.cjpg_download("dano moral", paginas=1, comarca="Vitória")
        _conferir_filtro(total_sem_filtro("pje1g"), com_filtro, scraper_cjpg.cjpg_parse, "comarca", "Vitória")
