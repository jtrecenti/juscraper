"""Integração do ``cjsg`` do TJTO.

Do mesmo IP, o AWS WAF do portal deixa passar só 4 requisições e bloqueia a
5ª por 10 minutos ou mais, também de IP residencial e também com 1 minuto
entre as buscas (sonda de 29/11/2026: quatro buscas de uma página, uma por
minuto, e a quinta bloqueada). Requisições recusadas, como um ``curl`` com
user agent que não é de navegador, também contam. Por isso a suíte do TJTO,
com ``test_cjpg.py``, faz 4 POSTs: as colunas, a paginação e o parse vêm de
uma única busca de 2 páginas; os filtros de data e de instância, numa busca de uma página; e
o cjpg baixa uma página (a paginação dele é o mesmo laço do cjsg, coberto
offline em ``test_cjpg_contract.py``). ``tipo_documento="decisoes"`` e o
resto do contrato (filtros no payload, ``paginas`` inteiro, nomes recusados) ficam
nos testes offline. Rodar a suíte duas vezes em menos de 10 minutos cai no
bloqueio: ``BotChallengeBlockedError`` na primeira página, ou
``ColetaParcialError`` com ele em ``__cause__`` numa página seguinte. Sem
folga no limite, uma nova tentativa por timeout já bloqueia: o marker
``anti_bot`` converte o bloqueio em xfail, porque ele depende do IP.
"""
from datetime import date

import pytest

import juscraper as jus
from juscraper.courts.tjto.client import TJTOScraper
from juscraper.courts.tjto.download import RESULTS_PER_PAGE

COLUNAS = {
    "processo", "uuid", "classe", "tipo_julgamento", "assunto",
    "competencia", "instancia", "relator", "data_autuacao", "data_julgamento",
    "processo_link", "ementa", "inteiro_teor",
}

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]


def test_cjsg_duas_paginas_com_as_colunas_esperadas():
    """2 POSTs: as duas primeiras páginas de ``"cancelamento de voo"``, cruas e lidas."""
    scraper = jus.scraper("tjto")
    assert isinstance(scraper, TJTOScraper)
    brutos = scraper.cjsg_download('"cancelamento de voo"', paginas=range(1, 3))
    df = scraper.cjsg_parse(brutos)
    assert len(brutos) == 2
    assert COLUNAS.issubset(df.columns)
    # Páginas cheias, sem repetir entre as duas.
    assert len(df) == 2 * RESULTS_PER_PAGE
    assert df["uuid"].is_unique
    assert set(df["instancia"]) == {"segundo_grau", "turma_recursal"}
    # Acórdãos: a ementa vem na própria busca (#1327).
    assert df["ementa"].notna().mean() > 0.9
    assert df["inteiro_teor"].isna().all()


def test_cjsg_filtro_data_e_turmas_recursais():
    df = TJTOScraper().cjsg(
        "direito",
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="30/06/2024",
        segundo_grau=False,
        paginas=1,
    )
    assert not df.empty
    assert df["data_julgamento"].dropna().between(date(2024, 1, 1), date(2024, 6, 30)).all()
    assert set(df["instancia"]) == {"turma_recursal"}
