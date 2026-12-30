"""Testes de integração do ``cjsg`` no eproc do TRF2 e do TRF4: o mesmo formulário, com acervos diferentes.

A busca do dia :data:`DIA` cabe numa página e serve de base de comparação dos filtros. O total ("N documentos
encontrados") é lido da página crua, como a paginação o lê. Os números dos docstrings são de 26/12/2026.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from juscraper.courts._eproc.busca import Pagina, total_da_busca
from tests._cjsg_integracao import TERMO, CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1

DIA: dict[str, Any] = {"data_julgamento_inicio": "2024-03-06", "data_julgamento_fim": "2024-03-06"}


def total_do_eproc(brutos: list | str) -> int:
    """O total que a página 1 traz."""
    return total_da_pagina_1(lambda html: total_da_busca(Pagina.ler(html)), brutos)


class CJSGDoEprocNoTRF(CJSGComum):
    """Os testes ao vivo dos dois tribunais; a pausa entre os pedidos é a do raspador da classe."""

    colunas_minimas = ("processo", "relator", "decisao")

    @pytest.fixture(scope="class")
    @classmethod
    def do_dia(cls, scraper: Any) -> list:
        """A página 1 de ``TERMO`` no :data:`DIA`."""
        paginas: list = scraper.cjsg_download(TERMO, paginas=1, **DIA)
        return paginas

    def test_filtros_pelo_nome(self, scraper: Any, do_dia: list) -> None:
        """Classe, relator e órgão de uma decisão do dia trazem só as deles."""
        linha = scraper.cjsg_parse(do_dia).dropna(subset=["classe", "relator", "orgao_julgador"]).iloc[0]
        com = scraper.cjsg_download(
            TERMO, paginas=1, classe=linha["classe"], relator=linha["relator"],
            orgao_julgador=linha["orgao_julgador"], **DIA,
        )
        assert 0 < total_do_eproc(com) < total_do_eproc(do_dia)
        df = scraper.cjsg_parse(com)
        for coluna in ("classe", "relator", "orgao_julgador"):
            assert set(df[coluna].str.casefold()) == {linha[coluna].casefold()}

    def test_filtros_de_processo_e_publicacao(self, scraper: Any, do_dia: list) -> None:
        """O número traz só o processo, e o dia da publicação, só o que saiu nele."""
        linha = scraper.cjsg_parse(do_dia).dropna(subset=["processo", "data_publicacao"]).iloc[0]
        dia = str(linha["data_publicacao"])[:10]
        df = scraper.cjsg(
            TERMO, paginas=1, processo=linha["processo"], data_publicacao_inicio=dia, data_publicacao_fim=dia,
        )
        assert set(df["processo"]) == {linha["processo"]}
        assert linha["id_jurisprudencia"] in set(df["id_jurisprudencia"])
        assert {str(data)[:10] for data in df["data_publicacao"]} == {dia}

    def test_filtro_tipo_documento(self, scraper: Any, do_dia: list) -> None:
        """Cada tipo traz só o seu, e a coluna o repete."""
        com = scraper.cjsg_download(TERMO, paginas=1, tipo_documento="Decisão monocrática", **DIA)
        assert set(scraper.cjsg_parse(com)["tipo_documento"]) == {"Decisão monocrática"}
        assert 0 < total_do_eproc(com) < total_do_eproc(do_dia)

    def test_filtro_buscar_em(self, scraper: Any, do_dia: list) -> None:
        """O caput é parte da ementa, e o inteiro teor a inclui: o total sobe de um para o outro."""
        ementa, caput = (
            total_do_eproc(scraper.cjsg_download(TERMO, paginas=1, buscar_em=lugar, **DIA))
            for lugar in ("ementa", "caput")
        )
        assert 0 < caput < ementa < total_do_eproc(do_dia)

    def test_so_precedentes_e_agrupar_reduzem_a_busca(self, scraper: Any, brutos: list) -> None:
        """Em "dano moral", no TRF4: 200.080 documentos, 173.739 agrupados e 3.656 precedentes."""
        precedentes = total_do_eproc(scraper.cjsg_download(TERMO, paginas=1, so_precedentes_relevantes=True))
        agrupados = total_do_eproc(scraper.cjsg_download(TERMO, paginas=1, agrupar_resultados=True))
        assert 0 < precedentes < agrupados < total_do_eproc(brutos)

    def test_uma_instancia_por_vez(self, scraper: Any, do_dia: list) -> None:
        """As duas instâncias somam a busca inteira."""
        turmas = scraper.cjsg_download(TERMO, paginas=1, segundo_grau=False, **DIA)
        tribunal = scraper.cjsg_download(TERMO, paginas=1, turmas_recursais=False, **DIA)
        assert set(scraper.cjsg_parse(turmas)["instancia"]) == {"turma_recursal"}
        assert set(scraper.cjsg_parse(tribunal)["instancia"]) == {"segundo_grau"}
        assert total_do_eproc(turmas) + total_do_eproc(tribunal) == total_do_eproc(do_dia)

    def test_baixar_acordaos(self, scraper: Any, do_dia: list, tmp_path: Path) -> None:
        """O inteiro teor de um documento do tribunal; o lote não o pede de novo.

        O das turmas recursais do TRF4 depende do eproc de cada seção judiciária: em 27/12/2026, o de SC não abria.
        """
        df: pd.DataFrame = scraper.cjsg_parse(do_dia)
        df = df[df["instancia"] == "segundo_grau"].head(1)
        caminho = scraper.baixar_acordao(df["id_jurisprudencia"].iloc[0], diretorio=tmp_path)
        baixados = scraper.baixar_acordaos(df, diretorio=tmp_path)
        assert baixados["caminho_acordao"].tolist() == [caminho]
        assert baixados["motivo_falha"].isna().all()
        assert Path(caminho).stat().st_size > 1000
