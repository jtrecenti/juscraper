"""Filter-propagation contract for TJRO cjsg.

``relator`` and ``classe`` are the canonical kwargs in ``TJROScraper.cjsg``
(refs #129). The legacy ``magistrado`` / ``classe_judicial`` aliases were
removed in 0.7.0 and raise ``TypeError``. The
backend Elasticsearch payload keeps the original field names
(``ds_nome.raw``, ``ds_classe_judicial.raw``) — that is an internal detail of
the JURIS API and not exposed in the public signature.
"""

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjro.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjro.schemas import InputCJSGTJRO
from tests._helpers import corpo_json_enviado, load_sample
from tests._listas_de_opcoes import buscas_feitas, registrar_listas


@responses.activate
def test_cjsg_all_filters_land_in_json_body(mocker):
    """Every public filter must reach the POST JSON payload via ``build_cjsg_payload``.

    Public filters are passed in canonical form (``relator``, ``classe``).
    The matcher only checks that the request matches ``build_cjsg_payload``;
    the backend field names (``tipo.raw``, ``ds_nome.raw``, ``ds_classe_judicial.raw``)
    are pinned by the literal ``fields`` dict asserted against the sent body.

    Note: ``TJROScraper.cjsg`` exposes only ``data_julgamento_inicio``/``fim``;
    ``data_publicacao_*`` is not in the public signature, so the publication
    date filter does not enter the matcher.
    """
    mocker.patch("time.sleep")
    registrar_listas("tjro")
    filtros = {
        "tipo": ["ACÓRDÃO"],
        "numero_processo": "7003840-67.2024.8.22.0001",
        "relator": "Roberto Gil de Oliveira",
        "orgao_julgador": 12,
        "orgao_julgador_colegiado": 22,
        "classe": "Apelação Cível",
        "data_julgamento_inicio": "2024-01-01",
        "data_julgamento_fim": "2024-03-31",
        "instancia": [2],
        "termo_exato": True,
    }
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjro", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(build_cjsg_payload(
            InputCJSGTJRO.model_validate({"pesquisa": "dano moral", **filtros}),
            offset=0,
        ))],
    )

    df = jus.scraper("tjro").cjsg("dano moral", paginas=1, **filtros)

    assert isinstance(df, pd.DataFrame)
    campos = corpo_json_enviado(buscas_feitas()[0])["fields"]
    assert campos == {
        "tipo.raw": ["ACÓRDÃO"],
        "query": '"dano moral"',
        "nr_processo": "70038406720248220001",
        "ds_nome.raw": "ROBERTO GIL DE OLIVEIRA",
        "id_orgao_julgador": "12",
        "id_orgao_julgador_colegiado": "22",
        "ds_classe_judicial.raw": "APELAÇÃO CÍVEL",
        "dtjulgamento_inicio": "2024-01-01",
        "dtjulgamento_fim": "2024-03-31",
        "grau_jurisdicao": [2],
    }


@pytest.mark.parametrize(
    ("filtro", "campo", "entrada", "esperado"),
    [
        ("classe", "ds_classe_judicial.raw", " apelac\u0327a\u0303o  ci\u0301vel ", "APELAÇÃO CÍVEL"),
        ("relator", "ds_nome.raw", "  roberto   gil de oliveira ", "ROBERTO GIL DE OLIVEIRA"),
    ],
)
def test_cjsg_campo_exato_normaliza_valor(filtro, campo, entrada, esperado):
    """Espaço sobrando, caixa e acento decomposto (NFD) não zeram o campo exato; em branco, não há filtro."""
    payload = build_cjsg_payload(InputCJSGTJRO.model_validate({"pesquisa": "dano moral", filtro: entrada}), offset=0)
    assert payload["fields"][campo] == esperado
    for vazio in ("", "   "):
        inp_vazio = InputCJSGTJRO.model_validate({"pesquisa": "dano moral", filtro: vazio})
        assert campo not in build_cjsg_payload(inp_vazio, offset=0)["fields"]


