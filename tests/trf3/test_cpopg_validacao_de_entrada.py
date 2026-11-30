"""Validação dos argumentos do ``cpopg``/``cposg`` do TRF3 antes de qualquer requisição."""

from __future__ import annotations

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus

CNJ = "50035362120254036342"


@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
@responses.activate
def test_download_pecas_que_nao_e_booleano_levanta_validation_error(metodo: str, tmp_path) -> None:
    """``download_pecas="talvez"`` é recusado pelo schema, sem baixar nada."""
    scraper = jus.scraper("trf3", sleep_time=0)

    with pytest.raises(ValidationError, match="download_pecas"):
        getattr(scraper, metodo)(CNJ, download_pecas="talvez", diretorio=str(tmp_path))

    assert len(responses.calls) == 0


@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
@responses.activate
def test_diretorio_que_nao_e_texto_levanta_validation_error(metodo: str) -> None:
    """``diretorio=123`` é recusado pelo schema, sem baixar nada."""
    scraper = jus.scraper("trf3", sleep_time=0)

    with pytest.raises(ValidationError, match="diretorio"):
        getattr(scraper, metodo)(CNJ, download_pecas=True, diretorio=123)

    assert len(responses.calls) == 0


def test_kwarg_com_erro_de_digitacao_sugere_o_nome_certo() -> None:
    """``download_peca`` (sem o ``s``) vira ``TypeError`` que sugere ``download_pecas``."""
    scraper = jus.scraper("trf3", sleep_time=0)

    with pytest.raises(TypeError, match="você quis dizer 'download_pecas'"):
        scraper.cpopg(CNJ, download_peca=True)
