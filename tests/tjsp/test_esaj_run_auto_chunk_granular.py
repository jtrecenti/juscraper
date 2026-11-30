"""Characterization tests for the shared eSAJ ``run_auto_chunk`` helper."""
from unittest.mock import Mock

import pandas as pd
import pytest
from pydantic import ValidationError

from juscraper.courts._esaj.base import run_auto_chunk
from juscraper.courts._esaj.schemas import InputCJPGEsaj, InputCJSGEsajPuro


def test_disabled_auto_chunk_only_removes_control_flag():
    fetch = Mock()
    kwargs = {
        "auto_chunk": False,
        "data_inicio": "01/01/2022",
        "unknown_filter": "preserved",
    }

    result = run_auto_chunk(
        method=fetch,
        method_label="TJSPScraper.cjpg()",
        input_cls=InputCJPGEsaj,
        dedup_key="id_processo",
        pesquisa="dano moral",
        paginas=None,
        kwargs=kwargs,
    )

    assert result is None
    assert kwargs == {
        "data_inicio": "01/01/2022",
        "unknown_filter": "preserved",
    }
    fetch.assert_not_called()


def test_short_window_canonicalizes_dates():
    fetch = Mock()
    kwargs = {
        "auto_chunk": True,
        "data_julgamento_inicio": "2024-01-01",
        "data_julgamento_fim": "2024-01-31",
        "marker": "preserved",
    }

    result = run_auto_chunk(
        method=fetch,
        method_label="TJSPScraper.cjpg()",
        input_cls=InputCJPGEsaj,
        dedup_key="id_processo",
        pesquisa="dano moral",
        paginas=None,
        kwargs=kwargs,
    )

    assert result is None
    assert kwargs == {
        "data_julgamento_inicio": "01/01/2024",
        "data_julgamento_fim": "31/01/2024",
        "marker": "preserved",
    }
    fetch.assert_not_called()


def test_long_window_removes_dates_from_kwargs_and_reinjects_filters():
    fetch = Mock(return_value=pd.DataFrame({"cd_acordao": ["shared"]}))
    kwargs = {
        "data_julgamento_inicio": "01/01/2022",
        "data_julgamento_fim": "31/12/2024",
        "data_publicacao_inicio": "01/03/2023",
        "data_publicacao_fim": "30/06/2023",
        "origem": "R",
    }

    result = run_auto_chunk(
        method=fetch,
        method_label="TJACScraper.cjsg()",
        input_cls=InputCJSGEsajPuro,
        dedup_key="cd_acordao",
        pesquisa="dano moral",
        paginas=None,
        kwargs=kwargs,
    )

    assert kwargs == {"origem": "R"}
    assert fetch.call_count == 3
    assert result is not None
    assert result.to_dict("records") == [{"cd_acordao": "shared"}]
    for call in fetch.call_args_list:
        assert call.kwargs["pesquisa"] == "dano moral"
        assert call.kwargs["paginas"] is None
        assert call.kwargs["auto_chunk"] is False
        assert call.kwargs["data_publicacao_inicio"] == "01/03/2023"
        assert call.kwargs["data_publicacao_fim"] == "30/06/2023"
        assert call.kwargs["origem"] == "R"


def test_empty_search_is_valid_for_cjpg_long_window():
    fetch = Mock(return_value=pd.DataFrame({"id_processo": ["shared"]}))
    kwargs = {
        "data_julgamento_inicio": "01/01/2022",
        "data_julgamento_fim": "31/12/2024",
        "classe": "12728",
    }

    result = run_auto_chunk(
        method=fetch,
        method_label="TJSPScraper.cjpg()",
        input_cls=InputCJPGEsaj,
        dedup_key="id_processo",
        pesquisa="",
        paginas=None,
        kwargs=kwargs,
    )

    assert kwargs == {"classe": "12728"}
    assert fetch.call_count == 3
    assert result is not None
    assert result.to_dict("records") == [{"id_processo": "shared"}]
    assert {call.kwargs["pesquisa"] for call in fetch.call_args_list} == {""}


_ALIASES_REMOVIDOS = (
    "query",
    "termo",
    "data_inicio",
    "data_fim",
    "data_julgamento_de",
    "data_julgamento_ate",
    "data_publicacao_de",
    "data_publicacao_ate",
)
_SCHEMAS = [(InputCJPGEsaj, "id_processo"), (InputCJSGEsajPuro, "cd_acordao")]


