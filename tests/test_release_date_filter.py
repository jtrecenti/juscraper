"""Release-tier integration tests: date-window filter across every tribunal.

Strategy
--------
For every supported tribunal we run the same three assertions against the
reference window defined in ``tests/helpers.py``, whose module docstring
explains why each window must end on a day followed by a working day:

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

Known failures
--------------
``KNOWN_FILTRO_FAILURES`` lists tribunals whose date-filter test is
currently broken; ``KNOWN_PAGINACAO_FAILURES`` does the same for the
pagination test (typically HTTP errors rather than filter bugs). Entries
use ``strict=True`` xfail, so a tribunal that starts passing becomes a
loud signal to remove it from the list.
"""
from __future__ import annotations

import pandas as pd
import pytest

import juscraper as jus
from tests.helpers import run_filtro_data_unica, run_fim_da_janela, run_paginacao_data_unica

# Every tribunal registered in the public factory.
TRIBUNAIS = [
    "tjac", "tjal", "tjam", "tjap", "tjba", "tjce", "tjdft", "tjes",
    "tjgo", "tjmg", "tjms", "tjmt", "tjpa", "tjpb", "tjpe", "tjpi",
    "tjpr", "tjrj", "tjrn", "tjro", "tjrr", "tjrs", "tjsc", "tjsp",
    "tjto", "stm",
]

_TJGO_TURNSTILE = (
    "Projudi 3.194.1 (12/11/2026) valida o token Cloudflare Turnstile, que o raspador "
    "não envia: toda busca volta vazia, com UserWarning"
)

# Tribunals where the date filter itself is broken. Remove once fixed.
KNOWN_FILTRO_FAILURES = {
    "tjgo": _TJGO_TURNSTILE,
    "tjap": "Tucujuris UI/backend does not expose date filtering (no date input exists)",
    "tjrj": "ASP.NET backend exposes only year-level filter (ano_inicio/ano_fim); "
            "InputCJSGTJRJ rejects data_julgamento_*/data_publicacao_* via extra=forbid (refs #143, #220)",
}

# Tribunals where pagination specifically is broken (usually HTTP errors
# bubbling up on page 2). Subset of above for clarity.
KNOWN_PAGINACAO_FAILURES = {
    "tjgo": _TJGO_TURNSTILE,
    "tjap": "Tucujuris UI/backend does not expose date filtering; run_paginacao_data_unica "
            "exhausts every date-filter set and re-raises TypeError (same root cause as "
            "KNOWN_FILTRO_FAILURES).",
    "tjrj": "test passes data_julgamento_*/data_publicacao_* kwargs that TJRJ rejects via "
            "extra=forbid (granularidade so anual). Same root cause as KNOWN_FILTRO_FAILURES (refs #220).",
}


def _xfail_if_known(tribunal: str, known: dict[str, str]):
    """Wrap *tribunal* with a strict xfail marker if it appears in *known*."""
    if tribunal in known:
        return pytest.param(
            tribunal,
            marks=pytest.mark.xfail(reason=known[tribunal], strict=True),
        )
    return tribunal


def _params(known: dict[str, str]):
    return [_xfail_if_known(t, known) for t in TRIBUNAIS]


# Os tribunais vêm por fixture, e não por ``@pytest.mark.parametrize`` no teste:
# a marca direta grava o atributo ``pytestmark`` na função, o pytest inclui os
# atributos da função entre as palavras que ``-k`` procura, e ``-k stm`` casava
# com "pyteSTMark" em todos os casos, rodando a matriz inteira.
@pytest.fixture(params=_params(KNOWN_FILTRO_FAILURES))
def tribunal(request: pytest.FixtureRequest) -> str:
    """Sigla de cada tribunal, com xfail estrito nos de ``KNOWN_FILTRO_FAILURES``."""
    return str(request.param)


@pytest.fixture(params=_params(KNOWN_PAGINACAO_FAILURES))
def tribunal_paginacao(request: pytest.FixtureRequest) -> str:
    """Sigla de cada tribunal, com xfail estrito nos de ``KNOWN_PAGINACAO_FAILURES``."""
    return str(request.param)


@pytest.mark.integration
@pytest.mark.release
class TestReleaseFiltroDataUnica:
    """Date-window filter must work on every tribunal."""

    def test_filtro_data_unica(self, tribunal):
        """cjsg com janela de datas retorna apenas resultados dentro do intervalo."""
        scraper = jus.scraper(tribunal)
        run_filtro_data_unica(scraper)

    def test_paginacao_com_data_unica(self, tribunal_paginacao):
        """Paginação respeita o filtro de data."""
        scraper = jus.scraper(tribunal_paginacao)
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
