"""Offline contract tests for TJDFT cjsg."""
import json
import logging
from datetime import date, datetime

import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjdft.parse import cjsg_parse, cjsg_tabela
from juscraper.courts.tjdft.schemas import OutputCJSGTJDFT
from tests._helpers import corpo_json_enviado, linhas_com_none, load_sample
from tests.fixtures.capture.tjdft import DATA_PUBLICACAO_COM_MONOCRATICAS, DATAS_EM_UTC, PESQUISA_DUAS_PAGINAS
from tests.tjdft._cjsg_contract import BASE, CJSG_MIN_COLUMNS, TAMANHO_DOS_SAMPLES, _add_page, _payload

# Nomes crus da API que o parser renomeia para os canônicos (refs #12); ``inteiroTeor`` sai em ``inteiro_teor`` (#1329).
COLUNAS_CRUAS_RENOMEADAS = {"nomeRelator", "descricaoOrgaoJulgador", "dataJulgamento", "dataPublicacao", "inteiroTeor"}


@pytest.mark.parametrize(
    "sample",
    [
        "results_normal_page_01.json",
        "results_normal_page_02.json",
        "single_page.json",
        "todas_paginas_page_01.json",
        "todas_paginas_page_02.json",
        "com_decisoes_monocraticas.json",
        "data_publicada_de_noite_em_brasilia.json",
        "data_no_horario_de_verao.json",
        "inteiro_teor_completo_acordao.json",
        "inteiro_teor_completo_monocratica.json",
    ],
)
def test_cjsg_parse_renomeia_colunas_para_os_nomes_canonicos(sample):
    """Relator, órgão julgador e datas saem com os nomes dos demais tribunais.

    Decisões monocráticas (``base="decisoes"``) não trazem ``dataJulgamento``,
    e parte das decisões vem sem ``dataPublicacao`` (em 24/12/2026, um acórdão
    de turma recursal e uma decisão da presidência). ``inteiro_teor`` fica vazio
    no registro sem ``inteiroTeor`` (o acórdão com ``possuiInteiroTeor=False``).
    O ``cjsg_parse`` de ``parse.py`` devolve os registros com as datas ainda
    no texto da API, o que permite comparar cada chave com o bruto.
    """
    registros = json.loads(load_sample("tjdft", f"cjsg/{sample}"))["registros"]
    linhas = cjsg_parse(registros)

    assert len(linhas) == len(registros) > 0
    for bruto, linha in zip(registros, linhas, strict=True):
        assert not COLUNAS_CRUAS_RENOMEADAS & linha.keys()
        assert linha["relator"] == bruto["nomeRelator"]
        assert linha["orgao_julgador"] == bruto["descricaoOrgaoJulgador"]
        assert linha.get("data_julgamento") == bruto.get("dataJulgamento")
        assert linha["data_publicacao"] == bruto["dataPublicacao"]
        assert linha["relator"], linha["processo"]
        assert linha["orgao_julgador"], linha["processo"]
        assert ("data_julgamento" in linha) == (bruto["base"] == "acordaos")
        assert (linha["inteiro_teor"] is None) == (not bruto.get("inteiroTeor"))
    # As datas saem em ``date`` só na tabela (``cjsg_tabela``); é ela que segue o schema.
    tabela = cjsg_tabela(registros)
    for linha in linhas_com_none(tabela):
        OutputCJSGTJDFT.model_validate(linha)


@pytest.mark.parametrize(
    ("pesquisa", "sample"),
    [
        ("dano moral", "cjsg/results_normal_page_01.json"),
        ("juscraper_probe_zero_hits_xyzqwe", "cjsg/no_results.json"),
    ],
)
@responses.activate
def test_cjsg_parse_devolve_o_dataframe_do_cjsg(mocker, pesquisa, sample):
    """``cjsg_parse`` sobre o bruto de ``cjsg_download`` dá o mesmo DataFrame do ``cjsg``.

    Com as datas já convertidas em ``date``, como nos demais tribunais.
    """
    mocker.patch("time.sleep")
    _add_page(pesquisa, 1, sample)
    scraper = jus.scraper("tjdft")

    df = scraper.cjsg_parse(scraper.cjsg_download(pesquisa, paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES))

    assert isinstance(df, pd.DataFrame)
    pd.testing.assert_frame_equal(df, scraper.cjsg(pesquisa, paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES))


