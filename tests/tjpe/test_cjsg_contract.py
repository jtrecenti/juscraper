"""Contratos offline do ``cjsg`` do TJPE no +Jurisprudência (API JSON).

Os samples vêm de ``python -m tests.fixtures.capture.tjpe`` (18/12/2026).
"""
from __future__ import annotations

import datetime
import json
import warnings

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjpe.download import SEARCH_URL
from juscraper.courts.tjpe.parse import COLUNAS, cjsg_parse
from tests._helpers import chamadas_para, corpo_da_pagina, params_enviados
from tests.tjpe._helpers import registrar_busca, sample

_JANELA = {"data_julgamento_inicio": "01/03/2016", "data_julgamento_fim": "10/03/2016"}


@pytest.fixture
def tjpe():
    return jus.scraper("tjpe", sleep_time=0)


@responses.activate
def test_cjsg_baixa_as_paginas_da_busca(tjpe):
    """Com ``paginas=None``, a contagem (130) pede as duas páginas de 100, com ``page`` 0-based."""
    registrar_busca(sample("results_normal_page_01"))
    registrar_busca(sample("results_normal_page_02"))

    df = tjpe.cjsg("dano moral", tipo_decisao="todos", **_JANELA)

    assert len(df) == 130
    assert df["id_documento"].is_unique
    assert [params_enviados(c)["page"] for c in chamadas_para(SEARCH_URL)] == ["0", "1"]
    assert {params_enviados(c)["size"] for c in chamadas_para(SEARCH_URL)} == {"100"}


@responses.activate
def test_cjsg_colunas_e_valores(tjpe):
    """Cada campo da API na sua coluna, com as datas em ``date`` e os textos sem entidades nem marcas da busca."""
    registrar_busca(sample("results_normal_page_01"))

    df = tjpe.cjsg("dano moral", paginas=1, tipo_decisao="todos", **_JANELA)

    assert list(df.columns) == COLUNAS
    assert len(df) == 100
    assert set(df["meio_tramitacao"]) == {"FISICO", "ELETRONICO"}
    assert set(df["tipo_decisao"]) == {"acordao"}
    assert df["data_julgamento"].between(datetime.date(2016, 3, 1), datetime.date(2016, 3, 10)).all()
    assert df["processo"].str.fullmatch(r"\d{7}-\d{2}\.\d{4}\.8\.17\.\d{4}").all()
    textos = pd.concat([df["ementa"], df["acordao"], df["decisao"]]).dropna()
    assert not textos.str.contains("<mark>|</mark>|&[a-z]+;", regex=True).any()
    assert textos.str.contains("ç").any()


@responses.activate
def test_cjsg_monocraticas_trazem_o_texto_em_decisao(tjpe):
    """As monocráticas eletrônicas trazem o texto em ``decisao``, sem ``acordao`` nem ``ementa``."""
    registrar_busca(sample("monocraticas"))

    df = tjpe.cjsg(
        "dano moral", paginas=1, tipo_decisao="monocraticas",
        data_julgamento_inicio="01/03/2025", data_julgamento_fim="10/03/2025",
    )

    assert len(df) == 5
    assert set(df["tipo_decisao"]) == {"monocratica"}
    assert df["decisao"].notna().all()
    assert df["acordao"].isna().all()
    assert df["ementa"].isna().all()


def test_parse_sem_npu_usa_o_numero_antigo():
    """O processo físico sem NPU sai com o número antigo em ``processo``."""
    item = {**sample("results_normal_page_01")["corpo"][0], "npu": None, "numAntigo": "126563400"}

    df = cjsg_parse([{"total": 1, "jurisprudencias": [item]}])

    assert df.loc[0, "processo"] == "126563400"
    assert df.loc[0, "numero_antigo"] == "126563400"


def test_parse_pagina_sem_a_lista_levanta():
    with pytest.raises(PaginaInesperadaError, match="jurisprudencias"):
        cjsg_parse([{"total": 3}])


@responses.activate
def test_cjsg_busca_vazia_traz_as_colunas(tjpe):
    registrar_busca(sample("no_results"))

    df = tjpe.cjsg("juscraper_probe_zero_hits_xyzqwe")

    assert df.empty
    assert list(df.columns) == COLUNAS