@pytest.mark.parametrize(
    ("filtro", "campo"),
    [
        ("orgao_julgador", "id_orgao_julgador"),
        ("orgao_julgador_colegiado", "id_orgao_julgador_colegiado"),
    ],
)
def test_cjsg_orgao_julgador_preserva_zero_e_omite_branco(filtro, campo):
    """ID ``0`` (int) vai como ``"0"`` (não é confundido com vazio); string em branco fica fora de ``fields``."""
    inp_zero = InputCJSGTJRO.model_validate({"pesquisa": "dano moral", filtro: 0})
    assert build_cjsg_payload(inp_zero, offset=0)["fields"][campo] == "0"
    for vazio in ("", "   "):
        inp_vazio = InputCJSGTJRO.model_validate({"pesquisa": "dano moral", filtro: vazio})
        assert campo not in build_cjsg_payload(inp_vazio, offset=0)["fields"]


@pytest.mark.parametrize(
    ("pesquisa", "query"),
    [
        ("dano moral", '"dano moral"'),
        ("  dano moral ", '"dano moral"'),
        ('"dano moral"', '"dano moral"'),
        ('dano "moral"', 'dano "moral"'),
        ('"dano moral" e "lucros cessantes"', '"dano moral" e "lucros cessantes"'),
        ("", ""),
        ("   ", "   "),
    ],
)
def test_cjsg_termo_exato_poe_o_termo_entre_aspas(pesquisa, query):
    """O termo vai entre aspas, a busca exata; o campo ``termoExato``, que zera qualquer busca, não vai.

    Em 19/12/2026, "dano moral" em março de 2025: 2.029 ementas sem filtro, 0 com ``termoExato`` e 1.198 com o
    termo entre aspas. A pesquisa que já traz aspas vai como veio.
    """
    campos = build_cjsg_payload(InputCJSGTJRO(pesquisa=pesquisa, termo_exato=True), offset=0)["fields"]
    assert campos["query"] == query
    assert "termoExato" not in campos


def test_cjsg_sem_termo_exato_a_pesquisa_vai_como_veio():
    campos = build_cjsg_payload(InputCJSGTJRO(pesquisa=" dano moral "), offset=0)["fields"]
    assert campos["query"] == " dano moral "
    assert "termoExato" not in campos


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


@responses.activate
def test_cjsg_data_julgamento_aceita_formato_brasileiro(mocker):
    """Datas em ``DD/MM/YYYY`` chegam coercidas em ISO ao backend JURIS.

    Cobre o caminho end-to-end de ``apply_input_pipeline_search`` lendo
    ``BACKEND_DATE_FORMAT='%Y-%m-%d'`` declarado em :class:`InputCJSGTJRO`
    e convertendo via ``coerce_brazilian_date``. Se o schema esquecer de
    declarar o ``BACKEND_DATE_FORMAT``, o backend recebe
    ``data_julgamento_inicio=01/01/2024`` no body em vez de ``2024-01-01``
    e o matcher dispara ``ConnectionError`` (refs #182, #173, #167).
    """
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("tjro", "cjsg/no_results.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(build_cjsg_payload(
            InputCJSGTJRO(
                pesquisa="dano moral", data_julgamento_inicio="2024-01-01", data_julgamento_fim="2024-03-31"
            ),
            offset=0,
        ))],
    )

    df = jus.scraper("tjro").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
    )

    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize("numero", ["sem numero", "-.-"])
def test_cjsg_numero_processo_sem_digito_levanta_validation_error(numero):
    """Sem dígito, o número iria vazio ao portal e a busca traria tudo, sem filtro."""
    with pytest.raises(ValidationError, match="numero_processo"):
        jus.scraper("tjro").cjsg("dano moral", paginas=1, numero_processo=numero)
