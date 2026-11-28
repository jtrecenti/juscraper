"""Regression tests for the TJPB cjsg local post-filter on ``data_julgamento``.

The TJPB backend filters ``dt_inicio``/``dt_fim`` on an internal disponibilização
date, not on ``dt_ementa``. The client therefore re-applies the user's window
locally on the parsed ``data_julgamento`` column. Refs #195: that filter must
work even when only one of the two dates is supplied, and must accept any of
the canonical input formats (BR, ISO, ``date``).
"""
from datetime import date

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjpb.download import SEARCH_URL
from tests._helpers import assert_unknown_kwarg_raises, corpo_json_enviado, load_sample
from tests.tjpb._helpers import add_get_classes

# Sample has 10 hits with dt_ementa spanning 2022-2025:
#   2022 → 1 row (20/10/2022)
#   2023 → 3 rows (13/02, 21/11, 15/12)
#   2024 → 2 rows (29/04, 23/08)
#   2025 → 4 rows (14/01, 12/04 ×2, 27/05)
_RESULTS_BODY = load_sample("tjpb", "cjsg/results_normal_page_01.json")


def _stub_endpoints() -> None:
    add_get_classes()
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=_RESULTS_BODY,
        status=200,
        content_type="application/json",
    )


@responses.activate
@pytest.mark.filterwarnings("ignore::UserWarning")
def test_postfilter_only_inicio(mocker):
    """Refs #195: post-filter must run when only ``data_julgamento_inicio`` is set.

    Auto-fill (refs bug TJSP cjpg) preenche ``data_julgamento_fim=hoje`` e
    emite ``UserWarning``; o filtro mark suprime esse warning para focar
    no contrato do post-filter (que continua válido — janela 2024→hoje).
    """
    mocker.patch("time.sleep")
    _stub_endpoints()

    df = jus.scraper("tjpb").cjsg(
        "dano moral", paginas=1, data_julgamento_inicio="01/01/2024"
    )

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 6  # 2 from 2024 + 4 from 2025
    assert df["data_julgamento"].min() >= date(2024, 1, 1)
    # Pre-2024 process must be filtered out:
    assert "0122740-60.2012.8.15.2001" not in df["processo"].values


@responses.activate
@pytest.mark.filterwarnings("ignore::UserWarning")
def test_postfilter_only_fim(mocker):
    """Symmetric case: only ``data_julgamento_fim`` is set.

    Auto-fill preenche ``data_julgamento_inicio=01/01/1990`` e emite
    ``UserWarning``; o filtro mark suprime para focar no post-filter.
    """
    mocker.patch("time.sleep")
    _stub_endpoints()

    df = jus.scraper("tjpb").cjsg(
        "dano moral", paginas=1, data_julgamento_fim="31/12/2023"
    )

    assert len(df) == 4  # 1 from 2022 + 3 from 2023
    assert df["data_julgamento"].max() <= date(2023, 12, 31)
    # 2024+ process must be filtered out:
    assert "0820520-14.2024.8.15.0001" not in df["processo"].values


@responses.activate
def test_postfilter_iso_strings(mocker):
    """Refs #195: ISO ``YYYY-MM-DD`` input must trigger the post-filter.

    Before the fix, the local helper only accepted ``DD/MM/YYYY`` and
    silently skipped the filter for ISO inputs.
    """
    mocker.patch("time.sleep")
    _stub_endpoints()

    df = jus.scraper("tjpb").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2025-12-31",
    )

    assert len(df) == 6
    assert df["data_julgamento"].min() >= date(2024, 1, 1)
    assert df["data_julgamento"].max() <= date(2025, 12, 31)


@responses.activate
def test_postfilter_date_objects(mocker):
    """``datetime.date`` instances must also trigger the post-filter."""
    mocker.patch("time.sleep")
    _stub_endpoints()

    df = jus.scraper("tjpb").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio=date(2024, 1, 1),
        data_julgamento_fim=date(2025, 12, 31),
    )

    assert len(df) == 6


@responses.activate
def test_postfilter_no_dates_is_noop(mocker):
    """Without any date filter, the DataFrame must be returned untouched."""
    mocker.patch("time.sleep")
    _stub_endpoints()

    df = jus.scraper("tjpb").cjsg("dano moral", paginas=1)

    assert len(df) == 10  # all hits from the sample


@responses.activate
@pytest.mark.filterwarnings("ignore::UserWarning")
def test_postfilter_with_generic_alias(mocker):
    """Refs #195: alias generico ``data_inicio`` deve disparar o post-filter.

    O lookup passivo em ``cjsg`` precisa olhar os aliases deprecados
    porque o pipeline so consome esses aliases dentro de ``cjsg_download``.
    Sem esse lookup, o post-filter rodaria com bounds abertos em ambos os
    lados quando o usuario passa um alias.

    Auto-fill (refs bug TJSP cjpg) também emite ``UserWarning`` para
    ``data_julgamento_fim`` autopreenchido — suprimido pelo mark para
    focar no ``DeprecationWarning`` do alias.
    """
    mocker.patch("time.sleep")
    _stub_endpoints()

    with pytest.warns(DeprecationWarning, match="data_inicio"):
        df = jus.scraper("tjpb").cjsg(
            "dano moral", paginas=1, data_inicio="01/01/2024"
        )

    assert len(df) == 6  # 2 from 2024 + 4 from 2025
    assert df["data_julgamento"].min() >= date(2024, 1, 1)


@responses.activate
@pytest.mark.filterwarnings("ignore::UserWarning")
def test_postfilter_with_legacy_alias(mocker):
    """Refs #195: alias antigo ``data_julgamento_de`` deve disparar o post-filter."""
    mocker.patch("time.sleep")
    _stub_endpoints()

    with pytest.warns(DeprecationWarning, match="data_julgamento_de"):
        df = jus.scraper("tjpb").cjsg(
            "dano moral", paginas=1, data_julgamento_de="01/01/2024"
        )

    assert len(df) == 6
    assert df["data_julgamento"].min() >= date(2024, 1, 1)


def test_unknown_kwarg_fails_before_request(mocker):
    """Kwargs desconhecidos devem virar TypeError antes de qualquer HTTP.

    Salvaguarda contra regressoes da ordem ``validate -> download -> postfilter``:
    se alguem mover a validacao para depois do download, o teste quebra
    com ConnectionError em vez de TypeError. Sem ``@responses.activate``
    nem ``_stub_endpoints()`` de proposito.
    """
    mocker.patch("time.sleep")

    assert_unknown_kwarg_raises(
        jus.scraper("tjpb").cjsg,
        "filtro_inexistente",
        "dano moral",
        paginas=1,
    )


@responses.activate
@pytest.mark.filterwarnings("ignore::UserWarning")
def test_postfilter_vale_tambem_no_resultado_da_coleta_parcial(mocker):
    """A página 2 falha: o ``resultado`` do erro passa pelo mesmo pós-filtro do ``cjsg``."""
    mocker.patch("time.sleep")
    add_get_classes()

    def responder(request):
        pagina = corpo_json_enviado(request)["page"]
        return (500, {}, "") if pagina == 2 else (200, {}, _RESULTS_BODY)

    responses.add_callback(responses.POST, SEARCH_URL, callback=responder, content_type="application/json")

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("tjpb").cjsg("dano moral", paginas=[1, 2], data_julgamento_inicio="01/01/2024")

    assert len(erro.value.resultado) == 6  # 2 de 2024 + 4 de 2025, como em test_postfilter_only_inicio
