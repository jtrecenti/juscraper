"""Contratos offline da busca de processos (``listar_processos``) do STM.

A busca é um GET em ``consulta.php?search_filter_option=feitos``. Os samples
saem de ``tests/fixtures/capture/stm.py`` (ver ``samples/processos/README.md``).
"""
from datetime import date
from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError, PaginaInesperadaError
from juscraper.courts.stm.download import BASE_URL
from juscraper.courts.stm.listar_processos_download import build_processos_params
from juscraper.courts.stm.listar_processos_parse import COLUNAS, processos_parse_manager
from tests._helpers import load_sample, load_sample_bytes, params_enviados, relogio_do_intervalo, trocar
from tests._listas_de_opcoes import buscas_feitas, registrar_listas
from tests.stm._processos_contract import AER_FISICO, _add, add_aer


@responses.activate
def test_paginas_none_baixa_todas_conferindo_o_total(mocker):
    """O contador "1 - 200 de 214" dá duas páginas, de 200 processos, com ``start`` 0 e 200."""
    registrar_listas("stm")
    pausas = relogio_do_intervalo(mocker)
    add_aer(1)
    add_aer(2)

    df = jus.scraper("stm", sleep_time=2).listar_processos(**AER_FISICO)

    assert [params_enviados(pedido)["start"] for pedido in buscas_feitas()] == ["0", "200"]
    assert {params_enviados(pedido)["rows"] for pedido in buscas_feitas()} == {"200"}
    assert pausas == [2, 2]  # entre o menu dos filtros e a página 1, e entre as duas páginas
    assert list(df.columns) == COLUNAS
    assert len(df) == 214
    assert not df.duplicated(["processo", "classe", "orgao"]).any()
    assert (df["meio"] == "FÍSICO").all()
    assert df["orgao"].str.startswith("1ª AUDITORIA(AER) DA 1ª CJM").all()
    # O botão de movimentações dos processos em papel: o identificador do modal.
    assert df["id_processo"].notna().sum() > 0
    assert df["url_processo"].isna().all()


def test_parametros_da_busca_sem_numero_e_com_numero():
    """Sem número, ``q=*`` lista o que os filtros selecionam; com número, ele vai em ``q``, ``q_or`` e ``search_input``.

    É o que o formulário do portal envia na busca por número.
    """
    assert build_processos_params("", 2, meio="FÍSICO", cjm=None) == {
        "search_filter_option": "feitos",
        "search_filter": "numero",
        "search_input": "",
        "q": "*",
        "q_or": "",
        "start": "200",
        "rows": "200",
        "fq_meio": "FÍSICO",
    }
    params = build_processos_params("0000002-80.2014.7.10.0010")
    assert params["q"] == params["q_or"] == params["search_input"] == "0000002-80.2014.7.10.0010"


@responses.activate
def test_filtros_vao_nos_parametros_da_coluna_filtrar_por(mocker):
    mocker.patch("time.sleep")
    registrar_listas("stm")
    filtros: dict[str, Any] = {
        "meio": "ELETRÔNICO",
        "cjm": "4ª CIRCUNSCRIÇÃO JUDICIÁRIA MILITAR - MG",
        "orgao": "CARTÓRIO DO JUÍZO DAS GARANTIAS NA AUDITORIA DA 4ª CJM",
        "conselho": "CONSELHO PERMANENTE DE JUSTIÇA - EXÉRCITO",
        "classe": "INQUÉRITO POLICIAL",
        "assunto": "USO DE DOCUMENTO FALSO",
        "situacao": "MOVIMENTO",
    }
    _add("single_page.html", **filtros)

    jus.scraper("stm").listar_processos(**filtros)

    enviados = params_enviados(buscas_feitas()[0])
    assert {chave: enviados[chave] for chave in enviados if chave.startswith("fq_")} == {
        "fq_meio": "ELETRÔNICO",
        "fq_cjm": "4ª CIRCUNSCRIÇÃO JUDICIÁRIA MILITAR - MG",
        "fq_orgao": "CARTÓRIO DO JUÍZO DAS GARANTIAS NA AUDITORIA DA 4ª CJM",
        "fq_conselho": "CONSELHO PERMANENTE DE JUSTIÇA - EXÉRCITO",
        "fq_classe": "INQUÉRITO POLICIAL",
        "fq_assunto_pesquisa": "USO DE DOCUMENTO FALSO",
        "fq_situacao": "MOVIMENTO",
    }