@responses.activate
def test_cjsg_parse_tipo_decisao_deprecado(tjpe):
    """``cjsg_parse(tipo_decisao=...)`` avisa e devolve o mesmo que sem ele."""
    registrar_busca(sample("monocraticas"))
    brutos = tjpe.cjsg_download("dano moral", paginas=1, tipo_decisao="monocraticas")

    with pytest.warns(DeprecationWarning, match="tipo_decisao"):
        com_tipo = tjpe.cjsg_parse(brutos, tipo_decisao="monocraticas")

    pd.testing.assert_frame_equal(com_tipo, tjpe.cjsg_parse(brutos))


@responses.activate
def test_cjsg_pagina_alem_do_teto_levanta_antes_da_requisicao(tjpe):
    """A página 101 passa das 10.000 decisões que a API entrega (100 por página)."""
    with pytest.raises(ValueError, match="100"):
        tjpe.cjsg("dano moral", paginas=101)
    assert not responses.calls


@responses.activate
def test_cjsg_sem_divisao_para_no_teto_e_avisa(tjpe):
    """Com ``auto_chunk=False``, a busca que conta 10.000 baixa as 100 páginas do teto e avisa.

    Toda página traz as 100 decisões da página 1 do sample, só com a ``chave``
    (marcada pela página) e a data: o teste conta páginas e linhas, e os
    textos inteiros deixavam a busca de 10.000 linhas dez vezes mais lenta.
    """
    corpo = json.dumps([
        {"chave": item["chave"], "dataJulgamentoString": item["dataJulgamentoString"]}
        for item in sample("results_normal_page_01")["corpo"]
    ])
    responses.add_callback(
        responses.GET,
        SEARCH_URL,
        callback=lambda request: (
            200, {"X-Total-Count": "10000"}, corpo_da_pagina(corpo, int(str(params_enviados(request)["page"])))
        ),
    )

    with pytest.warns(UserWarning, match="10000"):
        df = tjpe.cjsg("dano moral", auto_chunk=False)

    assert len(chamadas_para(SEARCH_URL)) == 100
    assert len(df) == 10_000


def _api_por_data(request):
    """A API sobre as 130 decisões dos samples: filtra pela data, pagina e conta.

    A busca sem data conta 10.000, o teto, como "dano moral" sem data.
    """
    itens = sample("results_normal_page_01")["corpo"] + sample("results_normal_page_02")["corpo"]
    query = params_enviados(request)
    inicio = query.get("dataJulgamento.greaterThanOrEqual")
    fim = query.get("dataJulgamento.lessThanOrEqual")
    if inicio is None and fim is None:
        contagem = 10_000
    else:
        itens = [i for i in itens if (inicio or "0000") <= i["dataJulgamentoString"][:10] <= (fim or "9999")]
        contagem = len(itens)
    pagina, tamanho = int(str(query["page"])), int(str(query["size"]))
    corpo = itens[pagina * tamanho:(pagina + 1) * tamanho]
    return 200, {"X-Total-Count": str(contagem)}, json.dumps(corpo)


@responses.activate
def test_busca_no_teto_e_dividida_por_data(tjpe):
    """A busca que conta 10.000 é dividida em janelas de data, e cada decisão sai uma vez."""
    responses.add_callback(responses.GET, SEARCH_URL, callback=_api_por_data)

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        df = tjpe.cjsg("dano moral", tipo_decisao="todos")

    assert len(df) == 130
    assert df["id_documento"].is_unique
    assert any("divid" in str(aviso.message) for aviso in avisos)
    janelas = [params_enviados(c) for c in chamadas_para(SEARCH_URL)[1:]]
    assert all("dataJulgamento.greaterThanOrEqual" in janela for janela in janelas)


@responses.activate
def test_cjsg_retomada_nao_pede_de_novo_a_coleta_completa(tjpe, tmp_path):
    """Com ``retomada``, a segunda chamada lê a pasta, sem nova busca."""
    registrar_busca(sample("results_normal_page_01"))
    registrar_busca(sample("results_normal_page_02"))
    primeira = tjpe.cjsg("dano moral", tipo_decisao="todos", retomada=tmp_path / "coleta", **_JANELA)
    feitas = len(responses.calls)

    segunda = tjpe.cjsg("dano moral", tipo_decisao="todos", retomada=tmp_path / "coleta", **_JANELA)

    assert len(responses.calls) == feitas
    pd.testing.assert_frame_equal(segunda.reset_index(drop=True), primeira.reset_index(drop=True))
    assert len(segunda) == 130
