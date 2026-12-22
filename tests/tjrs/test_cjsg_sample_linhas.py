"""TJRS: a linha inteira lida do sample real, o envelope de erro do Solr e o que o download repassa ao laço.

Escritos a partir dos sobreviventes do teste de mutação (``scripts/mutacao.py tj-sul-sudeste``): o parse era conferido
só em ``processo``, ``relator`` e ``url``, e as mensagens de erro não eram conferidas pelo tribunal.
"""
import datetime
import json

import pytest
import requests
import responses
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjrs.parse import TJRSBuscaError, exigir_resultados
from tests._helpers import load_sample
from tests.tjrs._cjsg_contract import BASE, _add_page, _form_payload


def _bruto(nome: str) -> dict:
    bruto: dict = json.loads(load_sample("tjrs", f"cjsg/{nome}"))
    return bruto


def test_cjsg_parse_linha_inteira_do_sample():
    """A primeira decisão de ``relator_redator_multi.json``, coluna por coluna, com os valores do sample."""
    df = jus.scraper("tjrs").cjsg_parse([_bruto("relator_redator_multi.json")])
    linha = df.iloc[0].to_dict()
    textos = {coluna: linha.pop(coluna) for coluna in ("ementa", "ementa_text", "ementa_referencia", "documento_text")}

    assert linha == {
        "processo": "8000949-15.2026.8.21.0001",
        "relator": "José Conrado Kurtz de Souza",
        "orgao_julgador": "Primeira Câmara Criminal",
        "data_julgamento": datetime.date(2026, 11, 4),
        "data_publicacao": datetime.date(2026, 11, 5),
        "classe": "Embargos Infringentes e de Nulidade",
        "assunto": "Execução Penal",
        "tribunal": "Tribunal de Justiça do RS",
        "tipo_processo": "Embargos Infringentes e de Nulidade",
        "url": "https://www.tjrs.jus.br/buscas/jurisprudencia/?numero_processo=80009491520268210001",
        "documento_tiff": 0,
        "mes_ano_publicacao": "11/2026",
        "origem": "OUTRA",
        "secao": "CRIME",
        "ano_julgamento": 2026,
        "nome_relator": "José Conrado Kurtz de Souza",
        "nome_redator": "Regis de Oliveira Montenegro Barbosa",
        "ind_segredo_justica": "N",
        "cod_ementa": "12317168",
        "cod_classe_cnj": 421,
        "cod_org_julg": 24,
        "cod_redator": 643,
        "cod_tipo_documento": 1,
        "cod_tribunal": 3,
        "cod_assunto_cnj": 7942,  # float: outra linha do sample vem sem o assunto
        "cod_relator": 392,
        "cod_recurso": 247,
        "tipo_documento": "Acordao",
        "dthr_criacao": "Mon Nov 09 08:31:41 GMT-03:00 2026",
        "_version_": 1881381978757922816,
    }
    # ``ementa`` é a ``ementa_completa`` (a ``ementa`` do Solr é "Sem ementa."), e não a ``ementa_text``, mais curta.
    inicio = "\n\nEMBARGOS INFRINGENTES EM AGRAVO EM EXECUÇÃO PENAL. DETRAÇÃO PENAL."
    fim_da_completa = "Regis de Oliveira Montenegro Barbosa, Julgado em: 04-11-2026)"
    assert textos["ementa"].startswith(inicio)
    assert textos["ementa"].endswith(fim_da_completa)
    assert textos["ementa_referencia"] == textos["ementa"]
    assert textos["ementa_text"].startswith(inicio)
    assert textos["ementa_text"].endswith("EMBARGOS INFRINGENTES DESACOLHIDOS, POR MAIORIA.")
    assert textos["documento_text"].startswith("PGZpZWxkU2V0IGRpc2FibGVkPSJkaXNhYmxlZCI+")
    # O sample traz ``\xa0`` nas três ementas; a normalização o troca por espaço.
    bruto = _bruto("relator_redator_multi.json")["response"]["docs"][0]
    for coluna, chave in (("ementa", "ementa_completa"), ("ementa_text", "ementa_text"), ("ementa_referencia",
                                                                                         "ementa_referencia")):
        assert "\xa0" in bruto[chave][0]
        assert "\xa0" not in textos[coluna]
        assert textos[coluna] == bruto[chave][0].replace("\xa0", " ")


def test_cjsg_parse_campo_multivalorado_vazio_sai_none():
    """Lista vazia no campo multivalorado do Solr sai ``None``, sem derrubar a página (sample com a lista esvaziada)."""
    bruto = _bruto("single_page.json")
    bruto["response"]["docs"][0]["ementa_completa"] = []

    df = jus.scraper("tjrs").cjsg_parse([bruto])

    assert df["ementa"].iloc[0] is None
    assert df["ementa"].iloc[1:].notna().all()


def test_cjsg_parse_todas_as_linhas_dos_samples_trazem_os_campos_lidos():
    """Nos 40 documentos dos samples, as colunas lidas do Solr vêm cheias e as datas, como ``date``."""
    brutos = [_bruto(f"{nome}.json") for nome in ("results_normal_page_01", "results_normal_page_02", "single_page")]

    df = jus.scraper("tjrs").cjsg_parse(brutos)

    assert len(df) == 30
    cheias = ["processo", "relator", "orgao_julgador", "classe", "tribunal", "tipo_processo", "url", "ementa",
              "secao", "cod_ementa", "tipo_documento"]
    assert df[cheias].notna().all().all(), df[cheias].isna().sum()
    assert all(isinstance(valor, datetime.date) for valor in df["data_julgamento"])
    assert all(isinstance(valor, datetime.date) for valor in df["data_publicacao"])