@responses.activate
def test_aspas_do_valor_vao_escapadas(mocker):
    """As aspas do valor, como a faceta as mostra, vão escapadas; cruas, a busca voltava vazia."""
    mocker.patch("time.sleep")
    registrar_listas("stm")
    assunto = '"LAVAGEM" OU OCULTAÇÃO DE BENS'
    _add("single_page.html", assunto=assunto)

    jus.scraper("stm").listar_processos(assunto=assunto)

    assert params_enviados(buscas_feitas()[0])["fq_assunto_pesquisa"] == '\\"LAVAGEM\\" OU OCULTAÇÃO DE BENS'


@responses.activate
def test_eletronicos_trazem_assuntos_representantes_e_o_link_do_eproc(mocker):
    mocker.patch("time.sleep")
    registrar_listas("stm")
    orgao = "CARTÓRIO DO JUÍZO DAS GARANTIAS NA AUDITORIA DA 4ª CJM"
    _add("single_page.html", orgao=orgao)

    df = jus.scraper("stm").listar_processos(orgao=orgao)

    assert len(df) == 8
    assert (df["meio"] == "ELETRÔNICO").all()
    assert df["url_processo"].str.startswith("https://eproc1g.stm.jus.br/").all()
    assert df["id_processo"].isna().all()
    assert df["assunto"].map(len).ge(1).all()
    assert not any(assunto.startswith(("1)", "2)")) for assuntos in df["assunto"] for assunto in assuntos)
    dois_assuntos = df.loc[df["processo"] == "7000021-30.2026.7.04.0004", "assunto"].iloc[0]
    assert dois_assuntos == [
        "DIREITO PENAL MILITAR, CRIMES CONTRA A PESSOA, CRIMES CONTRA A HONRA, ART. 215, CPM - DIFAMAÇÃO",
        "DIREITO PENAL MILITAR, CRIMES CONTRA A PESSOA, CRIMES CONTRA A HONRA, ART. 214, CPM - CALÚNIA",
    ]
    assert isinstance(df["data_hora_autuacao"].iloc[0], pd.Timestamp)
    primeiro = df.iloc[0]
    assert primeiro["processo"] == "7000068-04.2026.7.04.0004"
    assert primeiro["data_autuacao"] == date(2026, 6, 23)
    assert primeiro["data_hora_autuacao"] == pd.Timestamp("2026-06-23 16:48:38")
    investigado = {"tipo": "Investigado(a)", "nome": "Parte Ficticia 2", "qualificacao": None}
    assert investigado in primeiro["partes"]
    assert {
        "tipo": "Advogado",
        "nome": "Advogado Ficticio 1",
        "partes": ["Parte Ficticia 2"],
    } in primeiro["representantes"]


@responses.activate
def test_o_mesmo_numero_em_classes_diferentes_nao_e_repeticao(mocker):
    """O número pesquisado vem em três classes e dois órgãos: são três processos, e a conferência não os junta."""
    mocker.patch("time.sleep")
    numero = "0000002-80.2014.7.10.0010"
    _add("por_numero.html", numero)

    df = jus.scraper("stm").listar_processos(numero)

    assert (df["processo"] == numero).all()
    assert len(df) == 3
    assert df["classe"].is_unique
    apelacao = df[df["classe"] == "APELAÇÃO"].iloc[0]
    assert apelacao["orgao"] == "SUPERIOR TRIBUNAL MILITAR"
    assert apelacao["relator"] == "MARCO ANTÔNIO DE FARIAS"
    assert apelacao["revisor"] == "JOSÉ COÊLHO FERREIRA"


@responses.activate
def test_processo_em_papel_traz_qualificacao_e_feitos_relacionados(mocker):
    mocker.patch("time.sleep")
    numero = "0000002-80.2014.7.10.0010"
    _add("por_numero.html", numero)

    df = jus.scraper("stm").listar_processos(numero)

    desercao = df[df["classe"] == "DESERÇÃO DE PRAÇA"].iloc[0]
    assert desercao["meio"] == "FÍSICO"
    assert desercao["id_processo"] == "4094ecaae263bcae5a8724672e44ecb8"
    assert desercao["data_crime"] == "21/12/2013 a 01/12/2015"
    assert desercao["autos_findos"] == "2110/17 (720/17)"
    assert {"tipo": "Envolvido", "nome": "J. J. D. S.", "qualificacao": "SOLDADO / EXÉRCITO"} in desercao["partes"]
    assert {
        "descricao": "Procedimento Investigatório Nº 2-80.2014.7.10.0010 (Origem)",
        "processo": numero,
    } in desercao["feitos_relacionados"]


