"""Filters propagation for ``DatajudScraper.listar_processos`` (issue #140).

DataJud has no deprecated aliases (item 7, "Cobertura mínima de aliases
deprecados", of the checklist in ``docs/_dev/novo-raspador.md`` is N/A here): the API is recent and was designed with
the canonical names from day one.

``InputListarProcessosDataJud`` is wired into the client — unknown
kwargs are converted to ``TypeError`` via ``raise_on_extra_kwargs``;
other validation errors (unreadable or inverted dates, mutually-exclusive filters,
out-of-range ``tamanho_pagina``) surface as ``ValidationError``.
"""
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import header_matcher, json_params_matcher

import juscraper as jus
from juscraper.aggregators.datajud.client import DatajudScraper
from juscraper.aggregators.datajud.schemas import InputListarProcessosDataJud
from tests._helpers import assert_unknown_kwarg_raises, load_sample
from tests.fixtures.capture.datajud import build_payload as _payload

BASE = DatajudScraper.BASE_API_URL
API_KEY = DatajudScraper.DEFAULT_API_KEY

CNJ_TJSP_FORMATTED = "1000413-22.2017.8.26.0415"
CNJ_TJSP_CLEAN = "10004132220178260415"


@responses.activate
def test_listar_processos_all_filters_land_in_body(mocker):
    """All filters propagate simultaneously: numero_processo + ano +
    classe + assunto + movimentos_codigo + orgao_julgador + mostrar_movs +
    tamanho_pagina. The matcher confirms the body has the six
    ``must_conditions`` in canonical order plus the dual
    ``dataAjuizamento`` range and ``_source: True``."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        f"{BASE}/api_publica_tjsp/_search",
        body=load_sample("datajud", "listar_processos/single_page.json"),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(_payload(
                numero_processo=CNJ_TJSP_CLEAN,
                ano_ajuizamento=2023,
                classe="436",
                assunto=["1127", "1156"],
                movimentos_codigo=[193],
                orgao_julgador="Vara Civel de Brasilia",
                mostrar_movs=True,
                tamanho_pagina=50,
            )),
            header_matcher(
                {"Authorization": f"APIKey {API_KEY}"}, strict_match=False
            ),
        ],
    )

    df = jus.scraper("datajud").listar_processos(
        tribunal="TJSP",
        numero_processo=CNJ_TJSP_FORMATTED,
        ano_ajuizamento=2023,
        classe="436",
        assunto=["1127", "1156"],
        movimentos_codigo=[193],
        orgao_julgador="Vara Civel de Brasilia",
        mostrar_movs=True,
        tamanho_pagina=50,
        paginas=range(1, 2),
    )

    assert df["numeroProcesso"].tolist() == [CNJ_TJSP_CLEAN]


@responses.activate
def test_listar_processos_cnj_invalido_nao_chama_api():
    """CNJ sem 20 dígitos levanta ``ValidationError`` no schema, sem pedido.

    Antes, o client avisava e devolvia um DataFrame vazio. Sem
    ``responses.add``, um pedido à API sairia como ``ConnectionError``.
    """
    with pytest.raises(ValidationError, match="número de processo inválido"):
        jus.scraper("datajud").listar_processos(numero_processo="123-invalido")

    assert len(responses.calls) == 0


def test_listar_processos_unknown_kwarg_raises():
    """Unknown kwargs raise ``TypeError`` via ``raise_on_extra_kwargs`` —
    ``InputListarProcessosDataJud`` is wired and ``extra="forbid"``
    rejects unknown kwargs before any HTTP request is built."""
    assert_unknown_kwarg_raises(
        jus.scraper("datajud").listar_processos,
        "parametro_inventado",
        tribunal="TJSP",
    )


def test_listar_processos_tamanho_pagina_acima_do_cap():
    """``tamanho_pagina`` acima do cap documentado da API (10000) e
    rejeitado pelo schema antes da requisicao."""
    with pytest.raises(ValidationError):
        jus.scraper("datajud").listar_processos(
            tribunal="TJSP", tamanho_pagina=20000
        )


def test_listar_processos_tamanho_pagina_abaixo_do_minimo():
    """``tamanho_pagina`` abaixo do minimo documentado da API (10) e
    rejeitado pelo schema. Cobre os tres regimes: zero, negativo e o
    intervalo (1..9) deixado de fora pela doc oficial."""
    for valor in (0, -100, 5):
        with pytest.raises(ValidationError):
            jus.scraper("datajud").listar_processos(
                tribunal="TJSP", tamanho_pagina=valor
            )


# =============================================================================
# Filtros novos da issue #49: data_ajuizamento_*, tipos_movimentacao,
# movimentos_codigo, orgao_julgador, query (override).
# =============================================================================


@responses.activate
def test_data_ajuizamento_range_propaga(mocker):
    """Filtro ``data_ajuizamento_inicio/fim`` propaga como ``bool.should``
    com 2 ``range`` (ISO + compacto, mesmo padrao da issue #51 para
    ``ano_ajuizamento``)."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        f"{BASE}/api_publica_tjsp/_search",
        body=load_sample("datajud", "listar_processos/single_page.json"),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(_payload(
                data_ajuizamento_inicio="2024-01-15",
                data_ajuizamento_fim="2024-03-31",
                tamanho_pagina=10,
            )),
        ],
    )
    df = jus.scraper("datajud").listar_processos(
        tribunal="TJSP",
        data_ajuizamento_inicio="2024-01-15",
        data_ajuizamento_fim="2024-03-31",
        tamanho_pagina=10,
        paginas=range(1, 2),
    )
    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_tipos_movimentacao_resolve_para_codigos(mocker):
    """``tipos_movimentacao=['decisao']`` vira lista de codigos TPU
    no body Elasticsearch via ``TIPOS_MOVIMENTACAO``."""
    from juscraper.aggregators.datajud.mappings import TIPOS_MOVIMENTACAO
    mocker.patch("time.sleep")
    codigos_esperados = TIPOS_MOVIMENTACAO["decisao"]
    responses.add(
        responses.POST,
        f"{BASE}/api_publica_tjsp/_search",
        body=load_sample("datajud", "listar_processos/single_page.json"),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(_payload(
                movimentos_codigo=codigos_esperados,
                tamanho_pagina=10,
            )),
        ],
    )
    df = jus.scraper("datajud").listar_processos(
        tribunal="TJSP",
        tipos_movimentacao=["decisao"],
        tamanho_pagina=10,
        paginas=range(1, 2),
    )
    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_tipos_movimentacao_e_movimentos_codigo_concatenam(mocker):
    """Passar ``tipos_movimentacao`` + ``movimentos_codigo`` -> uniao no
    ``terms``. Dedup mantem ordem (categoria primeiro, codigos extras depois)."""
    from juscraper.aggregators.datajud.mappings import TIPOS_MOVIMENTACAO
    mocker.patch("time.sleep")
    codigos_decisao = TIPOS_MOVIMENTACAO["decisao"]
    extras = [99999]
    codigos_esperados = list(dict.fromkeys(codigos_decisao + extras))
    responses.add(
        responses.POST,
        f"{BASE}/api_publica_tjsp/_search",
        body=load_sample("datajud", "listar_processos/single_page.json"),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(_payload(
                movimentos_codigo=codigos_esperados,
                tamanho_pagina=10,
            )),
        ],
    )
    df = jus.scraper("datajud").listar_processos(
        tribunal="TJSP",
        tipos_movimentacao=["decisao"],
        movimentos_codigo=extras,
        tamanho_pagina=10,
        paginas=range(1, 2),
    )
    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_query_override_propaga(mocker):
    """``query`` (dict) vira a chave ``query`` do payload Elasticsearch
    literalmente, sem wrapping. Outros campos do payload (size/sort/source)
    continuam controlados pela biblioteca."""
    mocker.patch("time.sleep")
    custom_query = {
        "bool": {
            "must_not": [{"exists": {"field": "orgaoJulgador.nome"}}],
            "should": [{"match": {"classe.nome": "tutela"}}],
            "minimum_should_match": 1,
        }
    }
    expected_body = {
        "query": custom_query,
        "size": 10,
        "track_total_hits": True,
        "sort": [{"id.keyword": "asc"}],
        "_source": {"excludes": ["movimentacoes", "movimentos"]},
    }
    responses.add(
        responses.POST,
        f"{BASE}/api_publica_tjsp/_search",
        body=load_sample("datajud", "listar_processos/single_page.json"),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(expected_body)],
    )
    df = jus.scraper("datajud").listar_processos(
        tribunal="TJSP",
        query=custom_query,
        tamanho_pagina=10,
        paginas=range(1, 2),
    )
    assert isinstance(df, pd.DataFrame)


