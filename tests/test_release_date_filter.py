"""Release-tier integration tests: date-window filter across every tribunal.

Strategy
--------
For every supported tribunal we run the same four assertions against the
reference window defined in ``tests/_helpers.py``:

1. ``cjsg`` with the date window fixed returns a non-empty DataFrame.
   Pesquisa is empty (``""``) by default; if the tribunal rejects that, we
   fall back to ``"direito"``.
2. If the DataFrame exposes a date-like column, every row falls inside the
   window. Tribunals without a date column only get the count check.
3. Pagination with ``paginas=range(1, 3)`` returns at least as many rows
   as ``paginas=1`` (strictly more if at least two pages exist).
4. A search restricted to the last day of each window, alone, returns no row
   from the following day across three pages (see ``run_fim_da_janela``).

These tests are expensive (one network round-trip per tribunal, sometimes
several). They are marked ``release`` so CI pipelines can skip them with
``-m "integration and not release"`` and only run the full suite before a
major release.

Usage
-----
All release tests       : ``pytest -m "integration and release"``
Fast CI integration only: ``pytest -m "integration and not release"``
Single tribunal         : ``pytest -m release -k tjrs``

Janela de referência
--------------------
Os testes release usam a mesma janela fixa em todos os tribunais: julgamento
de 10/03/2025 a 13/03/2025 (segunda a quinta, sem feriado, fora do recesso de
dezembro, janeiro e julho) e publicação de 10/03/2025 a 29/04/2025 (terça),
porque a publicação costuma vir dias ou semanas depois do julgamento.

Quatro dias bastam para trazer resultado mesmo em tribunal que publica pouco,
e a janela é estreita o bastante para que um filtro quebrado apareça: qualquer
data fora dela quer dizer que o backend ignorou o filtro.

O fim de cada janela precisa cair num dia seguido de dia útil com publicação.
O erro de limite mais comum em raspador é incluir o dia seguinte ao fim: somar
um dia à data final quando a API já inclui a meia-noite do dia informado, ou
converter o fim do dia de Brasília para UTC. As linhas que vazam assim têm a
data do dia seguinte, e o teste só as vê se esse dia tiver julgamento ou
publicação. Um fim na sexta deixa o vazamento cair no sábado, e um fim na
véspera de feriado deixa cair no feriado; nos dois casos o dia seguinte vem
vazio, o resultado parece correto e o teste passa com o raspador quebrado.

O fim certo é condição necessária, não suficiente. A asserção olha só a
primeira página, e as linhas vazadas só chegam a ela quando o backend ordena
por data decrescente ou quando o dia vazado pesa na janela. Na de julgamento,
de quatro dias, o dia seguinte vira cerca de um quinto dos resultados. Na de
publicação, de sete semanas, vira cerca de um trigésimo; num backend que
ordena por relevância, a primeira página pode vir sem nenhuma linha vazada.

``DATA_ALVO_BR`` abre as duas janelas; ``DATA_ALVO_FIM_BR`` fecha a de
julgamento e ``DATA_PUB_FIM_BR`` fecha a de publicação.
"""
from __future__ import annotations

import pandas as pd
import pytest

import juscraper as jus
from tests._helpers import run_filtro_data_unica, run_fim_da_janela, run_paginacao_data_unica

# Every tribunal registered in the public factory.
TRIBUNAIS = [
    "tjac", "tjal", "tjam", "tjba", "tjce", "tjdft", "tjes",
    "tjmg", "tjms", "tjmt", "tjpa", "tjpb", "tjpe", "tjpi",
    "tjpr",
    pytest.param("tjrj", marks=pytest.mark.xfail(strict=True, reason="TJRJ só filtra por ano (#220)")),
    "tjrn", "tjro", "tjrr", "tjrs", "tjsc", "tjsp",
    "tjto", "trf2", "trf4", "stm",
]


# Os tribunais vêm por fixture, e não por ``@pytest.mark.parametrize`` no teste:
# a marca direta grava o atributo ``pytestmark`` na função, o pytest inclui os
# atributos da função entre as palavras que ``-k`` procura, e ``-k stm`` casava
# com "pyteSTMark" em todos os casos, rodando a matriz inteira.
@pytest.fixture(params=TRIBUNAIS)
def tribunal(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.mark.integration
@pytest.mark.release
class TestReleaseFiltroDataUnica:
    """Date-window filter must work on every tribunal."""

    def test_filtro_data_unica(self, tribunal):
        """O cjsg com janela de datas retorna apenas resultados dentro do intervalo."""
        scraper = jus.scraper(tribunal)
        run_filtro_data_unica(scraper)

    def test_paginacao_com_data_unica(self, tribunal):
        """Paginação respeita o filtro de data."""
        scraper = jus.scraper(tribunal)
        df1, df2 = run_paginacao_data_unica(scraper)
        assert isinstance(df1, pd.DataFrame)
        assert isinstance(df2, pd.DataFrame)
        # paginas=range(1,3) should never return fewer rows than paginas=1.
        # Strict ">" would flake for tribunals with a single page on the
        # target date, so we use ">=" and leave the multi-page case to the
        # non-date-filtered pagination tests already in per-tribunal files.
        assert len(df2) >= len(df1)

    def test_fim_da_janela_sem_dia_seguinte(self, tribunal):
        """Busca de um dia só não traz linha do dia seguinte."""
        conferidas = run_fim_da_janela(jus.scraper(tribunal))
        if not conferidas:
            pytest.skip("nenhuma linha com data de julgamento ou de publicação no dia pedido")
