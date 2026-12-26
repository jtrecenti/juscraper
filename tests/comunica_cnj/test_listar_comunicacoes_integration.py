"""Integração do ``listar_comunicacoes`` contra a API pública do ComunicaCNJ.

As páginas 1 e 2 de um termo num dia só, com 5 itens por página, a busca
pelo número do processo da primeira comunicação e cada limite de data
sozinho (a API aceita um sem o outro). O dia é
fixo e passado, para a contagem não depender da data em que o teste roda.
Rodar com ``uv run pytest tests/comunica_cnj -m integration``.
"""
import pandas as pd
import pytest

import juscraper as jus
from juscraper.aggregators.comunica_cnj.client import ComunicaCNJScraper

pytestmark = pytest.mark.integration

DIA = "2025-03-10"
COLUNAS = {"processo", "siglaTribunal", "texto", "link", "data_disponibilizacao"}


@pytest.fixture(scope="module")
def scraper() -> ComunicaCNJScraper:
    return jus.scraper("comunica_cnj")


@pytest.fixture(scope="module")
def tutela_no_dia(scraper: ComunicaCNJScraper) -> pd.DataFrame:
    """Páginas 1 e 2 de ``"tutela"`` disponibilizadas em ``DIA``, com 5 comunicações por página."""
    return scraper.listar_comunicacoes(
        "tutela",
        paginas=range(1, 3),
        data_disponibilizacao_inicio=DIA,
        data_disponibilizacao_fim=DIA,
        itens_por_pagina=5,
    )


def test_duas_paginas_do_dia_com_as_colunas_esperadas(tutela_no_dia: pd.DataFrame):
    assert set(tutela_no_dia.columns) >= COLUNAS
    assert len(tutela_no_dia) == 10
    assert tutela_no_dia["id"].is_unique
    assert (tutela_no_dia["data_disponibilizacao"].astype(str) == DIA).all()


def test_filtro_por_numero_do_processo(scraper: ComunicaCNJScraper, tutela_no_dia: pd.DataFrame):
    numero = tutela_no_dia["processo"].iloc[0]

    df = scraper.listar_comunicacoes(numero_processo=numero, paginas=1)

    assert len(df) > 0
    assert (df["processo"] == numero).all()


def test_filtro_por_sigla_do_tribunal(scraper: ComunicaCNJScraper, tutela_no_dia: pd.DataFrame):
    """A sigla da primeira comunicação do dia: as páginas filtradas só trazem esse tribunal.

    A API não expõe a contagem pelo raspador; o efeito do filtro aparece em que
    as páginas sem ele trazem também outros tribunais.
    """
    sigla = tutela_no_dia["siglaTribunal"].iloc[0]

    df = scraper.listar_comunicacoes(
        "tutela",
        paginas=range(1, 3),
        sigla_tribunal=sigla,
        data_disponibilizacao_inicio=DIA,
        data_disponibilizacao_fim=DIA,
        itens_por_pagina=5,
    )

    assert (tutela_no_dia["siglaTribunal"] != sigla).any()
    assert len(df) > 0
    assert (df["siglaTribunal"] == sigla).all()


def test_so_o_limite_superior_e_respeitado(scraper: ComunicaCNJScraper):
    """Só ``data_disponibilizacao_fim``: se a API o ignorasse, a página 1 traria comunicações recentes."""
    df = scraper.listar_comunicacoes("embargos infringentes", paginas=1, data_disponibilizacao_fim=DIA)

    assert len(df) > 0
    assert (df["data_disponibilizacao"].astype(str) <= DIA).all()


def test_so_o_limite_inferior_e_aceito(scraper: ComunicaCNJScraper):
    """Só ``data_disponibilizacao_inicio``: a API aceita sem o fim (a página 1 já vem das mais recentes)."""
    df = scraper.listar_comunicacoes("embargos infringentes", paginas=1, data_disponibilizacao_inicio=DIA)

    assert len(df) > 0
    assert (df["data_disponibilizacao"].astype(str) >= DIA).all()


def test_sigla_em_minusculas_traz_o_tribunal(scraper: ComunicaCNJScraper):
    """A API responde zero a ``trf3``; a lista de siglas do site a leva a ``TRF3``."""
    df = scraper.listar_comunicacoes(
        "resolucao", paginas=1, sigla_tribunal="trf3", itens_por_pagina=5,
        data_disponibilizacao_inicio="2026-11-03", data_disponibilizacao_fim="2026-11-03",
    )

    assert len(df) == 5
    assert set(df["siglaTribunal"]) == {"TRF3"}
