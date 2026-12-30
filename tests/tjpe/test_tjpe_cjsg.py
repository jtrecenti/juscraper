"""Integration tests for the TJPE scraper (+Jurisprudência, API JSON)."""
from __future__ import annotations

import warnings
from datetime import date
from typing import Any

import pandas as pd
import pytest

from juscraper.common.texto import chave_de_comparacao
from juscraper.courts.tjpe.client import TJPEScraper
from tests._cjsg_integracao import CJSGComum

# Janela dos testes de filtro: em 18/12/2026, "dano moral" julgado em março de
# 2025 tinha 1996 decisões; com o relator, 22; com o assunto, 303.
JANELA = {"data_julgamento_inicio": "01/03/2025", "data_julgamento_fim": "31/03/2025"}
RELATOR = "Eurico Brandão de Barros Correia"
"""Da lista de relatores do formulário (``/api/v1/relatores``)."""
ASSUNTO = ("6226", "INCLUSÃO INDEVIDA EM CADASTRO DE INADIMPLENTES")
"""Código e nome na lista de assuntos do formulário (``/api/v1/assuntos``)."""


def _total(scraper: TJPEScraper, **filtros: Any) -> int:
    """O ``X-Total-Count`` da busca de "dano moral" na :data:`JANELA` (página 1 do ``cjsg_download``)."""
    paginas = scraper.cjsg_download("dano moral", paginas=1, tipo_decisao="todos", **JANELA, **filtros)
    assert isinstance(paginas, list)
    return int(paginas[0]["total"])


@pytest.mark.integration
class TestCJSGTJPE(CJSGComum):
    """Tests for cjsg of TJPE."""

    raspador = TJPEScraper
    colunas_minimas = ("processo", "relator", "ementa", "data_julgamento")

    def test_monocraticas_trazem_o_texto_em_decisao(self, scraper: TJPEScraper):
        df = scraper.cjsg("dano moral", paginas=1, tipo_decisao="monocraticas", **JANELA)
        assert len(df) > 0
        assert set(df["tipo_decisao"]) == {"monocratica"}
        assert df["decisao"].notna().all()

    def test_data_de_julgamento_filtra(self, scraper: TJPEScraper):
        """Cada decisão sai com a data pedida, também as eletrônicas, que trazem a hora na API."""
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
        """Sem ``meio_tramitacao``, a busca traz os físicos e os eletrônicos.

        Em 18/12/2026, a página 1 desta busca trazia 56 físicos e 44 eletrônicos
        (sample ``results_normal_page_01.json``).
        """
        df = scraper.cjsg(
            "dano moral", paginas=1, data_julgamento_inicio="01/03/2016", data_julgamento_fim="10/03/2016",
        )
        assert set(df["meio_tramitacao"]) == {"FISICO", "ELETRONICO"}

    def test_filtro_relator(self, scraper: TJPEScraper):
        """O total cai com o relator, e a página 1 traz só ele (a API escreve o nome sem acento, em maiúsculas)."""
        com_relator = _total(scraper, relator=RELATOR)
        assert 0 < com_relator < _total(scraper)
        df = scraper.cjsg("dano moral", paginas=1, tipo_decisao="todos", relator=RELATOR, **JANELA)
        assert len(df) == min(com_relator, 100)
        assert set(df["relator"].map(chave_de_comparacao)) == {chave_de_comparacao(RELATOR)}

    def test_filtro_assunto(self, scraper: TJPEScraper):
        """O total cai com o assunto, e a página 1 traz só ele."""
        codigo, nome = ASSUNTO
        com_assunto = _total(scraper, assunto=codigo)
        assert 0 < com_assunto < _total(scraper)
        df = scraper.cjsg("dano moral", paginas=1, tipo_decisao="todos", assunto=codigo, **JANELA)
        assert len(df) == min(com_assunto, 100)
        assert set(df["assunto"].map(chave_de_comparacao)) == {chave_de_comparacao(nome)}

    @pytest.mark.parametrize("numero", ["0000051-51.2015.8.17.1290", "411707900"])
    def test_filtro_numero_processo(self, scraper: TJPEScraper, numero: str):
        """O CNJ e o número antigo do mesmo processo acham as mesmas decisões: 3 em 30/12/2026."""
        df = scraper.cjsg("", numero_processo=numero, tipo_decisao="todos")
        assert len(df) >= 3
        assert set(df["processo"]) == {"0000051-51.2015.8.17.1290"}

    def test_pagina_com_decisao_que_a_api_nao_serve(self):
        """A página que contém uma decisão que a API não serve vem uma decisão por vez, sem ela.

        Em 19/12/2026, a 189ª decisão de "dano moral" (acórdãos e monocráticas,
        sem data) derrubava a página 2 com HTTP 500, também pedida sozinha, e
        era a única da página. Sem decisão assim na página (a API corrigida, ou
        a decisão empurrada para a página 3 por decisões novas), o teste é
        pulado: procure outra paginando a busca.
        """
        with warnings.catch_warnings(record=True) as avisos:
            warnings.simplefilter("always")
            df = TJPEScraper(sleep_time=0.3).cjsg("dano moral", paginas=[2], tipo_decisao="todos")
        puladas = [aviso for aviso in avisos if "não serve a decisão" in str(aviso.message)]
        if not puladas:
            pytest.skip("A página 2 de 'dano moral' não tem mais decisão que a API não serve.")
        assert len(df) == 100 - len(puladas)
        assert df["id_documento"].is_unique

    def test_colunas_da_api(self, pagina_1: pd.DataFrame):
        """Os textos saem sem as entidades HTML e sem a marca de destaque da busca."""
        textos = pd.concat([pagina_1["ementa"], pagina_1["acordao"], pagina_1["decisao"]]).dropna()
        assert len(textos) > 0
        assert not textos.str.contains("<mark>|&[a-z]+;", regex=True).any()