# -----------------------------------------------------------------------------
# Validacoes pydantic (sem rede — falha antes do builder).
# -----------------------------------------------------------------------------


def test_data_e_ano_ajuizamento_excluem():
    with pytest.raises(ValidationError, match="mutuamente exclusivos"):
        jus.scraper("datajud").listar_processos(
            tribunal="TJSP",
            ano_ajuizamento=2023,
            data_ajuizamento_inicio="2023-01-01",
        )


@responses.activate
@pytest.mark.parametrize(
    "inicio, fim",
    [
        ("15/01/2024", "31/03/2024"),
        ("15-01-2024", "2024/03/31"),
        (date(2024, 1, 15), datetime(2024, 3, 31, 18, 30, tzinfo=timezone.utc)),
    ],
)
def test_data_ajuizamento_aceita_os_formatos_da_biblioteca(mocker, inicio, fim):
    """``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA/MM/DD``, ``date`` e ``datetime`` chegam ao body em ISO."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        f"{BASE}/api_publica_tjsp/_search",
        body=load_sample("datajud", "listar_processos/single_page.json"),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(_payload(
                data_ajuizamento_inicio="2024-01-15",
                data_ajuizamento_fim="2024-03-31",
                tamanho_pagina=10,
            )),
        ],
    )
    df = jus.scraper("datajud").listar_processos(
        tribunal="TJSP",
        data_ajuizamento_inicio=inicio,
        data_ajuizamento_fim=fim,
        tamanho_pagina=10,
        paginas=1,
    )
    assert isinstance(df, pd.DataFrame)


@responses.activate
@pytest.mark.parametrize("campo", ["data_ajuizamento_inicio", "data_ajuizamento_fim"])
@pytest.mark.parametrize(
    "valor",
    # ``20240115`` e ``2024-W03-1`` passavam por ``date.fromisoformat`` e iam ao backend como vieram.
    ["2023-13-01", "2023", "abacate", "", "20240115", "2024-W03-1"],
)
def test_data_ajuizamento_ilegivel_levanta_antes_da_requisicao(campo, valor):
    """Limite ilegível, mesmo informado sozinho, levanta ``ValueError`` com os formatos aceitos.

    É ``ValidationError`` (subclasse de ``ValueError``), como antes; sem
    ``responses.add``, uma requisição falharia com ``ConnectionError``.
    """
    with pytest.raises(ValidationError, match=r"inválida.*DD/MM/AAAA") as excinfo:
        jus.scraper("datajud").listar_processos(tribunal="TJSP", **{campo: valor})
    assert isinstance(excinfo.value, ValueError)
    assert campo in str(excinfo.value)
    assert len(responses.calls) == 0


def test_kwarg_desconhecido_vence_a_data_ilegivel():
    """O nome desconhecido sai como ``TypeError`` mesmo com uma data ilegível ao lado."""
    with pytest.raises(TypeError, match="foo"):
        jus.scraper("datajud").listar_processos(tribunal="TJSP", data_ajuizamento_inicio="abacate", foo=1)


def test_data_ajuizamento_range_invertido():
    with pytest.raises(ValidationError, match=r"'data_ajuizamento_inicio' \(2024-12-31\) é posterior"):
        jus.scraper("datajud").listar_processos(
            tribunal="TJSP",
            data_ajuizamento_inicio="31/12/2024",
            data_ajuizamento_fim="2024-01-01",
        )


def test_tipo_movimentacao_desconhecido_sugere_os_parecidos():
    with pytest.raises(ValidationError) as excinfo:
        jus.scraper("datajud").listar_processos(
            tribunal="TJSP",
            tipos_movimentacao=["decisao", "sentensa"],
        )
    msg = str(excinfo.value)
    assert "tipos_movimentacao 'sentensa' não está nas categorias mapeadas" in msg
    # A mensagem sugere o nome parecido e aponta movimentos_codigo para o que não está mapeado.
    assert "['sentenca']" in msg
    assert "movimentos_codigo" in msg


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("Decisão", ["decisao"]),
        ("transito julgado", ["transito_julgado"]),
        (["SENTENÇA", "tutela"], ["sentenca", "tutela"]),
    ],
)
def test_tipo_movimentacao_aceita_nome_solto_sem_acento_nem_caixa(valor, esperado):
    assert InputListarProcessosDataJud(tribunal="TJSP", tipos_movimentacao=valor).tipos_movimentacao == esperado


@pytest.mark.parametrize(
    "kwarg_extra,valor",
    [
        ("numero_processo", "10004132220178260415"),
        ("ano_ajuizamento", 2023),
        ("classe", "436"),
        ("assunto", ["1127"]),
        ("data_ajuizamento_inicio", "2024-01-01"),
        ("data_ajuizamento_fim", "2024-03-31"),
        ("tipos_movimentacao", ["decisao"]),
        ("movimentos_codigo", [193]),
        ("orgao_julgador", "Vara X"),
    ],
)
def test_query_exclusivo_com_filtros_amigaveis(kwarg_extra, valor):
    with pytest.raises(ValidationError, match="mutuamente exclusivo"):
        jus.scraper("datajud").listar_processos(
            tribunal="TJSP",
            query={"match_all": {}},
            **{kwarg_extra: valor},
        )


def test_query_exige_tribunal():
    with pytest.raises(ValidationError, match="exige 'tribunal'"):
        jus.scraper("datajud").listar_processos(
            query={"match_all": {}},
        )


def test_query_dict_vazio_rejeitado():
    with pytest.raises(ValidationError, match="nao-vazio"):
        jus.scraper("datajud").listar_processos(
            tribunal="TJSP",
            query={},
        )


# =============================================================================
# Coercao bidirecional int<->str em ``assunto`` e ``movimentos_codigo``
# (issue #217). Codigos CNJ TPU sao inteiros por natureza; o backend
# Elasticsearch coage int -> str em campos keyword transparentemente. O
# schema aceita ambos no input e normaliza antes do payload, restaurando
# o comportamento que existia antes do wiring pydantic.
# =============================================================================


@responses.activate
def test_assunto_aceita_int(mocker):
    """``assunto=[12503]`` (int) deve produzir o mesmo body que
    ``assunto=["12503"]`` — o validator coage int -> str antes do builder.
    Restaura o caso do notebook ``docs/notebooks/datajud.ipynb``."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        f"{BASE}/api_publica_tjmg/_search",
        body=load_sample("datajud", "listar_processos/single_page.json"),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(_payload(
                assunto=["12503"],
                tamanho_pagina=10,
            )),
        ],
    )
    df = jus.scraper("datajud").listar_processos(
        tribunal="TJMG",
        assunto=[12503],
        tamanho_pagina=10,
        paginas=range(1, 2),
    )
    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_assunto_aceita_mix_int_str(mocker):
    """``assunto=[12503, "12504"]`` -> ``["12503", "12504"]`` no body."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        f"{BASE}/api_publica_tjmg/_search",
        body=load_sample("datajud", "listar_processos/single_page.json"),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(_payload(
                assunto=["12503", "12504"],
                tamanho_pagina=10,
            )),
        ],
    )
    df = jus.scraper("datajud").listar_processos(
        tribunal="TJMG",
        assunto=[12503, "12504"],
        tamanho_pagina=10,
        paginas=range(1, 2),
    )
    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_movimentos_codigo_aceita_str(mocker):
    """``movimentos_codigo=["246"]`` (str) deve produzir o mesmo body que
    ``[246]`` — simetrico a ``assunto``, normaliza str -> int antes do
    builder. Cobre o caso de codigos TPU vindos de planilha/CSV."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        f"{BASE}/api_publica_tjsp/_search",
        body=load_sample("datajud", "listar_processos/single_page.json"),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(_payload(
                movimentos_codigo=[246],
                tamanho_pagina=10,
            )),
        ],
    )
    df = jus.scraper("datajud").listar_processos(
        tribunal="TJSP",
        movimentos_codigo=["246"],
        tamanho_pagina=10,
        paginas=range(1, 2),
    )
    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_movimentos_codigo_aceita_mix_int_str(mocker):
    """``movimentos_codigo=[246, "247"]`` -> ``[246, 247]`` no body."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        f"{BASE}/api_publica_tjsp/_search",
        body=load_sample("datajud", "listar_processos/single_page.json"),
        status=200,
        content_type="application/json",
        match=[
            json_params_matcher(_payload(
                movimentos_codigo=[246, 247],
                tamanho_pagina=10,
            )),
        ],
    )
    df = jus.scraper("datajud").listar_processos(
        tribunal="TJSP",
        movimentos_codigo=[246, "247"],
        tamanho_pagina=10,
        paginas=range(1, 2),
    )
    assert isinstance(df, pd.DataFrame)


def test_movimentos_codigo_str_nao_numerica_rejeita():
    """Strings nao-conversiveis em ``movimentos_codigo`` levantam
    ``ValidationError`` com mensagem mencionando o nome do campo."""
    with pytest.raises(ValidationError, match="movimentos_codigo"):
        jus.scraper("datajud").listar_processos(
            tribunal="TJSP",
            movimentos_codigo=["abc"],
        )


@responses.activate
@pytest.mark.parametrize("valor", [True, False, np.True_])
def test_movimentos_codigo_bool_rejeita_sem_pedido(valor):
    """``bool`` não é código TPU: antes, ``[True]`` virava o código ``1`` pelo ``int(x)``."""
    with pytest.raises(ValidationError, match="nao bool"):
        jus.scraper("datajud").listar_processos(tribunal="TJSP", movimentos_codigo=[valor])
    assert len(responses.calls) == 0
