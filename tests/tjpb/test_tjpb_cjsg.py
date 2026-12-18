"""Integration tests for the TJPB scraper."""
import pytest

from juscraper.courts.tjpb.client import TJPBScraper
from juscraper.utils.pagination import contagem_json
from tests._cjsg_integracao import TERMO, CJSGComum

PROCESSO = "0815435-18.2022.8.15.0001"
"""Processo com acórdão na busca por "dano moral" (conferido em 17/12/2026)."""


@pytest.mark.integration
class TestCJSGTJPB(CJSGComum):
    """Tests for cjsg of TJPB."""

    raspador = TJPBScraper
    colunas_minimas = ("processo", "ementa")

    def test_filtro_numero_processo(self, scraper: TJPBScraper) -> None:
        """A busca com ``numero_processo`` traz só esse processo.

        Com o campo errado (``nr_rocesso``), o servidor ignorava o filtro e a
        página 1 vinha com 10 processos quaisquer.
        """
        df = scraper.cjsg("dano moral", numero_processo=PROCESSO, paginas=1)
        assert set(df["processo"]) == {PROCESSO}

    # Filtros conferidos na auditoria de 17/12/2026 (#1127), com os ids do formulário do portal. A resposta não
    # traz a classe, o órgão, o relator, a origem nem o tipo da decisão, e a conferência é só pelo total
    # (``total`` da página 1 crua), contra o da página 1 crua de ``TERMO`` (fixture ``brutos``).

    def test_filtro_id_classe(self, scraper: TJPBScraper, brutos: list) -> None:
        """Classe 50, Apelação Cível."""
        assert 0 < _total(scraper.cjsg_download(TERMO, paginas=1, id_classe="50")) < _total(brutos)

    def test_filtro_id_orgao_julgador(self, scraper: TJPBScraper, brutos: list) -> None:
        """Órgão 6, 1ª Câmara Cível."""
        assert 0 < _total(scraper.cjsg_download(TERMO, paginas=1, id_orgao_julgador="6")) < _total(brutos)

    def test_filtro_id_relator(self, scraper: TJPBScraper, brutos: list) -> None:
        assert 0 < _total(scraper.cjsg_download(TERMO, paginas=1, id_relator="18")) < _total(brutos)

    def test_filtro_id_origem(self, scraper: TJPBScraper, brutos: list) -> None:
        """O padrão é ``"8,2"``; só ``"8"`` deixa poucos resultados (13 de 49.764 sem data, em 17/12/2026)."""
        assert 0 < _total(scraper.cjsg_download(TERMO, paginas=1, id_origem="8")) < _total(brutos)

    def test_filtro_decisoes(self, scraper: TJPBScraper, brutos: list) -> None:
        """``decisoes=True`` traz só as decisões monocráticas (140 de 744 em "dano moral", 17/12/2026)."""
        assert 0 < _total(scraper.cjsg_download(TERMO, paginas=1, decisoes=True)) < _total(brutos)


def _total(brutos: list | str) -> int:
    assert isinstance(brutos, list)
    total = contagem_json(brutos[0], "total")
    assert total is not None
    return total
