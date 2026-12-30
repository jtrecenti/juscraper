"""Contratos offline do acompanhamento processual do STF (``consultar_processos``)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.stf._tipos import ABAS
from juscraper.courts.stf.processos import (
    parse_andamentos,
    parse_cabecalho,
    parse_deslocamentos,
    parse_informacoes,
    parse_partes,
)
from tests._helpers import (
    linhas_com_none,
    load_sample_bytes,
    relogio_do_intervalo,
    rotas_enviadas,
    trocar,
    valores_das_linhas,
)
from tests.stf._pecas import registrar_busca
from tests.stf._processos import (
    INCIDENTE,
    INEXISTENTE,
    SIGILOSO,
    pagina,
    registrar_adi_4,
    registrar_pagina,
)

pytestmark = pytest.mark.usefixtures("pausas")

COLUNAS_DO_CABECALHO = [
    "processo", "incidente", "classe", "id_cnj", "relator", "relator_acordao", "relator_ultimo_incidente",
    "ultimo_incidente", "meio", "publicidade", "marcadores",
]


@responses.activate
def test_padrao_traz_o_cabecalho_as_partes_e_os_andamentos():
    registrar_adi_4()

    tabelas = jus.scraper("stf").consultar_processos(INCIDENTE)

    assert rotas_enviadas() == ["verImpressao.asp", "abaPartes.asp", "abaAndamentos.asp"]
    assert list(tabelas) == ["processos", "partes", "andamentos"]
    assert list(tabelas["processos"].columns) == [*COLUNAS_DO_CABECALHO, "motivo_falha"]
    assert linhas_com_none(tabelas["processos"]) == [{
        "processo": "ADI 4", "incidente": INCIDENTE, "classe": "AÇÃO DIRETA DE INCONSTITUCIONALIDADE",
        "id_cnj": "0004038-46.1988.0.01.0000", "relator": "MIN. SYDNEY SANCHES", "relator_acordao": None,
        "relator_ultimo_incidente": None, "ultimo_incidente": None, "meio": "Físico", "publicidade": "Público",
        "marcadores": ["Medida Liminar"], "motivo_falha": None,
    }]
    assert len(tabelas["partes"]) == 3
    assert len(tabelas["andamentos"]) == 34
    for tabela in tabelas.values():
        assert set(tabela["processo"]) == {"ADI 4"}
        assert set(tabela["incidente"]) == {INCIDENTE}


@responses.activate
def test_todas_as_abas():
    registrar_adi_4()

    tabelas = jus.scraper("stf").consultar_processos([INCIDENTE], abas=list(ABAS))

    assert {nome: len(tabela) for nome, tabela in tabelas.items()} == {
        "processos": 1, "partes": 3, "andamentos": 34, "decisoes": 2, "deslocamentos": 13,
    }
    processo = tabelas["processos"].iloc[0]
    assert processo["assunto"] == ["ASSUNTO PARA PROCESSO ANTIGO | PROCESSO ANTIGO"]
    assert processo["data_protocolo"] == date(1988, 10, 12)
    assert processo["orgao_origem"] == "FÓRUM DA COMARCA DE RANCHARIA"
    assert processo["origem"] == "DISTRITO FEDERAL"
    assert processo["numero_origem"] == "47"
    assert processo[["volumes", "folhas", "apensos"]].tolist() == [1, 0, 0]
    assert len(responses.calls) == 6


@pytest.mark.parametrize(("abas", "pedidas"), [
    ([], {}),
    ("decisoes", {"decisoes": "abaDecisoes.asp"}),
    (["decisoes", "partes", "decisoes"], {"partes": "abaPartes.asp", "decisoes": "abaDecisoes.asp"}),
])
@responses.activate
def test_cada_aba_e_um_pedido_e_a_que_nao_foi_pedida_nao_entra(abas, pedidas):
    registrar_adi_4()

    tabelas = jus.scraper("stf").consultar_processos(INCIDENTE, abas)

    assert rotas_enviadas() == ["verImpressao.asp", *pedidas.values()]
    assert list(tabelas) == ["processos", *pedidas]


@responses.activate
def test_classe_e_numero_custam_um_pedido_a_mais(mocker):
    pausas = relogio_do_intervalo(mocker)
    registrar_busca("ADI", "4", status=302, headers={"Location": f"detalhe.asp?incidente={INCIDENTE}"})
    registrar_adi_4()

    tabelas = jus.scraper("stf", sleep_time=3).consultar_processos(["adi 4"])

    assert rotas_enviadas() == [
        "listarProcessos.asp", "verImpressao.asp", "abaPartes.asp", "abaAndamentos.asp",
    ]
    assert pausas == [3, 3, 3]
    assert tabelas["processos"]["processo"].tolist() == ["ADI 4"]
    # Os cabeçalhos da API de jurisprudência não vão ao portal de processos.
    assert all("Origin" not in chamada.request.headers for chamada in responses.calls)


@responses.activate
def test_falha_sai_so_em_processos_e_o_lote_segue():
    registrar_busca("ADI", "999999", body=load_sample_bytes("stf", "listar_pecas/busca_nao_encontrado.html"))
    registrar_pagina(
        "cabecalho", INEXISTENTE, body=load_sample_bytes("stf", "consultar_processos/inexistente_cabecalho.html")
    )
    # A aba que falha derruba o processo: a tabela de andamentos sem ele diria que não há nenhum.
    registrar_pagina("cabecalho", "77", body=pagina("hc_82424", "cabecalho"))
    registrar_pagina("partes", "77", body=pagina("adi_4", "partes"))
    registrar_pagina("andamentos", "77", status=404)
    registrar_adi_4()
    entradas = ["ADI 999999", INEXISTENTE, "77", None, "0004038-46.1988.0.01.0000", INCIDENTE]

    with pytest.warns(UserWarning, match=r"5 consulta\(s\) de processo.*só na tabela processos"):
        tabelas = jus.scraper("stf").consultar_processos(entradas)

    assert valores_das_linhas(tabelas["processos"], ["processo", "incidente", "motivo_falha"]) == [
        ["ADI 999999", None, "nao_encontrado"],
        [INEXISTENTE, INEXISTENTE, "nao_encontrado"],
        ["77", "77", "http_404"],
        [None, None, "entrada_invalida"],
        ["0004038-46.1988.0.01.0000", None, "entrada_invalida"],
        ["ADI 4", INCIDENTE, None],
    ]
    assert set(tabelas["partes"]["incidente"]) == set(tabelas["andamentos"]["incidente"]) == {INCIDENTE}


@pytest.mark.parametrize(("resposta", "gerenciador"), [
    ({"status": 403}, "WAF"),
    ({"status": 202, "headers": {"x-amzn-waf-action": "challenge"}}, "AWS WAF"),
])
@responses.activate
def test_bloqueio_para_no_primeiro_pedido(resposta, gerenciador, caplog):
    registrar_pagina("cabecalho", **resposta)

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        tabelas = jus.scraper("stf").consultar_processos([INCIDENTE, "123"])

    assert len(responses.calls) == 1
    assert tabelas["processos"]["motivo_falha"].tolist() == ["bloqueio_anti_bot"] * 2
    assert gerenciador in caplog.text


@responses.activate
def test_retomada_pede_so_o_que_falta(tmp_path):
    registrar_adi_4()
    registrar_pagina("cabecalho", "123", status=403)
    entradas = [INCIDENTE, "123", "456"]
    with pytest.raises(ColetaParcialError):
        jus.scraper("stf").consultar_processos(entradas, abas=["partes", "informacoes"], retomada=tmp_path)

    responses.reset()
    registrar_adi_4("123")
    registrar_adi_4("456")
    # A ordem das abas não muda a coleta.
    tabelas = jus.scraper("stf").consultar_processos(entradas, abas=["informacoes", "partes"], retomada=tmp_path)

    assert len(responses.calls) == 6
    assert tabelas["processos"]["incidente"].tolist() == entradas
    assert tabelas["partes"]["incidente"].tolist() == [INCIDENTE] * 3 + ["123"] * 3 + ["456"] * 3
    # Lida da pasta, a tabela é a mesma que sai sem ela.
    direto = jus.scraper("stf").consultar_processos(["123", "456"], abas=["informacoes", "partes"])
    for nome, tabela in direto.items():
        pd.testing.assert_frame_equal(
            tabelas[nome][tabelas[nome]["incidente"] != INCIDENTE].reset_index(drop=True), tabela
        )


@responses.activate
def test_incidente_repetido_em_numero_e_pedido_uma_vez():
    registrar_adi_4()
    tabelas = jus.scraper("stf").consultar_processos([int(INCIDENTE)] * 3, abas=[])
    assert tabelas["processos"]["incidente"].tolist() == [INCIDENTE] * 3
    assert len(responses.calls) == 1


def test_lista_vazia_traz_as_tabelas_com_as_colunas(tmp_path):
    stf = jus.scraper("stf")
    com_pasta = stf.consultar_processos([], abas=list(ABAS), retomada=tmp_path)
    for nome, tabela in stf.consultar_processos([], abas=list(ABAS)).items():
        assert tabela.empty
        assert list(tabela.columns) == list(com_pasta[nome].columns) != []


def test_aba_que_nao_existe_e_recusada():
    aba: Any = "peticoes"
    with pytest.raises(ValueError, match="abas"):
        jus.scraper("stf").consultar_processos(INCIDENTE, aba)


def test_cabecalho_com_redator_do_acordao_e_relator_do_incidente():
    habeas = parse_cabecalho(pagina("hc_82424", "cabecalho"), "2052452")
    assert (habeas["relator"], habeas["relator_acordao"]) == ("MIN. MOREIRA ALVES", "MIN. MAURÍCIO CORRÊA")

    omissao = parse_cabecalho(pagina("ado_26", "cabecalho"), "4515053")
    assert omissao["relator"] == "MIN. CELSO DE MELLO"
    assert omissao["relator_ultimo_incidente"] == "MIN. NUNES MARQUES"
    assert omissao["ultimo_incidente"] == "ADO-ED"
    assert omissao["meio"] == "Eletrônico"


def test_processo_sigiloso_sai_sem_partes_e_com_as_colunas_vazias():
    cabecalho = parse_cabecalho(pagina("inq_4781", "cabecalho"), SIGILOSO)
    assert (cabecalho["publicidade"], cabecalho["marcadores"]) == ("Sigiloso", [])
    assert parse_partes(pagina("inq_4781", "partes")) == []
    informacoes = parse_informacoes(pagina("inq_4781", "informacoes"))
    assert informacoes.pop("data_protocolo") == date(2019, 3, 14)
    assert informacoes.pop("assunto") == []
    assert set(informacoes.values()) == {None}


def test_processo_antigo_sem_numero_unico():
    html = trocar(pagina("adi_4", "cabecalho"), "0004038-46.1988.0.01.0000", "Sem número único")
    assert parse_cabecalho(html, INCIDENTE)["id_cnj"] is None


def test_partes_na_ordem_do_portal():
    partes = parse_partes(pagina("ado_26", "partes"))
    # O portal mostra 41: repete o último advogado em cinco dos grupos.
    assert len(partes) == 36
    assert [parte["nome"] for parte in partes].count("VALTER VANDILSON CUSTÓDIO DE BRITO") == 1
    assert {"tipo": "INTDO.(A/S)", "nome": "CONGRESSO NACIONAL", "oab": None} in partes


@pytest.mark.parametrize(("texto", "nome", "oab"), [
    ("RUI PRETO (40645/BA, 2251-A/RJ)", "RUI PRETO", "40645/BA, 2251-A/RJ"),
    ("RUI PRETO (01503/A/DF, 1234 A/RN, A1656/AM)", "RUI PRETO", "01503/A/DF, 1234 A/RN, A1656/AM"),
    ("RUI PRETO E OUTRO(S) (DF024774/)", "RUI PRETO E OUTRO(S)", "DF024774/"),
    ("RUI PRETO (172.515/SP)", "RUI PRETO", "172.515/SP"),
    ("RUI PRETO (207534/SP/)", "RUI PRETO", "207534/SP/"),
    ("PARTIDO NOVO (ATUAL PARTIDO VELHO - PV)", "PARTIDO NOVO (ATUAL PARTIDO VELHO - PV)", None),
    ("EMPRESA (12.345/0001-00)", "EMPRESA (12.345/0001-00)", None),
])
def test_oab_so_sai_do_nome_quando_e_inscricao(texto, nome, oab):
    """Os formatos de inscrição vistos em 20 processos, em 27/12/2026, com números trocados."""
    html = (
        '<div id="todas-partes"><div class="processo-partes"><div class="detalhe-parte">ADV.</div>'
        f'<div class="nome-parte">{texto}</div></div></div>'
    )
    assert parse_partes(html) == [{"tipo": "ADV.", "nome": nome, "oab": oab}]


def test_andamento_com_documento_julgador_e_observacao():
    primeira, _, terceira = parse_andamentos(pagina("ado_26", "decisoes"))
    assert primeira["data"] == date(2019, 6, 13)
    assert (primeira["movimento"], primeira["julgador"]) == ("Procedente em parte", "TRIBUNAL PLENO")
    assert primeira["observacao"].startswith("Decisão: O Tribunal, por unanimidade, conheceu parcialmente")
    assert primeira["documentos"] == [{
        "titulo": "Decisão de Julgamento",
        "url": "https://portal.stf.jus.br/processos/downloadTexto.asp?id=4848010&ext=RTF",
    }]
    assert terceira["documentos"] == []


def test_andamento_riscado_sai_invalido():
    """O portal risca o lançamento anulado com a classe ``andamento-invalido`` (MS 26188, 27/12/2026)."""
    html = pagina("adi_4", "decisoes").replace('class="andamento-nome"', 'class="andamento-nome andamento-invalido"', 1)
    assert [andamento["invalido"] for andamento in parse_andamentos(html)] == [True, False]


def test_deslocamento_sem_recebimento_sai_vazio():
    deslocamentos = parse_deslocamentos(pagina("adi_4", "deslocamentos"))
    assert [d["data_recebimento"] is None for d in deslocamentos].count(True) == 1
    assert all(d["destino"] and d["remetente"] and d["data_envio"] and d["guia"] for d in deslocamentos)


def test_aba_de_deslocamentos_vem_sem_corpo_no_processo_que_nao_os_mostra():
    assert parse_deslocamentos("") == []


@pytest.mark.parametrize("ler", [
    lambda html: parse_cabecalho(html, "1"), parse_informacoes, parse_partes, parse_andamentos, parse_deslocamentos,
])
def test_outra_pagina_nao_passa_por_processo_vazio(ler):
    with pytest.raises(PaginaInesperadaError):
        ler("<html><body>manutenção</body></html>")