@responses.activate
def test_processo_do_stm_com_relator(mocker):
    mocker.patch("time.sleep")
    numero = "7000374-06.2020.7.00.0000"
    _add("stm_relator.html", numero)

    linha = jus.scraper("stm").listar_processos(numero).iloc[0]

    assert linha["orgao"] == "SUPERIOR TRIBUNAL MILITAR"
    assert linha["relator"] == "JOSÉ COÊLHO FERREIRA"
    assert linha["data_autuacao"] == date(2020, 6, 8)
    assert linha["data_hora_autuacao"] == pd.Timestamp("2020-06-08 15:09:43")
    assert linha["url_processo"].startswith("https://eproc2g.stm.jus.br/")
    assert {"tipo": "Paciente", "nome": "Parte Ficticia 1", "qualificacao": "SOLDADO / EXÉRCITO"} in (
        linha["partes"]
    )


@responses.activate
def test_sem_resultados_devolve_dataframe_vazio_com_as_colunas(mocker):
    mocker.patch("time.sleep")
    numero = "9999999-99.9999.9.99.9999"
    _add("no_results.html", numero)

    df = jus.scraper("stm").listar_processos(numero)

    assert df.empty
    assert list(df.columns) == COLUNAS
    assert len(responses.calls) == 1


@responses.activate
def test_rotulo_novo_da_capa_vai_para_outros_campos(mocker):
    """O rótulo que o portal passar a publicar não some: vai para ``outros_campos``, sempre como lista de textos.

    O rótulo repetido fica com todos os valores, na ordem; o processo sem
    rótulo novo fica com ``{}``, e não ``None``.
    """
    mocker.patch("time.sleep")
    numero = "7000374-06.2020.7.00.0000"
    html = trocar(
        load_sample("stm", "processos/stm_relator.html"),
        "<dt>Classe:</dt>",
        "<dt>Campo Novo:</dt>\n<dd>VALOR NOVO</dd>\n<dt>Outro:</dt>\n<dd>UM</dd>\n<dt>Outro:</dt>\n<dd>DOIS</dd>\n"
        "<dt>Classe:</dt>",
    )
    _add("stm_relator.html", numero, body=html)

    linha = jus.scraper("stm").listar_processos(numero).iloc[0]

    assert linha["outros_campos"] == {"Campo Novo": ["VALOR NOVO"], "Outro": ["UM", "DOIS"]}
    assert linha["classe"] == "HABEAS CORPUS CRIMINAL"


def test_processo_sem_rotulo_novo_tem_outros_campos_vazio():
    """``outros_campos`` é sempre um dicionário: ``{}`` quando a capa não traz rótulo novo."""
    df = processos_parse_manager([load_sample("stm", "processos/stm_relator.html")])

    assert (df["outros_campos"] == {}).all()


@responses.activate
def test_pagina_2_que_repete_a_1_levanta(mocker):
    """O portal que devolve a mesma página para outro ``start`` não vira 214 linhas com repetidas."""
    mocker.patch("time.sleep")
    registrar_listas("stm")
    add_aer(1)
    pagina_1 = load_sample("stm", "processos/results_normal_page_01.html")
    add_aer(2, body=pagina_1)

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("stm").listar_processos(**AER_FISICO)

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert len(erro.value.resultado) == 200


@responses.activate
def test_waf_levanta_bloqueio(mocker):
    mocker.patch("time.sleep")
    numero = "7000374-06.2020.7.00.0000"
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample_bytes("stm", "cjsg/waf_rejected.html"),
        content_type="text/html; charset=utf-8",
    )

    with pytest.raises(BotChallengeBlockedError, match="Request Rejected"):
        jus.scraper("stm").listar_processos(numero)


def test_kwarg_desconhecido_e_meio_invalido_levantam_antes_do_pedido():
    stm = jus.scraper("stm")
    with pytest.raises(TypeError, match="relator"):
        stm.listar_processos("1", relator="X")
    with pytest.raises(ValidationError):
        stm.listar_processos("1", meio="DIGITAL")


