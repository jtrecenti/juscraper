"""Integration tests for the TJRR scraper."""
from pathlib import Path

import pandas as pd
import pytest

from juscraper.courts.tjrr.client import TJRRScraper
from juscraper.courts.tjrr.download import _get_total_pages
from tests._cjsg_integracao import CJSGComum

# A busca vazia do 1º semestre de 2025 tinha 307 páginas de acórdãos (18/12/2026).
_SEMESTRE = {"data_julgamento_inicio": "01/01/2025", "data_julgamento_fim": "30/06/2025"}
_DESDE_2006 = {"data_julgamento_inicio": "01/01/2006", "data_julgamento_fim": "30/06/2026"}


def _paginas_de_acordaos(brutos: list | str) -> int:
    assert isinstance(brutos, list)
    return _get_total_pages(brutos[0])


@pytest.mark.integration
class TestCJSGTJRR(CJSGComum):
    """Tests for cjsg of TJRR."""

    raspador = TJRRScraper
    colunas_minimas = ("processo", "ementa", "relator")

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """Pagination brings *new* results from page 2, not a re-fetch of page 1.

        Asserting *new* processos (not just a larger count) pins the cursor
        actually advancing — a plain ``len(df_p2) > len(df_p1)`` passes even
        when page 2 merely repeats page 1's rows. This was the issue #287
        layer-2 bug (the backend ignored ``_first`` when the AJAX POST omitted
        the full results-form context); now fixed in ``_paginate``.
        """
        super().test_paginacao(pagina_1, paginas_1_e_2)
        novos = set(paginas_1_e_2["processo"]) - set(pagina_1["processo"])
        assert novos, "página 2 não trouxe processos novos (paginação presa)"

    def test_paginacao_traz_decisoes_monocraticas(self, scraper: TJRRScraper):
        """A página 2 traz as duas tabelas, acórdãos e monocráticas (#319).

        Antes, só a tabela de acórdãos era paginada, e a página 2 trazia 10
        linhas. "dano moral" tem centenas de páginas nas duas tabelas.
        """
        brutos = scraper.cjsg_download("dano moral", paginas=[2])
        assert "dataTablePesquisa2" in brutos[0]
        assert len(scraper.cjsg_parse(brutos)) == 20

    def test_acordaos_trazem_o_inteiro_teor(self, pagina_1: pd.DataFrame):
        """Os acórdãos trazem o texto inteiro, sem pedido a mais (#1326).

        O que estiver fora de segredo de justiça e vier sem ele emite o
        ``UserWarning`` do parser, que nos testes vira erro.
        """
        textos = pagina_1.loc[pagina_1["tipo_decisao"] == "acordao", "inteiro_teor"].dropna()
        assert len(textos) > 0
        assert (textos.str.len() > 2000).all()

    def test_diretorio_baixa_o_pdf_de_cada_monocratica_das_duas_paginas(self, scraper: TJRRScraper, tmp_path):
        """O PDF de cada monocrática fora de segredo de justiça, da página 1 e da 2 (#1326).

        Na página 2, o PDF só sai depois de paginar as monocráticas, com o
        ViewState da resposta. O PDF de outro processo, ou a falha, saem em
        ``motivo_falha`` com ``UserWarning``, que nos testes vira erro.
        """
        df = scraper.cjsg("dano moral", paginas=[1, 2], diretorio=tmp_path, **_SEMESTRE)
        monocraticas = df[df["tipo_decisao"] == "monocratica"]
        caminhos = monocraticas["caminho_inteiro_teor"].dropna()
        assert len(caminhos) >= 15  # de 20; as em segredo de justiça vêm sem o acordeão do PDF
        assert monocraticas["motivo_falha"].isna().all()
        for caminho in caminhos:
            assert Path(caminho).read_bytes().startswith(b"%PDF-")

    @pytest.mark.usefixtures("pagina_1")
    def test_segunda_busca_na_mesma_instancia_respeita_os_filtros(self, scraper: TJRRScraper):
        """A segunda busca não devolve os resultados da primeira.

        Com o ``JSESSIONID`` da busca anterior, o portal ignorava a busca nova
        e repetia os resultados antigos, sem aviso. A instância da classe já
        buscou antes, no mínimo a página 1 de ``"direito"`` sem filtro de
        data, que traz julgamentos fora do intervalo pedido aqui.
        """
        df = scraper.cjsg(
            "direito",
            data_julgamento_inicio="01/01/2024",
            data_julgamento_fim="30/06/2024",
            paginas=1,
        )
        assert len(df) > 0
        datas = pd.to_datetime(df["data_julgamento"]).dropna()
        assert len(datas) > 0
        assert datas.between("2024-01-01", "2024-06-30").all()

    def test_filtro_relator_traz_so_o_relator(self, scraper: TJRRScraper):
        """O relator vale só com o AJAX do checkbox; sem ele, vinham 3 de 20 linhas dele (17/12/2026)."""
        df = scraper.cjsg(
            "dano moral",
            relator=["ALMIRO PADILHA"],
            data_julgamento_inicio="01/01/2025",
            data_julgamento_fim="30/06/2025",
            paginas=1,
        )
        assert len(df) > 0
        assert set(df["relator"]) == {"ALMIRO PADILHA"}

    @pytest.fixture(scope="class")
    @classmethod
    def paginas_do_semestre(cls, scraper: TJRRScraper) -> int:
        return _paginas_de_acordaos(scraper.cjsg_download("", paginas=1, **_SEMESTRE))

    @pytest.fixture(scope="class")
    @classmethod
    def paginas_desde_2006(cls, scraper: TJRRScraper) -> int:
        return _paginas_de_acordaos(scraper.cjsg_download("", paginas=1, **_DESDE_2006))

    @staticmethod
    def _conferir(scraper: TJRRScraper, sem_filtro: int, brutos: list | str) -> pd.DataFrame:
        """A busca com o filtro tem menos páginas que sem ele e traz linhas na página 1."""
        assert _paginas_de_acordaos(brutos) < sem_filtro
        df = scraper.cjsg_parse(brutos)
        assert len(df) > 0
        return df

    @pytest.mark.parametrize(
        "nome",
        [
            "CÉSAR HENRIQUE ALVES",  # Turma Recursal, ``relatorList2``
            "BRUNO FERNANDO ALVES COSTA",  # aposentados e ex-convocados, ``relatorList3``
        ],
    )
    def test_filtro_relator_das_outras_listas(self, scraper: TJRRScraper, paginas_desde_2006: int, nome: str):
        """Cada lista de relatores tem o próprio AJAX; sem ele, o servidor ignorava o nome.

        Sem o AJAX de ``relatorList3``, ``BRUNO FERNANDO ALVES COSTA`` no 1º
        semestre de 2025 trazia todas as páginas da busca sem filtro (292, com
        o "Procedimento" padrão); com ele, 1 página, 8 de 8 linhas dele (18/12/2026).
        ``CÉSAR HENRIQUE ALVES`` vai de 2006 a 2026: no semestre, 0 linha.
        """
        brutos = scraper.cjsg_download("", paginas=1, relator=[nome], **_DESDE_2006)
        df = self._conferir(scraper, paginas_desde_2006, brutos)
        assert set(df["relator"]) == {nome}

    def test_filtro_classe(self, scraper: TJRRScraper, paginas_do_semestre: int):
        """A "Espécie de Recurso": 83 das 307 páginas, 20 de 20 linhas da classe (18/12/2026)."""
        brutos = scraper.cjsg_download("", paginas=1, classe="Apelação Cível", **_SEMESTRE)
        df = self._conferir(scraper, paginas_do_semestre, brutos)
        assert set(df["classe"]) == {"AC - Apelação Cível"}

    def test_filtro_numero_processo(self, scraper: TJRRScraper, paginas_do_semestre: int):
        brutos = scraper.cjsg_download("", paginas=1, numero_processo="0854582-31.2024.8.23.0010")
        df = self._conferir(scraper, paginas_do_semestre, brutos)
        assert set(df["processo"]) == {"0854582-31.2024.8.23.0010"}

    def test_filtro_data_publicacao(self, scraper: TJRRScraper, paginas_do_semestre: int):
        """``PUBLICACAO`` vale para a data de publicação; ``JULGAMENTO``, para a de julgamento.

        Com o "Procedimento" padrão, o intervalo valia para as duas datas:
        junho de 2025 trazia 58 páginas, contra 70 com ``PUBLICACAO`` (18/12/2026).
        """
        brutos = scraper.cjsg_download(
            "", paginas=1, data_publicacao_inicio="01/06/2025", data_publicacao_fim="30/06/2025",
        )
        df = self._conferir(scraper, paginas_do_semestre, brutos)
        assert pd.to_datetime(df["data_publicacao"]).between("2025-06-01", "2025-06-30").all()

    def test_filtro_orgao_julgador(self, scraper: TJRRScraper, paginas_do_semestre: int):
        brutos = scraper.cjsg_download("", paginas=1, orgao_julgador=["CAMARA_CRIMINAL"], **_SEMESTRE)
        df = self._conferir(scraper, paginas_do_semestre, brutos)
        assert set(df["orgao_julgador"]) == {"Câmara Criminal"}
