"""Validação dos argumentos do ``cpopg``/``cposg`` do TRF3 antes de qualquer requisição."""

from __future__ import annotations

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus

CNJ = "50035362120254036342"


@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
@pytest.mark.parametrize(
    ("download_pecas", "diretorio", "campo"),
    [("talvez", None, "download_pecas"), (True, 123, "diretorio")],
    ids=["download_pecas_nao_booleano", "diretorio_nao_texto"],
)
@responses.activate
def test_argumento_das_pecas_de_tipo_errado_levanta_validation_error(
    metodo: str, download_pecas: object, diretorio: object, campo: str, tmp_path
) -> None:
    """``download_pecas="talvez"`` e ``diretorio=123`` são recusados pelo schema, sem baixar nada.

    ``diretorio`` ``None`` aqui quer dizer um diretório válido (``tmp_path``).
    """
    scraper = jus.scraper("trf3", sleep_time=0)
    diretorio = str(tmp_path) if diretorio is None else diretorio

    with pytest.raises(ValidationError, match=campo):
        getattr(scraper, metodo)(CNJ, download_pecas=download_pecas, diretorio=diretorio)

    assert len(responses.calls) == 0


def test_kwarg_com_erro_de_digitacao_sugere_o_nome_certo() -> None:
    """``download_peca`` (sem o ``s``) vira ``TypeError`` que sugere ``download_pecas``."""
    scraper = jus.scraper("trf3", sleep_time=0)

    with pytest.raises(TypeError, match="você quis dizer 'download_pecas'"):
        scraper.cpopg(CNJ, download_peca=True)