# --- envelope de erro do Solr ---


def test_erro_do_solr_guarda_a_mensagem_e_o_codigo():
    with pytest.raises(TJRSBuscaError) as excinfo:
        exigir_resultados(_bruto("erro_solr.json"))
    erro = excinfo.value

    assert erro.codigo == 400
    assert erro.mensagem.startswith("org.apache.solr.search.SyntaxError: Cannot parse '(ementa_completa_aspas:(")


def test_erro_do_solr_em_texto_que_nao_e_json_vai_cortado():
    """O ``error`` do sample cortado ao meio não é JSON: a mensagem é o próprio texto, até 500 caracteres."""
    bruto = _bruto("erro_solr.json")
    texto = bruto["error"][:900]
    bruto["error"] = texto

    with pytest.raises(TJRSBuscaError) as excinfo:
        exigir_resultados(bruto)
    erro = excinfo.value

    assert erro.mensagem == texto[:500]
    assert erro.codigo is None


@pytest.mark.parametrize(
    "dados",
    [
        pytest.param(["lista"], id="lista"),
        pytest.param({"error": '{"responseHeader": {"status": 400}}'}, id="json_sem_error"),
        pytest.param({"error": {"error": {"code": 500}}}, id="detalhe_sem_msg"),
    ],
)
def test_envelope_sem_response_nem_msg_do_solr(dados):
    with pytest.raises(TJRSBuscaError) as excinfo:
        exigir_resultados(dados)
    erro = excinfo.value

    assert erro.mensagem == "resposta sem a chave 'response'"
    assert erro.codigo is None
    assert str(erro).endswith("(código None): resposta sem a chave 'response'")


# --- o que o download repassa ao laço ---


@responses.activate
def test_cjsg_falha_na_pagina_2_nomeia_o_tribunal(mocker):
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    responses.add(
        responses.POST,
        BASE,
        body=requests.ConnectionError("queda"),
        match=[urlencoded_params_matcher(_form_payload("dano moral", 2), allow_blank=True)],
    )

    with pytest.raises(ColetaParcialError, match=r"^TJRS: a página 2 falhou"):
        jus.scraper("tjrs").cjsg("dano moral", paginas=range(1, 3))


@responses.activate
def test_cjsg_pagina_1_sem_contagem_nomeia_o_tribunal():
    primeira = _bruto("results_normal_page_01.json")
    del primeira["response"]["numFound"]
    responses.add(
        responses.POST,
        BASE,
        json=primeira,
        match=[urlencoded_params_matcher(_form_payload("dano moral", 1), allow_blank=True)],
    )

    with pytest.raises(PaginaInesperadaError, match=r"^TJRS: a página lida não traz a contagem"):
        jus.scraper("tjrs").cjsg("dano moral", paginas=1)


@responses.activate
def test_cjsg_pagina_2_sem_docs_diz_que_faltam_ementas(mocker):
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    segunda = _bruto("results_normal_page_02.json")
    del segunda["response"]["docs"]
    responses.add(
        responses.POST,
        BASE,
        json=segunda,
        match=[urlencoded_params_matcher(_form_payload("dano moral", 2), allow_blank=True)],
    )

    with pytest.raises(ColetaParcialError) as excinfo:
        jus.scraper("tjrs").cjsg("dano moral", paginas=[1, 2])

    causa = excinfo.value.__cause__
    assert isinstance(causa, PaginaInesperadaError)
    assert str(causa).startswith("TJRS: ")
    assert "veio sem ementas" in str(causa)


@responses.activate
def test_cjsg_espera_o_sleep_time_default_entre_as_paginas(mocker):
    """O default de 1 s chega ao laço: a espera entre a página 1 e a 2 fica entre 0 e 1 s."""
    dormir = mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    _add_page("dano moral", 2, "cjsg/results_normal_page_02.json")

    df = jus.scraper("tjrs").cjsg("dano moral", paginas=[1, 2])

    assert len(df) == 20
    assert dormir.call_count == 1
    assert 0.5 < dormir.call_args.args[0] <= 1.0


@responses.activate
def test_cjsg_com_retomada_grava_a_pasta_e_le_de_volta(tmp_path):
    """A ``retomada`` chega ao laço: com ``retomada``, o download grava a pasta, e o parse a lê."""
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")
    tjrs = jus.scraper("tjrs")

    pasta = tjrs.cjsg_download("dano moral", paginas=1, retomada=tmp_path / "coleta")
    df = tjrs.cjsg_parse(pasta)

    assert list((tmp_path / "coleta").iterdir())
    esperado = tjrs.cjsg_parse([_bruto("results_normal_page_01.json")])
    assert df["cod_ementa"].tolist() == esperado["cod_ementa"].tolist()


def test_cpopg_e_cposg_nao_implementados_nomeiam_o_tribunal():
    tjrs = jus.scraper("tjrs")

    with pytest.raises(NotImplementedError, match="para TJRS"):
        tjrs.cpopg("5000000-00.2026.8.21.0001")
    with pytest.raises(NotImplementedError, match="para TJRS"):
        tjrs.cposg("5000000-00.2026.8.21.0001")
