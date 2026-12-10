"""Contratos offline do cjsg do TJMT."""
import json
import logging

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from tests._helpers import chamadas_para, corpo_da_pagina, load_sample, params_enviados, url_enviada

HOME_URL = "https://jurisprudencia.tjmt.jus.br/"
# Os samples da busca foram capturados com quantidade=1 (tests/fixtures/capture/tjmt.py): a página 1 de
# uma busca de várias páginas tem de trazer o tamanho pedido, e por isso os testes pedem 1 por página.
TAMANHO_DOS_SAMPLES = 1
CHUNK_URL = "https://jurisprudencia.tjmt.jus.br/assets/chunk-contract.js"
API_URL = "https://hellsgate.tjmt.jus.br/jurisprudencia/consulta"
TEST_TOKEN = "synthetic-tjmt-token"
CJSG_MIN_COLUMNS = {"processo", "ementa", "relator", "orgao_julgador", "data_julgamento"}


def _params(
    pesquisa: str,
    pagina: int,
    *,
    tamanho_pagina: int = 10,
    tipo_consulta: str = "Acordao",
    data_publicacao_inicio: str = "",
    data_publicacao_fim: str = "",
    relator: str = "",
    orgao_julgador: str = "",
    tipo_processo: str = "",
    classe: str = "",
    thesaurus: bool = False,
) -> dict:
    params = {
        "indicePagina": str(pagina - 1),
        "quantidadePagina": str(tamanho_pagina),
        "tipoConsulta": "1" if tipo_consulta == "Acordao" else "2",
        "termoDeBusca": pesquisa,
        "tipoBusca": "1",
        "OrdenarPor": "Relevancia",
        "Decrescente": "true",
        "thesaurus": str(thesaurus).lower(),
        "exibirArquivados": "true",
    }
    if relator:
        params["fqRelator"] = relator.upper()
    if orgao_julgador:
        params["fqOrgaoJulgador"] = orgao_julgador.upper()
    if tipo_processo:
        params["tipoProcesso"] = {"Criminal": "1", "Civel": "2", "Cível": "2"}[tipo_processo]
    if classe:
        params["fqTipoProcesso"] = classe.upper()
    if data_publicacao_inicio:
        params["periodoDataDe"] = data_publicacao_inicio
    if data_publicacao_fim:
        params["periodoDataAte"] = data_publicacao_fim
    return params


def _add_config() -> None:
    responses.add(
        responses.GET,
        HOME_URL,
        body='<html><script src="/assets/main-contract.js"></script></html>',
        status=200,
        content_type="text/html",
    )
    responses.add(
        responses.GET,
        "https://jurisprudencia.tjmt.jus.br/assets/main-contract.js",
        body='import "./chunk-contract.js";',
        status=200,
        content_type="application/javascript",
    )
    responses.add(
        responses.GET,
        CHUNK_URL,
        body=(
            'const config = { api_url: '
            f'"{API_URL.removesuffix("/consulta")}", '
            f'api_hellsgate_token: "{TEST_TOKEN}" }};'
        ),
        status=200,
        content_type="application/javascript",
    )


def _add_page(pesquisa: str, pagina: int, sample_path: str, **kwargs) -> None:
    body = json.loads(load_sample("tjmt", sample_path))
    responses.add(
        responses.GET,
        API_URL,
        json=body,
        status=200,
        content_type="application/json",
        match=[
            query_param_matcher(_params(pesquisa, pagina, **kwargs)),
        ],
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_typical_com_paginacao(mocker):
    """Typical multi-page query fetches config.json and then API pages."""
    mocker.patch("time.sleep")
    _add_config()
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
    assert api_request.headers["Token"] == TEST_TOKEN


@responses.activate(registry=OrderedRegistry)
def test_cjsg_single_page(mocker):
    """Single requested page returns parsed records."""
    mocker.patch("time.sleep")
    _add_config()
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
    _add_config()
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

    _add_config()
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

    _add_config()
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
    _add_config()
    _add_page("juscraper_probe_zero_hits_xyzqwe", 1, "cjsg/no_results.json")

    df = jus.scraper("tjmt").cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert isinstance(df, pd.DataFrame)
    assert df.empty
    assert list(df.columns) == [
        "id",
        "tipo",
        "ementa",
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
    _add_config()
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
    _add_config()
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