@responses.activate
def test_cjsg_decisoes_monocraticas_saem_sem_data_de_julgamento(mocker):
    """Na página mista, a monocrática sai com relator e órgão, e ``data_julgamento`` vazia."""
    mocker.patch("time.sleep")
    _add_page(
        "direito penal",
        1,
        "cjsg/com_decisoes_monocraticas.json",
        termos_acessorios=[{
            "campo": "dataPublicacao",
            "valor": f"entre {DATA_PUBLICACAO_COM_MONOCRATICAS} e {DATA_PUBLICACAO_COM_MONOCRATICAS}",
        }],
    )

    df = jus.scraper("tjdft").cjsg(
        "direito penal",
        paginas=1,
        data_publicacao_inicio=DATA_PUBLICACAO_COM_MONOCRATICAS,
        data_publicacao_fim=DATA_PUBLICACAO_COM_MONOCRATICAS,
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
    )

    monocraticas = df["base"] == "decisoes"
    assert monocraticas.sum() == 2
    assert df.loc[monocraticas, "data_julgamento"].isna().all()
    assert df.loc[~monocraticas, "data_julgamento"].notna().all()
    assert df[["relator", "orgao_julgador", "data_publicacao"]].notna().all().all()


@responses.activate
def test_cjsg_datas_saem_como_date(mocker):
    """``data_julgamento``/``data_publicacao`` saem como ``date``, e não como texto ISO, no horário de Brasília.

    A API grava o instante em UTC: a publicação de ``2026-11-14T00:56:36.000Z``
    é 21:56 de 13/11 em Brasília. A meia-noite de Brasília do horário de verão
    (``2016-10-19T02:00:00.000Z``) fica no mesmo dia. Cada um tem a sua amostra.
    """
    mocker.patch("time.sleep")
    casos = [("dano moral", "cjsg/results_normal_page_01.json")]
    casos += [(pesquisa, f"cjsg/{nome}.json") for nome, pesquisa in DATAS_EM_UTC.items()]
    for pesquisa, amostra in casos:
        _add_page(pesquisa, 1, amostra)

    scraper = jus.scraper("tjdft")
    df = pd.concat([scraper.cjsg(pesquisa, paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES) for pesquisa, _ in casos])

    brutos = [registro for _, amostra in casos for registro in json.loads(load_sample("tjdft", amostra))["registros"]]
    for col, chave in (("data_julgamento", "dataJulgamento"), ("data_publicacao", "dataPublicacao")):
        # Vazia só onde a API não traz a data: a monocrática sem julgamento, a decisão sem publicação.
        assert df[col].isna().tolist() == [not registro.get(chave) for registro in brutos], col
        assert df[col].dropna().map(lambda valor: type(valor) is date).all(), col
    por_processo = df.set_index("processo")
    datas = por_processo[["data_julgamento", "data_publicacao"]]
    assert tuple(datas.loc["0773607-82.2023.8.07.0016"]) == (date(2026, 11, 4), date(2026, 11, 13))
    hora = por_processo.loc["0773607-82.2023.8.07.0016", "data_hora_publicacao"]
    assert hora == datetime.fromisoformat("2026-11-13T21:56:36")
    assert tuple(datas.loc["20120111466064APC"]) == (date(2016, 10, 19), date(2016, 10, 27))


