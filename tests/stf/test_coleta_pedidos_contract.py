"""O que a busca do STF manda ao portal e o que a coleta confere, além dos contratos de ``test_collection_contract``.

A fonte simulada (:class:`tests.stf._collection_helpers.Source`) responde a
partir de ``collection/limites.json``; os corpos esperados são escritos à mão.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BuscaRecusadaError, ColetaParcialError
from juscraper.core.waf import USER_AGENT
from juscraper.courts.stf._coleta import _bound
from juscraper.courts.stf._tls import _STFTLSAdapter
from juscraper.courts.stf.client import PAGINA_BUSCA
from juscraper.courts.stf.download import BASE_URL
from juscraper.utils.pagination import Retomada
from tests._helpers import SEM_TZSET, fuso_local, load_sample, relogio_do_intervalo
from tests.stf._collection_helpers import Source, make_rows


@pytest.fixture
def stf():
    return jus.scraper("stf", waf_token="token-de-teste", sleep_time=0)


@pytest.fixture
def teto_de_dois(monkeypatch):
    """A API entrega só 2 registros por busca: 3 documentos já partem a coleta em janelas."""
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)


def _limites() -> Any:
    return json.loads(load_sample("stf", "collection/limites.json"))


def _e_residual(corpo: dict) -> bool:
    return bool(corpo["query"]["function_score"]["query"]["bool"].get("must_not"))


def _filtros_de_data(corpo: dict) -> list:
    return [f for f in corpo["query"]["function_score"]["query"]["bool"].get("filter", []) if "range" in f]


def _origem(corpo: dict) -> Any:
    return corpo["query"]["function_score"]["functions"][0]["exp"]["julgamento_data"]["origin"]


@responses.activate
@pytest.mark.usefixtures("teto_de_dois")
def test_pedido_de_limites_pede_minimo_maximo_e_residual_do_eixo(stf):
    """A agregação dos limites pede o menor e o maior dia e a contagem sem data no eixo, filtrada pela base e classe."""
    source = Source(make_rows(3, start="2020-01-01", days=3, base="decisoes")).install()

    stf.listar_decisoes(base="decisoes", classe="Rcl")

    descoberta = next(corpo for corpo in source.payloads if "collection_bounds" in corpo["aggs"])
    assert descoberta["aggs"] == {
        "collection_bounds": {
            "filter": {
                "bool": {
                    "must": [
                        {"term": {"base": "decisoes"}},
                        {"terms": {"processo_classe_processual_unificada_classe_sigla.keyword": ["Rcl"]}},
                    ],
                    "should": [],
                }
            },
            "aggs": {
                "lower": {"min": {"field": "julgamento_data", "format": "yyyy-MM-dd"}},
                "upper": {"max": {"field": "julgamento_data", "format": "yyyy-MM-dd"}},
                "missing": {"missing": {"field": "julgamento_data"}},
            },
        }
    }


@SEM_TZSET
def test_limite_da_agregacao_sem_o_texto_le_o_instante_em_utc(monkeypatch):
    """Sem ``value_as_string``, o limite sai do instante em milissegundos, lido em UTC.

    Os limites do sample são meia-noite UTC: lidos no fuso da máquina, em Brasília (UTC-3), cairiam na véspera.
    """
    limites = _limites()["result"]["aggregations"]["collection_bounds"]

    with fuso_local(monkeypatch, "America/Sao_Paulo"):
        lidos = [_bound(limites["upper"]), *(_bound({"value": limites[lado]["value"]}) for lado in ("upper", "lower"))]

    assert lidos == [date(2026, 11, 24), date(2026, 11, 24), date(2019, 4, 12)]


@responses.activate
@pytest.mark.usefixtures("teto_de_dois")
def test_residual_sem_data_no_limite_exato_nao_e_recusado(stf):
    """O residual sem data com exatamente o teto de registros ainda cabe numa janela."""
    linhas = make_rows(3, start="2020-01-01", days=1)
    linhas[1]["julgamento_data"] = linhas[2]["julgamento_data"] = None
    Source(linhas).install()

    df = stf.listar_decisoes()

    assert sorted(df["id"]) == ["doc-0", "doc-1", "doc-2"]


@responses.activate
@pytest.mark.usefixtures("teto_de_dois")
def test_janelas_que_nao_somam_o_total_da_busca_levantam(stf):
    """O documento que sai das janelas sem sair da busca deixa a soma menor que o total, e a coleta não fecha."""
    source = Source(make_rows(3, start="2020-01-01", days=3)).install()

    def tirar_das_janelas(corpo: dict) -> None:
        if _filtros_de_data(corpo):  # já nas janelas, o documento muda de data para fora delas
            source.rows[0] = dict(source.rows[0], julgamento_data="2099-01-01")

    source.before = tirar_das_janelas

    with pytest.raises(ValueError, match="Contagem STF mudou durante a coleta das janelas"):
        stf.listar_decisoes()


@responses.activate
@pytest.mark.usefixtures("teto_de_dois")
def test_coleta_partida_e_concluida_com_retomada_reabre_sem_pedido(stf, tmp_path):
    """A busca partida em janelas fica concluída na pasta: a mesma chamada lê a pasta sem pedir nada."""
    source = Source(make_rows(3, start="2020-01-01", days=3)).install()
    primeira = stf.listar_decisoes(retomada=tmp_path)
    pedidos = len(source.payloads)

    segunda = stf.listar_decisoes(retomada=tmp_path)

    assert len(source.payloads) == pedidos
    assert sorted(segunda["id"]) == sorted(primeira["id"]) == ["doc-0", "doc-1", "doc-2"]


@responses.activate
@pytest.mark.usefixtures("teto_de_dois")
def test_coleta_partida_interrompida_retoma_e_depois_reabre_sem_pedido(stf, tmp_path):
    """Retomada a coleta partida que caiu numa janela filha, a pasta fica concluída: a terceira chamada não pede."""
    linhas = make_rows(3, start="2020-01-01", days=3)
    linhas[2]["julgamento_data"] = None
    source = Source(linhas).install()

    def cair_no_residual(corpo: dict) -> None:
        if corpo["size"] and _e_residual(corpo):
            raise ConnectionError("queda simulada no residual sem data")

    source.before = cair_no_residual
    with pytest.raises(ColetaParcialError) as erro:
        stf.listar_decisoes(retomada=tmp_path, tamanho_pagina=1)
    assert isinstance(erro.value.__cause__, ConnectionError)
    source.before = None
    antes = len(source.payloads)
    retomada = stf.listar_decisoes(retomada=tmp_path, tamanho_pagina=1)
    pedidos = len(source.payloads)

    # A janela datada, já concluída, não é pedida de novo: a retomada só pede o residual sem data.
    assert [_e_residual(corpo) for corpo in source.payloads[antes:] if corpo["size"]] == [True]
    assert not any(_filtros_de_data(corpo) for corpo in source.payloads[antes:])

    reaberta = stf.listar_decisoes(retomada=tmp_path, tamanho_pagina=1)

    assert len(source.payloads) == pedidos
    assert sorted(reaberta["id"]) == sorted(retomada["id"]) == ["doc-0", "doc-1", "doc-2"]


@responses.activate
def test_coleta_integral_fixa_o_instante_do_score_em_utc_e_paginas_explicitas_nao(stf):
    """Na coleta integral, todo pedido leva o mesmo instante UTC; com páginas explícitas, o do portal."""
    source = Source(make_rows(4)).install()
    stf.listar_decisoes(tamanho_pagina=2)
    origens = {_origem(corpo) for corpo in source.payloads}

    assert len(source.payloads) == 2
    assert len(origens) == 1
    origem = origens.pop()
    assert origem.endswith("+00:00")
    assert abs((datetime.fromisoformat(origem) - datetime.now().astimezone()).total_seconds()) < 600

    source.payloads.clear()
    stf.listar_decisoes(paginas=[1], tamanho_pagina=2)
    assert {_origem(corpo) for corpo in source.payloads} == {"now"}


@pytest.mark.parametrize(("documentos", "pedidos"), [(0, 1), (2, 1), (5, 3)])
@responses.activate
def test_coleta_pede_so_as_paginas(stf, documentos, pedidos):
    """O total sai da resposta das páginas: nenhum pedido só de contagem, nem antes nem depois delas."""
    source = Source(make_rows(documentos)).install()

    assert len(stf.listar_decisoes(tamanho_pagina=2)) == documentos

    assert len(source.payloads) == pedidos
    assert all(corpo["size"] for corpo in source.payloads)


@responses.activate
def test_coleta_interrompida_depois_da_ultima_pagina_so_conta(stf, tmp_path, monkeypatch):
    """Com todas as páginas na pasta e a janela por concluir, a retomada confere o total numa contagem."""
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 4)
    source = Source(make_rows(4)).install()

    def cair(*_args):
        raise ConnectionError("queda simulada antes de concluir")

    with monkeypatch.context() as patch:
        patch.setattr(Retomada, "concluir", cair)
        with pytest.raises(ColetaParcialError):
            stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)
    source.payloads.clear()

    assert len(stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)) == 4
    assert [corpo["size"] for corpo in source.payloads] == [0]


@responses.activate
def test_buscas_da_coleta_esperam_o_sleep_time_entre_si(mocker):
    pausas = relogio_do_intervalo(mocker)
    source = Source(make_rows(4)).install()

    jus.scraper("stf", waf_token="token-de-teste", sleep_time=3).listar_decisoes(tamanho_pagina=2)

    assert len(source.payloads) == 2
    assert pausas == [3]


@responses.activate
def test_pedido_vai_com_os_cabecalhos_do_navegador_e_o_tls_do_portal(stf):
    Source(make_rows(1)).install()

    stf.listar_decisoes()

    cabecalhos = responses.calls[0].request.headers
    assert cabecalhos["User-Agent"] == USER_AGENT
    assert cabecalhos["Accept"] == "application/json, text/plain, */*"
    assert cabecalhos["Origin"] == "https://jurisprudencia.stf.jus.br"
    assert cabecalhos["Referer"] == PAGINA_BUSCA
    assert isinstance(stf.session.get_adapter(BASE_URL), _STFTLSAdapter)


@responses.activate
def test_recusa_da_api_numa_pagina_diz_a_pagina_e_o_endereco(stf):
    """O 403 de limite na página pedida leva a página e o endereço no erro."""
    responses.add(
        responses.POST,
        BASE_URL,
        body=load_sample("stf", "listar_decisoes/recusa_limite_por_consulta.json"),
        status=403,
        content_type="application/json",
    )

    with pytest.raises(BuscaRecusadaError) as erro:
        stf.listar_decisoes("pejotização", paginas=1)

    assert len(responses.calls) == 1
    assert (erro.value.pagina, erro.value.url) == (1, BASE_URL)
