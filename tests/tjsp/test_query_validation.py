"""Tests for query length validation in TJSP CJPG and CJSG downloads.

The TJSP search forms have a maxlength="120" attribute on the free-text
search field. Queries exceeding this limit cause platform errors, so we
validate early and raise QueryTooLongError.
"""
import pytest
import responses

import juscraper as jus
from juscraper.courts.tjsp.exceptions import QueryTooLongError, validate_pesquisa_length
from tests._helpers import assert_unknown_kwarg_raises


class TestCJPGQueryValidation:
    """The public scraper entry point (``TJSPScraper.cjpg_download``) is the
    single validation boundary; the internal ``cjpg_download`` helper trusts
    its input (see :mod:`juscraper.courts._esaj.cjpg_download`)."""

    def test_scraper_rejects_long_query(self, tmp_path):
        scraper = jus.scraper("tjsp", download_path=str(tmp_path))
        with pytest.raises(QueryTooLongError):
            scraper.cjpg_download(pesquisa="a" * 121, paginas=1)


class TestCJSGQueryValidation:
    def test_query_too_long_raises_error(self):
        long_query = "a" * 121
        with pytest.raises(QueryTooLongError):
            validate_pesquisa_length(long_query, endpoint="CJSG")

    def test_query_at_limit_passes_validation(self):
        validate_pesquisa_length("a" * 120, endpoint="CJSG")

    def test_short_query_passes_validation(self):
        validate_pesquisa_length("direito do consumidor", endpoint="CJSG")


class TestQueryValidationBoundary:
    def test_boundary_120_passes(self):
        validate_pesquisa_length("x" * 120, endpoint="CJPG")
        validate_pesquisa_length("x" * 120, endpoint="CJSG")

    def test_boundary_121_fails(self):
        with pytest.raises(QueryTooLongError):
            validate_pesquisa_length("x" * 121, endpoint="CJPG")
        with pytest.raises(QueryTooLongError):
            validate_pesquisa_length("x" * 121, endpoint="CJSG")

    def test_error_message_contains_length(self):
        with pytest.raises(QueryTooLongError, match="150 caracteres"):
            validate_pesquisa_length("a" * 150, endpoint="CJPG")

    def test_error_message_contains_limit(self):
        with pytest.raises(QueryTooLongError, match="120 caracteres"):
            validate_pesquisa_length("a" * 200, endpoint="CJSG")

    def test_query_too_long_is_value_error(self):
        assert issubclass(QueryTooLongError, ValueError)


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
_JANELA_LONGA = {"data_julgamento_inicio": "01/01/2022", "data_julgamento_fim": "31/12/2024"}
_CAMINHOS = [
    (metodo, rotulo, extras)
    for endpoint in ("cjsg", "cjpg")
    for metodo, rotulo, extras in (
        (endpoint, f"{endpoint}()", {"paginas": 1}),
        (endpoint, f"{endpoint}(count_only=True)", {"count_only": True}),
        (endpoint, f"{endpoint}()", _JANELA_LONGA),
        (f"{endpoint}_download", f"{endpoint}_download()", {"paginas": 1}),
    )
]


@pytest.mark.parametrize("nome_antigo", _ALIASES_REMOVIDOS)
@pytest.mark.parametrize(
    "caminho",
    _CAMINHOS,
    ids=[f"{rotulo}-{'janela_longa' if extras is _JANELA_LONGA else 'curta'}" for _, rotulo, extras in _CAMINHOS],
)
@responses.activate  # sem stub: uma requisição falharia com ConnectionError, não TypeError
def test_aliases_removidos_levantam_typeerror(tmp_path, nome_antigo, caminho):
    """Os aliases deprecados saíram na 0.6.0: o nome antigo chega ao schema e levanta ``TypeError``.

    Sem ``pesquisa`` (o TJSP aceita busca aberta), ``query``/``termo`` com um
    termo acima de 120 caracteres também é ``TypeError``, e não
    ``QueryTooLongError``: o nome antigo não é mais lido como ``pesquisa``.
    """
    metodo, rotulo, extras = caminho
    valor = "a" * 121 if nome_antigo in ("query", "termo") else "01/01/2024"
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjsp", download_path=str(tmp_path)), metodo),
        nome_antigo,
        valor=valor,
        rotulo=f"TJSPScraper.{rotulo}",
        **extras,
    )
