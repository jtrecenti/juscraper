"""Filter-propagation contract for TJRO cjsg.

``relator`` and ``classe`` are the canonical kwargs in ``TJROScraper.cjsg``
(refs #129). The legacy ``magistrado`` / ``classe_judicial`` aliases were
removed in 0.6.0 and raise ``TypeError``. The
backend Elasticsearch payload keeps the original field names
(``ds_nome``, ``ds_classe_judicial``) — that is an internal detail of
the JURIS API and not exposed in the public signature.
"""

import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjro.download import BASE_URL, build_cjsg_payload
from tests._helpers import assert_unknown_kwarg_raises, corpo_json_enviado, load_sample


@responses.activate
def test_cjsg_all_filters_land_in_json_body(mocker):
    """Every public filter must reach the POST JSON payload via ``build_cjsg_payload``.

    Public filters are passed in canonical form (``relator``, ``classe``).
    The matcher only checks that the request matches ``build_cjsg_payload``;
    the backend field names (``tipo.raw``, ``ds_nome``, ``ds_classe_judicial``)
    are pinned by the literal ``fields`` dict asserted against the sent body.

    Note: ``TJROScraper.cjsg`` exposes only ``data_julgamento_inicio``/``fim``;
    ``data_publicacao_*`` is not in the public signature, so the publication
    date filter does not enter the matcher.
    """
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjro", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(build_cjsg_payload(
            "dano moral",
            offset=0,
            tipo=["ACÓRDÃO"],
            nr_processo="00000000000000000000",
            relator="FULANO DE TAL",
            orgao_julgador=42,
            orgao_julgador_colegiado=7,
            classe="Apelacao",
            data_julgamento_inicio="2024-01-01",
            data_julgamento_fim="2024-03-31",
            instancia=[2],
            termo_exato=True,
        ))],
    )

    df = jus.scraper("tjro").cjsg(
        "dano moral",
        paginas=1,
        tipo=["ACÓRDÃO"],
        numero_processo="00000000000000000000",
        relator="FULANO DE TAL",
        orgao_julgador=42,
        orgao_julgador_colegiado=7,
        classe="Apelacao",
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
        instancia=[2],
        termo_exato=True,
    )

    assert isinstance(df, pd.DataFrame)
    campos = corpo_json_enviado(responses.calls[0].request)["fields"]
    assert campos == {
        "tipo.raw": ["ACÓRDÃO"],
        "query": "dano moral",
        "nr_processo": "00000000000000000000",
        "ds_nome": "FULANO DE TAL",
        "id_orgao_julgador": "42",
        "id_orgao_julgador_colegiado": "7",
        "ds_classe_judicial": "Apelacao",
        "dtjulgamento_inicio": "2024-01-01",
        "dtjulgamento_fim": "2024-03-31",
        "grau_jurisdicao": [2],
        "termoExato": True,
    }


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJRO` raise ``TypeError`` with
    the field name (refs #84, #93)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjro").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


def test_cjsg_data_publicacao_raises_typeerror():
    """TJRO backend Elasticsearch nao expoe filtro de data de publicacao —
    ``InputCJSGTJRO`` herda apenas :class:`DataJulgamentoMixin`, entao
    ``data_publicacao_*`` deve cair como ``extra_forbidden`` -> ``TypeError``
    em vez de ser silently dropped (refs #186)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjro").cjsg,
        "data_publicacao_inicio",
        "dano moral",
        paginas=1,
    )


def test_cjsg_unknown_kwarg_suggests_close_match():
    """Kwarg com typo ganha sugestao 'voce quis dizer X?' via difflib (refs #93)."""
    with pytest.raises(
        TypeError,
        match=r"'data_juglamento_inicio' \(você quis dizer 'data_julgamento_inicio'\?\)",
    ):
        jus.scraper("tjro").cjsg(
            "dano moral", paginas=1,
            data_juglamento_inicio="2024-01-01",
        )


def test_cjsg_download_unknown_kwarg_raises():
    """``cjsg_download`` rejects unknown kwargs at the lower-level entry point
    too — guards against silent drop when the caller skips :meth:`cjsg` (refs #183)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjro").cjsg_download,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


@responses.activate
def test_cjsg_data_julgamento_aceita_formato_brasileiro(mocker):
    """Datas em ``DD/MM/YYYY`` chegam coercidas em ISO ao backend JURIS.

    Cobre o caminho end-to-end de ``apply_input_pipeline_search`` lendo
    ``BACKEND_DATE_FORMAT='%Y-%m-%d'`` declarado em :class:`InputCJSGTJRO`
    e convertendo via ``coerce_brazilian_date``. Se o schema esquecer de
    declarar o ``BACKEND_DATE_FORMAT``, o backend recebe
    ``data_julgamento_inicio=01/01/2024`` no body em vez de ``2024-01-01``
    e o matcher dispara ``ConnectionError`` (refs #182, #173, #167)."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjro", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(build_cjsg_payload(
            "dano moral",
            offset=0,
            data_julgamento_inicio="2024-01-01",
            data_julgamento_fim="2024-03-31",
        ))],
    )

    df = jus.scraper("tjro").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
    )

    assert isinstance(df, pd.DataFrame)


#: Aliases deprecados que saíram na 0.6.0: os filtros renomeados na 0.3.0, os
#: de ``pesquisa`` e os de datas.
_ALIASES_REMOVIDOS = (
    "nr_processo", "magistrado", "classe_judicial", "query", "termo", "data_inicio", "data_fim",
    "data_julgamento_de", "data_julgamento_ate", "data_publicacao_de", "data_publicacao_ate",
)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize("nome_antigo", _ALIASES_REMOVIDOS)
def test_aliases_removidos_levantam_typeerror(metodo, nome_antigo):
    """O alias que saiu na 0.6.0 chega ao schema e levanta ``TypeError``, em vez de ser ignorado."""
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjro"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJROScraper.{metodo}()",
    )


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
def test_termo_exato_por_posicao_levanta_typeerror(metodo):
    """``termo_exato`` é só nomeado desde a 0.6.0: por posição, ``TypeError`` nativo, sem aviso."""
    posicionais = ("dano moral", 1, *[None] * 7)  # Os 9 parâmetros que continuam posicionais.
    with pytest.raises(TypeError, match="positional argument"):
        getattr(jus.scraper("tjro"), metodo)(*posicionais, True)  # noqa: FBT003 - booleano por posição é o caso testado
