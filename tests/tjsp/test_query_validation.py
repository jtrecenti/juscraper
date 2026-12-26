"""Tests for query length validation in TJSP CJPG and CJSG downloads.

The TJSP search forms have a maxlength="120" attribute on the free-text
search field. Queries exceeding this limit cause platform errors, so we
validate early and raise QueryTooLongError.
"""
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts.tjsp.exceptions import QueryTooLongError, validate_pesquisa_length
from juscraper.courts.tjsp.schemas import InputCJPGTJSP, InputCJSGTJSP
from tests._helpers import ALIASES_REMOVIDOS, assert_unknown_kwarg_raises, datas_da_fonte


class TestCJPGQueryValidation:
    """The public entry point is the single validation boundary.

    The public scraper entry point is ``TJSPScraper.cjpg_download``; the internal ``cjpg_download`` helper trusts
    its input (see :mod:`juscraper.courts._esaj.cjpg_download`).
    """

    def test_scraper_rejects_long_query(self, tmp_path):
        scraper = jus.scraper("tjsp", download_path=str(tmp_path))
        with pytest.raises(QueryTooLongError):
            scraper.cjpg_download(pesquisa="a" * 121, paginas=1)


_SCHEMAS = pytest.mark.parametrize("schema", [InputCJSGTJSP, InputCJPGTJSP], ids=["cjsg", "cjpg"])


class TestLimiteNoSchema:
    """O limite fica no schema; montar o modelo levanta a exceção pública, sem o embrulho do pydantic."""

    @pytest.mark.parametrize(
        ("schema", "endpoint"), [(InputCJSGTJSP, "CJSG"), (InputCJPGTJSP, "CJPG")], ids=["cjsg", "cjpg"]
    )
    def test_schema_recusa_acima_de_120(self, schema, endpoint):
        with pytest.raises(QueryTooLongError, match=rf"do {endpoint} do TJSP.*recebido: 121 caracteres") as erro:
            schema(pesquisa="a" * 121)
        assert isinstance(erro.value.__cause__, ValidationError)

    @_SCHEMAS
    def test_schema_aceita_120(self, schema):
        assert schema(pesquisa="a" * 120).pesquisa == "a" * 120

    @_SCHEMAS
    def test_limite_vem_antes_do_kwarg_desconhecido(self, schema):
        with pytest.raises(QueryTooLongError):
            schema(pesquisa="a" * 121, filtro_inexistente=1)

    @_SCHEMAS
    def test_model_validate_traz_o_erro_dentro_do_validation_error(self, schema):
        with pytest.raises(ValidationError) as erro:
            schema.model_validate({"pesquisa": "a" * 121})
        assert isinstance(erro.value.errors()[0]["ctx"]["error"], QueryTooLongError)

    def test_cjsg_download_recusa_sem_requisicao(self, tmp_path):
        scraper = jus.scraper("tjsp", download_path=str(tmp_path))
        with responses.RequestsMock(assert_all_requests_are_fired=False) as mock_http:
            with pytest.raises(QueryTooLongError, match="do CJSG do TJSP"):
                scraper.cjsg_download(pesquisa="a" * 121, paginas=1)
            assert len(mock_http.calls) == 0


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


_JANELA_LONGA = {"data_julgamento_inicio": "01/01/2022", "data_julgamento_fim": "31/12/2024"}
_CAMINHOS = [
    (metodo, rotulo, extras)
    for endpoint in ("cjsg", "cjpg")
    for metodo, rotulo, extras in (
        (endpoint, f"{endpoint}()", {"paginas": 1}),
        (endpoint, f"{endpoint}(count_only=True)", {"count_only": True}),
        (endpoint, f"{endpoint}()", datas_da_fonte(endpoint, "esaj", _JANELA_LONGA)),
        (f"{endpoint}_download", f"{endpoint}_download()", {"paginas": 1}),
    )
]


@pytest.mark.parametrize(
    "caminho",
    _CAMINHOS,
    ids=[f"{rotulo}-{'janela_longa' if len(extras) == 2 else 'curta'}" for _, rotulo, extras in _CAMINHOS],
)
@responses.activate  # sem stub: uma requisição falharia com ConnectionError, não TypeError
def test_aliases_removidos_levantam_typeerror(caminho):
    """Os aliases deprecados saíram na 0.7.0: os nomes antigos chegam ao schema e levantam ``TypeError``.

    Sem ``pesquisa`` (o TJSP aceita busca aberta), ``query``/``termo`` com um
    termo acima de 120 caracteres também é ``TypeError``, e não
    ``QueryTooLongError``: o nome antigo não é mais lido como ``pesquisa``.
    Os nomes de data recebem o mesmo valor; como nenhum chega a ser lido, o
    formato não importa.
    """
    metodo, rotulo, extras = caminho
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjsp"), metodo),
        ALIASES_REMOVIDOS,
        valor="a" * 121,
        rotulo=f"TJSPScraper.{rotulo}",
        **extras,
    )
