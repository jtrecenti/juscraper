"""Contratos offline de ``listar_noticias``: o pedido, a leitura, as páginas e a procura local do termo."""
from __future__ import annotations

import functools
from datetime import date, datetime

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import InvalidJSONResponseError, PaginaInesperadaError
from juscraper.courts.stf import noticias
from juscraper.courts.stf.noticias import NOTICIAS_URL
from tests._helpers import load_sample_bytes, params_enviados

FIM_DE_2008 = {"data_publicacao_inicio": "29/12/2008", "data_publicacao_fim": "31/12/2008"}


@pytest.fixture
def stf():
    return jus.scraper("stf", sleep_time=0)


def _add(sample: str, total: int | str | None, **params: str) -> None:
    responses.add(
        responses.GET, NOTICIAS_URL, body=load_sample_bytes("stf", f"listar_noticias/{sample}.json"),
        content_type="application/json", headers={} if total is None else {"X-WP-Total": str(total)},
        match=[responses.matchers.query_param_matcher(params, strict_match=False)] if params else [],
    )


@pytest.fixture
def fim_de_2008(monkeypatch):
    """As 15 notícias de 29 a 31/12/2008, em páginas de 10, o tamanho em que foram capturadas."""
    monkeypatch.setattr(noticias, "POR_PAGINA", 10)
    for pagina in (1, 2):
        _add(f"results_normal_page_0{pagina}", 15, page=str(pagina), per_page="10")


@responses.activate
def test_pede_o_periodo_inteiro_em_paginas_de_100_e_sem_os_cabecalhos_da_api(stf):
    _add("single_page", 5)

    df = stf.listar_noticias(data_publicacao_inicio="2021-12-31", data_publicacao_fim=date(2021, 12, 31))

    [chamada] = responses.calls
    assert params_enviados(chamada.request) == {
        "per_page": "100", "page": "1", "orderby": "date", "order": "desc",
        "_fields": "id,date,link,title,excerpt,content",
        "after": "2021-12-30T23:59:59", "before": "2022-01-01T00:00:00",
    }
    assert {"Origin", "Referer"}.isdisjoint(chamada.request.headers)
    assert len(df) == 5


@pytest.mark.usefixtures("fim_de_2008")
@responses.activate
def test_uma_linha_por_noticia_nas_duas_paginas(stf):
    df = stf.listar_noticias(**FIM_DE_2008)

    assert df["id_noticia"].is_unique
    assert len(df) == 15
    assert df["data_hora_publicacao"].is_monotonic_decreasing
    primeira = df.iloc[0]
    assert primeira["data_publicacao"] == date(2008, 12, 31)
    assert primeira["data_hora_publicacao"] == datetime.fromisoformat("2008-12-31T12:05:00")
    assert primeira["titulo"].startswith("HC de Daniel Dantas é remetido")
    assert primeira["texto"].startswith("Em despacho no Habeas Corpus (HC 97935), impetrado")
    assert "\n" in primeira["texto"]
    assert primeira["url"].startswith("https://noticias.stf.jus.br/postsnoticias/")


@responses.activate
def test_agenda_sem_texto_sai_com_o_texto_vazio(stf):
    _add("single_page", 5)

    df = stf.listar_noticias(paginas=1)

    assert df["texto"].isna().tolist() == [titulo == "Despachos." for titulo in df["titulo"]]
    assert df["texto"].isna().any()


@responses.activate
def test_periodo_sem_noticia_traz_as_colunas(stf):
    _add("no_results", 0)

    for termo in (None, "", "ADI 3510"):
        df = stf.listar_noticias(termo, data_publicacao_fim="31/12/2000")
        assert df.empty
        assert df.columns.tolist() == noticias.COLUNAS_NOTICIAS


@pytest.mark.parametrize("termo", ["HC 97935", "hc 97.935", "(HC) 97935"])
@pytest.mark.usefixtures("fim_de_2008")
@responses.activate
def test_acha_o_processo_pelo_numero(stf, termo):
    df = stf.listar_noticias(termo, **FIM_DE_2008)

    assert df["titulo"].tolist() == [
        "HC de Daniel Dantas é remetido por prevenção a Eros Grau e só será julgado após as férias forenses"
    ]
    assert df.index.tolist() == [0]


@pytest.mark.parametrize(("texto", "termo", "acha"), [
    ("Ação Direta de Inconstitucionalidade (ADI) 3.510", "ADI 3510", True),
    ("na ADI 3510, relator", "adi 3.510", True),
    ("na ADI 35101", "ADI 3510", False),
    ("na ADI 13510", "3510", False),
    ("pesquisa com células-tronco", "CELULAS TRONCO", True),
    ("Arguições (ADPFs) 930 e 931", "ADPF 931", False),
    ("em 1.5 e 10.2023", "1.5 e 10.2023", True),
])
def test_procura_palavras_inteiras_e_seguidas(texto, termo, acha):
    df = pd.DataFrame({"titulo": ["x"], "resumo": [None], "texto": [texto]})

    assert len(noticias.filtrar_pelo_termo(df, termo)) == acha


@pytest.mark.parametrize("termo", ["  ", "()"])
@responses.activate
def test_termo_sem_letra_nem_numero_levanta_sem_pedido(stf, termo):
    with pytest.raises(ValidationError, match="alguma letra ou número"):
        stf.listar_noticias(termo)
    assert not responses.calls


@pytest.mark.usefixtures("fim_de_2008")
@responses.activate
def test_retomada_serve_a_outro_termo_sem_pedido_novo(stf, tmp_path):
    """O termo fica fora da identidade da pasta: só escolhe linhas do que já foi baixado."""
    listar = functools.partial(stf.listar_noticias, **FIM_DE_2008)
    todas = listar()
    na_pasta = listar(retomada=tmp_path)
    pedidos = len(responses.calls)

    um = listar("HC 97935", retomada=tmp_path)

    pd.testing.assert_frame_equal(na_pasta, todas)
    assert len(um) == 1
    assert len(responses.calls) == pedidos == 4


@responses.activate
def test_resposta_sem_a_contagem_levanta(stf):
    _add("single_page", None)

    with pytest.raises(PaginaInesperadaError):
        stf.listar_noticias()


@responses.activate
def test_objeto_de_erro_no_lugar_da_lista_levanta(stf):
    responses.add(responses.GET, NOTICIAS_URL, json={"code": "rest_no_route"})

    with pytest.raises(InvalidJSONResponseError):
        stf.listar_noticias()