@pytest.mark.parametrize("nome_antigo", _ALIASES_REMOVIDOS)
@pytest.mark.parametrize(("input_cls", "dedup_key"), _SCHEMAS)
def test_alias_removido_em_janela_longa_levanta_type_error_antes_do_fetch(input_cls, dedup_key, nome_antigo):
    """Na janela longa, o nome antigo chega à validação prévia do schema e levanta ``TypeError``."""
    fetch = Mock()
    kwargs = {
        nome_antigo: "01/01/2023",
        "data_julgamento_inicio": "01/01/2022",
        "data_julgamento_fim": "31/12/2024",
    }

    with pytest.raises(TypeError, match=rf"got unexpected keyword argument\(s\): '{nome_antigo}'"):
        run_auto_chunk(
            method=fetch,
            method_label="EsajSearchScraper.cjsg()",
            input_cls=input_cls,
            dedup_key=dedup_key,
            pesquisa="dano moral",
            paginas=None,
            kwargs=kwargs,
        )

    fetch.assert_not_called()


@pytest.mark.parametrize("nome_antigo", _ALIASES_REMOVIDOS)
def test_alias_removido_sem_janela_longa_segue_em_kwargs(nome_antigo):
    """Sem janela longa, o nome antigo não abre o auto-chunk e fica em ``kwargs`` para o schema recusar.

    ``data_inicio="01/01/2022"`` e ``data_fim="31/12/2024"`` não são mais lidos
    como ``data_julgamento_*``: não há janela a dividir, e nada é descartado.
    """
    fetch = Mock()
    kwargs = {nome_antigo: "01/01/2022"}

    result = run_auto_chunk(
        method=fetch,
        method_label="TJSPScraper.cjpg()",
        input_cls=InputCJPGEsaj,
        dedup_key="id_processo",
        pesquisa="dano moral",
        paginas=None,
        kwargs=kwargs,
    )

    assert result is None
    assert kwargs[nome_antigo] == "01/01/2022"
    fetch.assert_not_called()


def test_invalid_known_filter_remains_validation_error_before_fetch():
    fetch = Mock()
    kwargs = {
        "data_julgamento_inicio": "01/01/2022",
        "data_julgamento_fim": "31/12/2024",
        "origem": "invalid",
    }

    with pytest.raises(ValidationError) as exc_info:
        run_auto_chunk(
            method=fetch,
            method_label="TJACScraper.cjsg()",
            input_cls=InputCJSGEsajPuro,
            dedup_key="cd_acordao",
            pesquisa="dano moral",
            paginas=None,
            kwargs=kwargs,
        )

    assert {error["type"] for error in exc_info.value.errors()} == {"literal_error"}
    assert kwargs == {"origem": "invalid"}
    fetch.assert_not_called()


def test_only_pure_extra_forbidden_validation_becomes_type_error():
    fetch = Mock()
    kwargs = {
        "data_julgamento_inicio": "01/01/2022",
        "data_julgamento_fim": "31/12/2024",
        "unknown_filter": "invalid",
    }

    with pytest.raises(TypeError, match="unknown_filter"):
        run_auto_chunk(
            method=fetch,
            method_label="TJACScraper.cjsg()",
            input_cls=InputCJSGEsajPuro,
            dedup_key="cd_acordao",
            pesquisa="dano moral",
            paginas=None,
            kwargs=kwargs,
        )

    assert kwargs == {"unknown_filter": "invalid"}
    fetch.assert_not_called()


def test_mixed_extra_and_known_validation_errors_remain_validation_error():
    fetch = Mock()
    kwargs = {
        "data_julgamento_inicio": "01/01/2022",
        "data_julgamento_fim": "31/12/2024",
        "origem": "invalid",
        "unknown_filter": "invalid",
    }

    with pytest.raises(ValidationError) as exc_info:
        run_auto_chunk(
            method=fetch,
            method_label="TJACScraper.cjsg()",
            input_cls=InputCJSGEsajPuro,
            dedup_key="cd_acordao",
            pesquisa="dano moral",
            paginas=None,
            kwargs=kwargs,
        )

    assert {error["type"] for error in exc_info.value.errors()} == {
        "extra_forbidden",
        "literal_error",
    }
    assert kwargs == {
        "origem": "invalid",
        "unknown_filter": "invalid",
    }
    fetch.assert_not_called()