@responses.activate
def test_retomada_continua_sem_repetir_paginas(mocker, tmp_path):
    """A falha na página 2 guarda a 1; a retomada pede a 1 (total) e a 2, e o resultado é o da coleta inteira."""
    mocker.patch("time.sleep")
    registrar_listas("stm")
    add_aer(1)
    add_aer(2)
    sem_retomada = jus.scraper("stm", sleep_time=0).listar_processos(**AER_FISICO)
    responses.reset()
    registrar_listas("stm")

    add_aer(1)
    responses.add(responses.GET, BASE_URL, status=404, match=[
        query_param_matcher(build_processos_params("", 2, **AER_FISICO))
    ])
    pasta = tmp_path / "stm_processos"
    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("stm", sleep_time=0).listar_processos(**AER_FISICO, retomada=pasta)
    assert len(erro.value.resultado) == 200
    responses.reset()
    registrar_listas("stm")

    add_aer(1)
    add_aer(2)
    df = jus.scraper("stm", sleep_time=0).listar_processos(**AER_FISICO, retomada=pasta)

    assert [params_enviados(pedido)["start"] for pedido in buscas_feitas()] == ["0", "200"]
    assert len(df) == 214
    pd.testing.assert_frame_equal(
        df.drop(columns=["data_autuacao", "data_hora_autuacao"]),
        sem_retomada.drop(columns=["data_autuacao", "data_hora_autuacao"]),
        check_dtype=False,
    )


def test_data_de_autuacao_sem_hora_e_fora_do_formato():
    """Sem a hora, a data fica e ``data_hora_autuacao`` sai ``NaT``; fora do formato, as duas saem ``NaT``."""
    sample = load_sample("stm", "processos/stm_relator.html")
    df = processos_parse_manager([trocar(sample, "08/06/2020 15:09:43", "08/06/2020")])
    assert df["data_autuacao"].tolist() == [date(2020, 6, 8)]
    assert df["data_hora_autuacao"].isna().all()

    df = processos_parse_manager([trocar(sample, "08/06/2020 15:09:43", "8/6/2020 15:09")])
    assert df[["data_autuacao", "data_hora_autuacao"]].isna().all().all()


@responses.activate
def test_mojibake_das_partes_e_desfeito(mocker):
    r"""O nome gravado na origem como windows-1252 ("ROGÃ©RIO", "GALVÃ\x83O") volta ao texto que codificava."""
    mocker.patch("time.sleep")
    _add("mojibake.html", "0000101-87.2014.7.02.0102")
    _add("mojibake_c1.html", "0000054-45.2016.7.02.0102")
    stm = jus.scraper("stm", sleep_time=0)

    nomes = [
        parte["nome"]
        for numero in ("0000101-87.2014.7.02.0102", "0000054-45.2016.7.02.0102")
        for partes in stm.listar_processos(numero)["partes"]
        for parte in partes
    ]

    assert "1º SGT. FULANO ROGéRIO DE TAL" in nomes
    assert "CAP. FULANA FLáVIA DE TAL" in nomes
    assert "BELTRANO GALVÃO DE TAL" in nomes
    assert not any("Ã©" in nome or "Âº" in nome or "Ã\x83" in nome for nome in nomes)


@responses.activate
def test_retomada_devolve_os_assuntos_como_lista(mocker, tmp_path):
    """Na pasta de ``retomada`` a lista de assuntos vai como JSON e volta lista, igual à da coleta sem pasta."""
    mocker.patch("time.sleep")
    registrar_listas("stm")
    orgao = "CARTÓRIO DO JUÍZO DAS GARANTIAS NA AUDITORIA DA 4ª CJM"
    _add("single_page.html", orgao=orgao)
    sem_retomada = jus.scraper("stm", sleep_time=0).listar_processos(orgao=orgao)

    lida = jus.scraper("stm", sleep_time=0).listar_processos(orgao=orgao, retomada=tmp_path / "stm_processos")

    assert lida["assunto"].tolist() == sem_retomada["assunto"].tolist()
    assert all(isinstance(assuntos, list) for assuntos in lida["assunto"])


@responses.activate
def test_aspas_do_windows_1252_soltas_saem_como_caracteres(mocker):
    r"""As aspas que o portal põe como controles C1 fora de um par de mojibake ("ALÍNEA \x93E\x94") saem “ ”."""
    mocker.patch("time.sleep")
    _add("controles_c1.html", "0000053-73.2010.7.01.0401")

    df = jus.scraper("stm", sleep_time=0).listar_processos("0000053-73.2010.7.01.0401")

    assert df["decisao"].str.endswith("ALÍNEA “E”, DO CPPM.").any()
    assert not df["decisao"].str.contains("[\x80-\x9f]").any()
