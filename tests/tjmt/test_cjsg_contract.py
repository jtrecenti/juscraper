"""Contratos offline do cjsg do TJMT."""
import json
import logging
import warnings

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.common.exceptions import MonocraticasDeForaWarning
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjmt.download import montar_busca
from juscraper.courts.tjmt.schemas import InputCJSGTJMT
from tests._helpers import chamadas_para, corpo_da_pagina, load_sample, params_enviados, url_enviada
from tests.tjmt._cjsg_contract import API_URL, TAMANHO_DOS_SAMPLES, _add_page, _params

CJSG_MIN_COLUMNS = {"processo", "ementa", "relator", "orgao_julgador", "data_julgamento"}


@responses.activate(registry=OrderedRegistry)
def test_cjsg_typical_com_paginacao(mocker):
    """Busca típica de várias páginas: consulta a API direto, sem token."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)
    # Outra resposta real: a conferência recusa a página que repete os resultados de outra.
    _add_page("dano moral", 2, "cjsg/single_page.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    df = jus.scraper("tjmt").cjsg("dano moral", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0
    api_request = next(
        call.request for call in responses.calls if url_enviada(call.request).startswith(API_URL)
    )
    # Só a API está registrada: o ``responses`` recusaria um pedido à página ou aos scripts do portal.
    assert "Token" not in api_request.headers


@responses.activate(registry=OrderedRegistry)
def test_cjsg_single_page(mocker):
    """Single requested page returns parsed records."""
    mocker.patch("time.sleep")
    _add_page(
        "mandado de seguranca",
        1,
        "cjsg/single_page.json",
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
        tipo_consulta="DecisaoMonocratica",
    )

    df = jus.scraper("tjmt").cjsg(
        "mandado de seguranca",
        paginas=1,
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
        tipo_consulta="DecisaoMonocratica",
    )

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0


@pytest.mark.parametrize(
    ("pesquisa", "sample"),
    [
        ("dano moral", "cjsg/results_normal_page_01.json"),
        ("juscraper_probe_zero_hits_xyzqwe", "cjsg/no_results.json"),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_parse_devolve_o_dataframe_do_cjsg(mocker, pesquisa, sample):
    """``cjsg_parse`` sobre o bruto de ``cjsg_download`` dá o mesmo DataFrame do ``cjsg``.

    Com as colunas de ``CJSG_COLUMNS`` e as datas em ``date``, também na busca vazia.
    """
    mocker.patch("time.sleep")
    _add_page(pesquisa, 1, sample, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    _add_page(pesquisa, 1, sample, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    scraper = jus.scraper("tjmt")

    df = scraper.cjsg_parse(scraper.cjsg_download(pesquisa, paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES))

    assert isinstance(df, pd.DataFrame)
    pd.testing.assert_frame_equal(df, scraper.cjsg(pesquisa, paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES))


@responses.activate(registry=OrderedRegistry)
def test_cjsg_esfera_processual_nao_vira_sigla_de_classe(mocker):
    """A API não expõe sigla de classe; ``nomeClasseEsferaProcessual`` não a substitui."""
    mocker.patch("time.sleep")
    sample_path = "cjsg/class_sigla_unavailable.json"
    resultados = json.loads(load_sample("tjmt", sample_path))["value"]["resultados"]
    assert all(r["nomeClasseEsferaProcessual"] for r in resultados)

    _add_page("habeas corpus", 1, sample_path, tamanho_pagina=3, tipo_consulta="DecisaoMonocratica")

    df = jus.scraper("tjmt").cjsg(
        "habeas corpus", paginas=1, tamanho_pagina=3, tipo_consulta="DecisaoMonocratica"
    )

    assert len(df) == len(resultados)
    assert df["sigla_classe_feito"].isna().all()


@responses.activate(registry=OrderedRegistry)
def test_cjsg_uuid_distingue_decisoes_com_id_documento_zero(mocker):
    """Decisões antigas (Proteus) vêm com ``idDocumento`` 0; ``uuid`` as separa (#490)."""
    mocker.patch("time.sleep")
    sample_path = "cjsg/class_sigla_unavailable.json"
    resultados = json.loads(load_sample("tjmt", sample_path))["value"]["resultados"]
    assert [r["idDocumento"] for r in resultados].count(0) > 1

    _add_page("habeas corpus", 1, sample_path, tamanho_pagina=3, tipo_consulta="DecisaoMonocratica")

    df = jus.scraper("tjmt").cjsg(
        "habeas corpus", paginas=1, tamanho_pagina=3, tipo_consulta="DecisaoMonocratica"
    )

    assert df["id"].tolist() == [r["idDocumento"] for r in resultados]
    assert df["uuid"].tolist() == [r["id"] for r in resultados]
    assert df["uuid"].is_unique


@responses.activate(registry=OrderedRegistry)
def test_cjsg_no_results(mocker):
    """Zero-result query returns an empty DataFrame instead of raising."""
    mocker.patch("time.sleep")
    _add_page("juscraper_probe_zero_hits_xyzqwe", 1, "cjsg/no_results.json")

    df = jus.scraper("tjmt").cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert df.empty
    assert list(df.columns) == [
        "id",
        "tipo",
        "tipo_decisao",
        "ementa",
        "inteiro_teor",
        "observacao",
        "processo",
        "classe",
        "assunto",
        "tipo_acao",
        "tipo_processo",
        "relator",
        "redator_designado",
        "orgao_julgador",
        "sigla_classe_feito",
        "data_julgamento",
        "data_publicacao",
        "data_hora_julgamento",
        "data_hora_publicacao",
        "instancia",
        "origem",
        "julgamento",
        "uuid",
    ]


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_repetida_uma_vez_e_alem_do_total_no_log(mocker, caplog):
    """A página 3 pedida duas vezes sai num pedido só; a além do total vai para o log, sem pedido.

    O total (25 acórdãos, 3 páginas) vem da menor página pedida, que sai primeiro.
    """
    mocker.patch("time.sleep")
    body = json.loads(load_sample("tjmt", "cjsg/results_normal_page_01.json"))
    body["value"]["countAcordaoDocumento"] = 25
    for pagina in (2, 3):
        responses.add(
            responses.GET,
            API_URL,
            body=corpo_da_pagina(json.dumps(body), pagina),
            content_type="application/json",
            match=[query_param_matcher(_params("dano moral", pagina))],
        )

    with caplog.at_level(logging.WARNING, logger="juscraper.tjmt"):
        brutos = jus.scraper("tjmt").cjsg_download("dano moral", paginas=[3, 2, 3, 7])

    paginas_pedidas = [int(str(params_enviados(request)["indicePagina"])) + 1 for request in chamadas_para(API_URL)]
    assert paginas_pedidas == [2, 3]
    assert len(brutos) == 2
    assert "TJMT: página 7 fora do intervalo 1-3" in caplog.text


@responses.activate
def test_cjsg_falha_no_meio_levanta_coleta_parcial_com_o_dataframe_do_cjsg(mocker):
    """O parcial sai como o ``cjsg``: as colunas de ``CJSG_COLUMNS``, com as datas convertidas."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json", tamanho_pagina=TAMANHO_DOS_SAMPLES)
    responses.add(
        responses.GET,
        API_URL,
        status=500,
        match=[query_param_matcher(_params("dano moral", 2, tamanho_pagina=TAMANHO_DOS_SAMPLES))],
    )
    scraper = jus.scraper("tjmt")

    with pytest.raises(ColetaParcialError, match=r"^TJMT: a página 2 falhou") as erro:
        scraper.cjsg("dano moral", paginas=[1, 2], tamanho_pagina=TAMANHO_DOS_SAMPLES)

    pd.testing.assert_frame_equal(
        erro.value.resultado, scraper.cjsg("dano moral", paginas=[1], tamanho_pagina=TAMANHO_DOS_SAMPLES)
    )


@pytest.mark.parametrize(
    ("filtros", "monocraticas", "esperado"),
    [
        ({}, 53708, ["53.708 decisões monocráticas"]),
        ({"data_publicacao_inicio": "01/01/2024", "data_publicacao_fim": "31/12/2024"}, 7, ["tem 7 decisões"]),
        ({}, 0, []),
        ({"tipo_consulta": "Acordao"}, 53708, []),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_so_de_acordaos_avisa_uma_vez_das_monocraticas(mocker, filtros, monocraticas, esperado):
    """A contagem das monocráticas já vem na resposta da busca de acórdãos (#1463)."""
    mocker.patch("time.sleep")
    for pagina, sample in enumerate(("cjsg/results_normal_page_01.json", "cjsg/single_page.json"), start=1):
        corpo = json.loads(load_sample("tjmt", sample))
        corpo["value"]["countDecisaoMonocratica"] = monocraticas
        da_pagina = query_param_matcher({"indicePagina": str(pagina - 1)}, strict_match=False)
        responses.get(API_URL, json=corpo, match=[da_pagina])

    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        jus.scraper("tjmt").cjsg("dano moral", paginas=[1, 2], tamanho_pagina=TAMANHO_DOS_SAMPLES, **filtros)

    mensagens = [str(aviso.message) for aviso in registro if aviso.category is MonocraticasDeForaWarning]
    assert len(mensagens) == len(esperado)
    assert all(trecho in mensagem for trecho, mensagem in zip(esperado, mensagens, strict=True))


@responses.activate
def test_aviso_das_monocraticas_so_com_a_contagem_do_periodo_inteiro():
    """A coleta retomada pode começar por uma janela do período, cuja contagem seria menor que a da busca."""
    corpo = json.loads(load_sample("tjmt", "cjsg/single_page.json"))
    corpo["value"]["countDecisaoMonocratica"] = 7
    responses.get(API_URL, json=corpo)
    inp = InputCJSGTJMT(pesquisa="x", data_publicacao_inicio="2024-01-01", data_publicacao_fim="2024-12-31")
    busca = montar_busca(
        inp, request_fn=lambda metodo, url, *, params, **_: requests.request(metodo, url, params=params)
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        busca.buscar("2024-01-01", "2024-06-30", 1)
    with pytest.warns(MonocraticasDeForaWarning, match="7 decisões"):
        busca.buscar("2024-01-01", "2024-12-31", 1)