@responses.activate
def test_cjsg_paginas_none_busca_todas_as_paginas(mocker):
    """``paginas=None`` lê o total em ``hits.value`` e pede as páginas 0 e 1 da API.

    O mesmo processo pode vir duas vezes, no acórdão e numa decisão: cada registro tem o seu ``uuid``.
    """
    mocker.patch("time.sleep")
    _add_page(PESQUISA_DUAS_PAGINAS, 1, "cjsg/todas_paginas_page_01.json")
    _add_page(PESQUISA_DUAS_PAGINAS, 2, "cjsg/todas_paginas_page_02.json")

    df = jus.scraper("tjdft").cjsg(PESQUISA_DUAS_PAGINAS, paginas=None, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert [corpo_json_enviado(call.request)["pagina"] for call in responses.calls] == [0, 1]
    assert len(df) == 12
    assert df["uuid"].is_unique
    assert set(df.columns) >= CJSG_MIN_COLUMNS


@responses.activate
def test_cjsg_paginas_none_sem_resultados_faz_uma_requisicao(mocker):
    """Com ``hits.value == 0``, ``paginas=None`` para na primeira página."""
    mocker.patch("time.sleep")
    _add_page("juscraper_probe_zero_hits_xyzqwe", 1, "cjsg/no_results.json")

    df = jus.scraper("tjdft").cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=None, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(responses.calls) == 1
    assert df.empty


@responses.activate
def test_cjsg_pagina_repetida_uma_vez_e_alem_do_total_no_log(mocker, caplog):
    """A página 2 pedida duas vezes sai num pedido só; a além do total vai para o log, sem pedido.

    O total vem de ``hits.value`` da menor página pedida, que sai primeiro.
    """
    mocker.patch("time.sleep")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.json")
    # Outra página: a conferência recusa a que repete os registros de outra.
    _add_page("dano moral", 3, "cjsg/results_normal_page_01.json")

    with caplog.at_level(logging.WARNING, logger="juscraper.tjdft"):
        registros = jus.scraper("tjdft").cjsg_download(
            "dano moral", paginas=[3, 2, 3, 10**6], tamanho_pagina=TAMANHO_DOS_SAMPLES
        )

    por_pagina = len(json.loads(load_sample("tjdft", "cjsg/results_normal_page_02.json"))["registros"])
    assert [corpo_json_enviado(call.request)["pagina"] for call in responses.calls] == [1, 2]
    assert len(registros) == 2 * por_pagina
    assert "TJDFT: página 1000000 fora do intervalo" in caplog.text


@responses.activate
def test_cjsg_falha_no_meio_levanta_coleta_parcial_com_o_dataframe_do_cjsg(mocker):
    """O parcial sai como o ``cjsg``: os registros das páginas baixadas, com as datas convertidas."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    responses.add(responses.POST, BASE, status=500, match=[json_params_matcher(_payload("dano moral", 2))])
    scraper = jus.scraper("tjdft")

    with pytest.raises(ColetaParcialError, match=r"^TJDFT: a página 2 falhou") as erro:
        scraper.cjsg("dano moral", paginas=[1, 2], tamanho_pagina=TAMANHO_DOS_SAMPLES)

    pd.testing.assert_frame_equal(erro.value.resultado, scraper.cjsg(
        "dano moral", paginas=[1], tamanho_pagina=TAMANHO_DOS_SAMPLES
    ))


def test_cjsg_codigo_da_classe_em_texto_sai_em_int():
    """A API mistura ``"codigoClasseCnj": "198"`` e ``1689`` na mesma página; a coluna sai só em ``int``."""
    registros = json.loads(load_sample("tjdft", "cjsg/data_no_horario_de_verao.json"))["registros"]
    brutos = [registro["codigoClasseCnj"] for registro in registros if "codigoClasseCnj" in registro]
    assert "198" in brutos
    assert 1689 in brutos

    tabela = cjsg_tabela(registros).dropna(subset=["codigoClasseCnj"])

    assert tabela["codigoClasseCnj"].tolist() == [int(codigo) for codigo in brutos]
    assert tabela["codigoClasseCnj"].dtype == "Int64"
    assert (tabela["codigoClasseCnj"] == 198).sum() == 1


def test_cjsg_codigo_que_falta_deixa_a_coluna_em_inteiro():
    """A decisão da presidência sem ``codigoClasseCnj`` sai vazia, e a coluna segue em inteiro."""
    registros = json.loads(load_sample("tjdft", "cjsg/data_no_horario_de_verao.json"))["registros"]
    assert ["codigoClasseCnj" in registro for registro in registros] == [True, True, True, False]

    codigos = cjsg_tabela(registros)["codigoClasseCnj"]
    so_vazios = cjsg_tabela([{**registros[3], "codigoClasseCnj": None}])["codigoClasseCnj"]

    assert codigos.dtype == "Int64"
    assert codigos.isna().tolist() == [False, False, False, True]
    assert so_vazios.dtype == "Int64"  # a página da retomada só com decisões de código nulo


def test_cjsg_linha_inteira_com_a_ementa_e_o_inteiro_teor_normalizados():
    r"""O quinto registro de ``com_decisoes_monocraticas.json``: as chaves da API como vêm, as canônicas renomeadas.

    A ementa traz ``\xa0``, que sai como espaço. O ``inteiroTeor``, cortado pelo script de captura, sai em
    ``inteiro_teor`` sem as linhas só de espaços. ``marcadores``, que não é ementa, fica como veio, com o termo
    buscado entre ``<mark>``.
    """
    registros = json.loads(load_sample("tjdft", "cjsg/com_decisoes_monocraticas.json"))["registros"]

    linha = jus.scraper("tjdft").cjsg_parse(registros).iloc[4].to_dict()

    ementa = linha.pop("ementa")
    assert ementa.startswith("DIREITO PROCESSUAL PENAL E PENAL. EMBARGOS DE DECLARAÇÃO EM APELAÇÃO CRIMINAL.")
    assert ementa.endswith("IV. DISPOSITIVO\n9. Embargos de declaração conhecidos e rejeitados.")
    assert "\xa0" in registros[4]["ementa"]
    assert "\xa0" not in ementa
    assert len(ementa) == 3532
    marcadores = linha.pop("marcadores")
    assert marcadores["ementa"][0].startswith("<mark>DIREITO</mark> PROCESSUAL <mark>PENAL</mark> E <mark>PENAL</mark>")
    assert linha == {
        "sequencial": 5,
        "base": "acordaos",
        "subbase": "acordaos",
        "uuid": "1780fc4e-86ef-4c7c-80b2-ee732b5d0183",
        "identificador": "2199283",
        "data_julgamento": date(2026, 11, 4),
        "data_publicacao": date(2026, 11, 20),
        "data_hora_publicacao": datetime.fromisoformat("2026-11-20T19:38:07"),
        "decisao": "REJEITAR OS EMBARGOS. UNÂNIME.",
        "localDePublicacao": "PJe",
        "processo": "0744354-94.2023.8.07.0001",
        "relator": "JOSAPHÁ FRANCISCO DOS SANTOS",
        "relatorAtivo": True,
        "uf": "DF",
        "segredoJustica": False,
        "turmaRecursal": False,
        "orgao_julgador": "2ª TURMA CRIMINAL",
        "instancia": "segundo_grau",
        "tipo_decisao": "acordao",
        "versao": "01",
        "codigoClasseCnj": 420,
        "codigoSistjOrgaoJulgador": 52,
        "possuiInteiroTeor": True,
        # Chaves que só as monocráticas da página trazem.
        "descricaoOrgao": None,
        "jurisprudenciaEmFoco": None,
        "inteiro_teor": (
            "Poder Judiciário da União TRIBUNAL DE JUSTIÇA DO DISTRITO FEDERAL E DOS TERRITÓRIOS\nÓrgão\n"
            "2ª Turma Criminal\nProcesso N.EMBARGOS DE DECLARAÇÃO CRIMINAL 0744354-94.2023.8.07.0001 EMBARGANTE(S) "
            "Parte Ficticia 6 EMBARGADO(S) MINISTERIO PUBLICO DO DISTRITO FEDERAL E DOS TERRITORIOS Relator "
            "Desembargador JOSAPHÁ FRANCISCO DOS SANTOS\nAcórdão Nº2199283\nEMENTA\nDIREITO PROCESSUAL PENAL E PENAL. "
            "EMBARGOS DE DECLARAÇÃO EM APELAÇÃO CRIMINAL. ESTELIONATO EM CONTINUIDADE DELITIVA. OMISSÃO,..."
        ),
    }


@responses.activate
def test_cjsg_manda_o_corpo_como_json(mocker):
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")

    jus.scraper("tjdft").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert responses.calls[0].request.headers["Content-Type"] == "application/json"
    assert corpo_json_enviado(responses.calls[0].request) == _payload("dano moral", 1)


def test_cjsg_primeira_pagina_sem_contagem_levanta_com_o_tribunal(mocker):
    """A página 1 real sem ``hits`` não tem de onde ler o total: ``PaginaInesperadaError`` do TJDFT."""
    mocker.patch("time.sleep")
    pagina = json.loads(load_sample("tjdft", "cjsg/results_normal_page_01.json"))
    del pagina["hits"]

    with responses.RequestsMock() as portal:
        portal.add(responses.POST, BASE, json=pagina)
        with pytest.raises(PaginaInesperadaError, match=r"^TJDFT: a página lida não traz a contagem") as erro:
            jus.scraper("tjdft").cjsg("dano moral", paginas=1)

    assert erro.value.tribunal == "TJDFT"


@responses.activate
def test_retomada_grava_as_paginas_e_completa_a_coleta(mocker, tmp_path):
    """Com ``retomada=``, a falha na página 2 deixa a 1 na pasta; a mesma chamada depois completa a coleta."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.json")
    tjdft = jus.scraper("tjdft")
    sem_retomada = tjdft.cjsg("dano moral", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)
    responses.reset()
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    responses.add(responses.POST, BASE, status=500, match=[json_params_matcher(_payload("dano moral", 2))])

    with pytest.raises(ColetaParcialError, match=r"^TJDFT: a coleta parou .*mesma retomada="):
        tjdft.cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    responses.reset()
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.json")
    df = tjdft.cjsg("dano moral", paginas=range(1, 3), retomada=tmp_path, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    # A página 1 volta só para conferir a contagem; a tabela dela sai da pasta.
    assert [corpo_json_enviado(call.request)["pagina"] for call in responses.calls] == [0, 1]
    pd.testing.assert_frame_equal(df, sem_retomada)
