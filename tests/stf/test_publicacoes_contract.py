"""Contratos offline de ``listar_informativos`` e ``listar_estatisticas``: um pedido por arquivo, e a leitura."""
from __future__ import annotations

import email
import io
import quopri
from datetime import date
from importlib import import_module
from typing import Any

import pandas as pd
import pytest
import requests
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.courts.stf import estatisticas
from juscraper.courts.stf.estatisticas import SERIES, parse_estatisticas
from juscraper.courts.stf.informativos import INFORMATIVOS_URL, parse_informativos
from tests._helpers import load_sample_bytes, trocar_todas

openpyxl = import_module("openpyxl")

ARQUIVOS = {
    "movimento": "movimento.mhtml", "classes": "classes.xlsx", "controle_concentrado": "controle_concentrado.mhtml",
}


@pytest.fixture
def stf():
    return jus.scraper("stf", sleep_time=0)


def _sample(serie: str) -> bytes:
    return load_sample_bytes("stf", f"listar_estatisticas/{ARQUIVOS[serie]}")


def _serie(stf, serie: str) -> Any:
    responses.add(responses.GET, SERIES[serie].url, body=_sample(serie))
    return stf.listar_estatisticas(serie)


def _n(df: pd.DataFrame, **filtros: object) -> Any:
    """O número da única linha que casa com os ``filtros``."""
    for coluna, valor in filtros.items():
        df = df[df[coluna] == valor]
    [n] = df["n"]
    return n


# --- informativos ---------------------------------------------------------------------


@pytest.fixture
def informativos():
    return load_sample_bytes("stf", "listar_informativos/informativos.xlsx")


@responses.activate
def test_informativos_uma_linha_por_julgado(stf, informativos):
    responses.add(responses.GET, INFORMATIVOS_URL, body=informativos)

    df = stf.listar_informativos()

    primeira = df.iloc[0]
    assert primeira[["informativo", "processo", "classe", "numero", "uf", "relator"]].tolist() == [
        1241, "ADI 2945", "ADI", 2945, "PR", "MIN. NUNES MARQUES",
    ]
    # A planilha grava 09/12/2026 às 03:00 em UTC, a meia-noite de Brasília.
    assert primeira["data_julgamento"] == date(2026, 12, 9)
    assert primeira["incidente_julgamento"] is None
    assert df["informativo"].iloc[-1] == 1
    # O RE 1.417.155 é o único julgado sem data da planilha, e tem tema de repercussão geral.
    sem_data = df[df["data_julgamento"].isna()]
    assert sem_data[["processo", "tema_repercussao_geral"]].to_numpy().tolist() == [["RE 1417155", 1282]]
    assert set(df["tipo_julgamento"]) == {"Presencial", "Virtual"}
    assert df["relator_acordao"].notna().any()
    assert df["incidente_julgamento"].notna().any()


@responses.activate
def test_a_planilha_e_pedida_uma_vez_e_sem_os_cabecalhos_da_api(stf, informativos):
    responses.add(responses.GET, INFORMATIVOS_URL, body=informativos)

    pd.testing.assert_frame_equal(stf.listar_informativos(), stf.listar_informativos())

    [chamada] = responses.calls
    assert not {"Origin", "Referer"} & set(chamada.request.headers)


def _alterar(planilha: bytes, mudar) -> bytes:
    livro = openpyxl.load_workbook(io.BytesIO(planilha))
    mudar(livro["dados"])
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def test_coluna_nova_sai_com_o_nome_do_stf(informativos):
    def acrescentar(aba):
        aba["Y1"], aba["Y2"] = "Novidade", "valor"

    df = parse_informativos(_alterar(informativos, acrescentar))

    assert df["Novidade"].iloc[0] == "valor"


@pytest.mark.parametrize(("mudar", "mensagem"), [
    (lambda aba: aba.delete_cols(8), "sem as colunas Relator"),
    (lambda aba: aba.delete_rows(2, aba.max_row), "sem nenhum julgado"),
    (lambda aba: setattr(aba, "title", "outra"), "sem as colunas Informativo"),
])
def test_planilha_de_outro_formato_levanta(informativos, mudar, mensagem):
    with pytest.raises(PaginaInesperadaError, match=mensagem):
        parse_informativos(_alterar(informativos, mudar))


def test_julgado_sem_numero_nao_muda_os_outros(informativos):
    df = parse_informativos(_alterar(informativos, lambda aba: setattr(aba["C3"], "value", None)))

    assert df["processo"].iloc[0] == "ADI 2945"
    assert df["processo"].isna().tolist() == [False, True, *[False] * 6]
    assert df["numero"].dtype == "Int64"


# --- estatísticas ----------------------------------------------------------------------


@responses.activate
def test_movimento_e_o_padrao_e_vai_de_1940_ao_ano_em_curso(stf):
    responses.add(responses.GET, SERIES["movimento"].url, body=_sample("movimento"))

    df = stf.listar_estatisticas()

    assert list(df.columns) == ["ano", "indicador", "classe", "resultado", "n", "ano_em_curso"]
    assert _n(df, ano=2007, indicador="distribuidos") == 112_938
    assert _n(df, ano=2007, indicador="julgamentos") == 159_522
    assert _n(df, ano=1940, indicador="acordaos_publicados") == 1_469
    assert _n(df, ano=2019, indicador="julgados_monocraticos") == 97_908
    assert _n(df, ano=2008, indicador="julgados_colegiados") == 18_629
    # O arquivo pula de 2019 para o ano em curso, que está incompleto.
    assert set(range(1940, 2025)) - set(df["ano"]) == {2020, 2021, 2022, 2023}
    assert set(df.loc[df["ano_em_curso"], "ano"]) == {2024}
    assert _n(df, ano=2024, indicador="recebidos") == 15_036


@responses.activate
def test_classes_de_1990_a_2020(stf):
    df = _serie(stf, "classes")

    assert set(df["ano"]) == set(range(1990, 2021))
    assert _n(df, ano=2020, indicador="distribuidos", classe="ADC") == 8
    assert _n(df, ano=2020, indicador="julgamentos", classe="ACO") == 480
    assert df[df["ano"] == 2020].groupby("indicador")["n"].sum().to_dict() == {
        "protocolados": 73_183, "registrados_presidencia": 37_193, "distribuidos": 35_974, "julgamentos": 99_434,
    }
    assert not df["ano_em_curso"].any()


@responses.activate
def test_controle_concentrado_por_classe_e_por_resultado(stf):
    df = _serie(stf, "controle_concentrado")

    # A posição na página é o que separa autuados de baixados, que têm o mesmo cabeçalho.
    assert _n(df, ano=2000, indicador="autuados", classe="ADI") == 253
    assert _n(df, ano=2000, indicador="baixados", classe="ADI") == 86
    assert _n(df, ano=1989, indicador="autuados", classe="ADI") == 159
    assert _n(df, ano=1989, indicador="baixados", classe="ADI") == 10
    assert _n(df, ano=1989, indicador="decisoes_finais", classe="ADI") == 51
    assert _n(df, ano=2024, indicador="decisoes_finais", classe="ADPF") == 79
    assert _n(df, ano=2020, resultado="PROCEDENTE EM PARTE") == 104
    # Os totais que a própria página mostra, dos processos a partir de 2000.
    desde_2000 = df[df["ano"] >= 2000].groupby("indicador")["n"].sum().to_dict()
    assert desde_2000 == {
        "autuados": 7_175, "baixados": 7_523, "decisoes_finais": 7_128, "decisoes_finais_por_resultado": 7_128,
    }
    assert set(df.loc[df["ano_em_curso"], "ano"]) == {2025}


def test_serie_que_nao_existe_levanta_sem_pedido(stf):
    with pytest.raises(ValidationError, match="controle_concentrado"):
        stf.listar_estatisticas("recebidos")


# --- arquivo que mudou -------------------------------------------------------------------


@pytest.mark.parametrize("metodo", ["listar_informativos", "listar_estatisticas"])
@responses.activate
def test_pagina_no_lugar_do_arquivo_levanta_e_nao_fica_guardada(stf, metodo, informativos):
    url = {"listar_informativos": INFORMATIVOS_URL, "listar_estatisticas": SERIES["movimento"].url}[metodo]
    certo = {"listar_informativos": informativos, "listar_estatisticas": _sample("movimento")}[metodo]
    responses.add(responses.GET, url, body=b"<html>em manutencao</html>", content_type="text/html")
    responses.add(responses.GET, url, body=certo)

    with pytest.raises(PaginaInesperadaError, match="'text/html' no lugar do arquivo"):
        getattr(stf, metodo)()
    assert len(getattr(stf, metodo)()) > 0


@pytest.mark.parametrize("estragar", [
    lambda certo: certo[: len(certo) // 2],
    lambda _: _sample("movimento"),
    lambda certo: _alterar(certo, lambda aba: setattr(aba["AB2"], "value", "sobra")),
    lambda certo: _alterar(certo, lambda aba: setattr(aba["C2"], "value", "1, 2")),
], ids=["cortado", "outro-formato", "celula-a-mais", "numero-que-e-texto"])
@responses.activate
def test_informativos_estragados_levantam_e_sao_pedidos_de_novo(stf, informativos, estragar):
    responses.add(responses.GET, INFORMATIVOS_URL, body=estragar(informativos))
    responses.add(responses.GET, INFORMATIVOS_URL, body=informativos)

    with pytest.raises(PaginaInesperadaError, match="cortado ou mudou de formato"):
        stf.listar_informativos()
    assert len(stf.listar_informativos()) == 8


@responses.activate
def test_linha_do_movimento_com_celula_a_mais_levanta(stf):
    responses.add(responses.GET, SERIES["movimento"].url, body=_trocar_no_html("movimento", ("112.938", "1</td><td>2")))

    with pytest.raises(PaginaInesperadaError, match="cortado ou mudou de formato"):
        stf.listar_estatisticas()


def test_ano_que_falta_na_tabela_por_resultado_levanta(monkeypatch):
    todas = vars(estatisticas)["_linhas_por_resultado"]
    monkeypatch.setattr(
        estatisticas, "_linhas_por_resultado", lambda tabelas: [n for n in todas(tabelas) if n["ano"] != 2025]
    )

    with pytest.raises(PaginaInesperadaError, match="decisões finais que não batem"):
        parse_estatisticas(_sample("controle_concentrado"), "controle_concentrado")


@responses.activate
def test_arquivo_que_saiu_do_ar_levanta_o_404(stf):
    responses.add(responses.GET, INFORMATIVOS_URL, status=404)

    with pytest.raises(requests.HTTPError, match="404"):
        stf.listar_informativos()


@responses.activate
def test_403_para_na_primeira_recusa(stf):
    responses.add(responses.GET, INFORMATIVOS_URL, status=403)

    with pytest.raises(BotChallengeBlockedError):
        stf.listar_informativos()

    assert len(responses.calls) == 1


def _trocar_no_html(serie: str, *trocas: tuple[str, str]) -> bytes:
    """O sample com o texto da página trocado; cada troca tem de achar o que troca."""
    conteudo = _sample(serie)
    [html] = [p for p in email.message_from_bytes(conteudo).walk() if p.get_content_type() == "text/html"]
    texto = quopri.decodestring(str(html.get_payload())).decode("utf-8")
    for de, para in trocas:
        texto = trocar_todas(texto, de, para)
    inicio = conteudo[: conteudo.index(b"=EF=BB=BF")]
    return inicio + quopri.encodestring(texto.encode()) + b"\n--boundary1--\n"


@pytest.mark.parametrize(("serie", "trocas", "mensagem"), [
    ("movimento", [("Monocráticos", "Singulares")], "1 tabelas de movimento, e não 3"),
    ("movimento", [("Ano Atual", "Ano corrente")], "0 tabelas com o título 'ano atual'"),
    ("movimento", [("112.938", "n/d")], "'n/d' no lugar de um número"),
    ("controle_concentrado", [("7.128", "7.129")], "soma não confere"),
    ("controle_concentrado", [("Processos baixados a partir", "Baixados a partir")], "0 tabelas com o título"),
    ("controle_concentrado", [("06/12/25", "")], "sem a data em que foi gerado"),
])
def test_pagina_salva_de_outro_formato_levanta(serie, trocas, mensagem):
    with pytest.raises(PaginaInesperadaError, match=mensagem):
        parse_estatisticas(_trocar_no_html(serie, *trocas), serie)


def test_titulos_trocados_de_lugar_nao_passam():
    """Dois títulos sobre a mesma tabela: a que sobra denuncia a troca."""
    trocada = _trocar_no_html("controle_concentrado", ("left:439px;top:48px", "left:10px;top:48px"))

    with pytest.raises(PaginaInesperadaError, match="outras tabelas"):
        parse_estatisticas(trocada, "controle_concentrado")


def test_mhtml_sem_html_levanta():
    with pytest.raises(PaginaInesperadaError, match="não é a página salva"):
        parse_estatisticas(b"MIME-Version: 1.0\nContent-Type: image/png\n\nx", "movimento")


def _planilha_das_classes(mudar) -> bytes:
    """As quatro abas com um ano e uma classe, no formato do STF, depois de ``mudar``."""
    livro = openpyxl.Workbook()
    livro.remove(livro.active)
    for nome in ("Protocolados", "Registrados à Presidência", "Distribuídos", "Julgamentos"):
        aba = livro.create_sheet(nome)
        for linha in (
            [None, "Data da última atualização: 08/10/23"], [2020], ["Classe", "Dsc Classe", "Qtd Processos"],
            ["AC", "AÇÃO CAUTELAR", 7], [None, "Soma:", 7],
        ):
            aba.append(linha)
    mudar(livro)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def test_planilha_das_classes_atualizada_no_ano_dela_esta_em_curso():
    def atualizar(livro):
        livro["Protocolados"]["B1"] = "Data da última atualização: 08/10/20"

    linhas = parse_estatisticas(_planilha_das_classes(atualizar), "classes")

    assert [(linha["indicador"], linha["classe"], linha["n"], linha["ano_em_curso"]) for linha in linhas] == [
        (indicador, "AC", 7, True)
        for indicador in ("protocolados", "registrados_presidencia", "distribuidos", "julgamentos")
    ]


@pytest.mark.parametrize(("aba", "celula", "valor", "mensagem"), [
    ("Protocolados", "C4", 8, "no ano 2020, uma soma que não confere"),
    ("Julgamentos", "A4", 7, "fora do formato"),
    ("Protocolados", "B1", "sem data", "sem a data em que foi gerado"),
])
def test_planilha_das_classes_de_outro_formato_levanta(aba, celula, valor, mensagem):
    def mudar(livro):
        livro[aba][celula] = valor

    with pytest.raises(PaginaInesperadaError, match=mensagem):
        parse_estatisticas(_planilha_das_classes(mudar), "classes")


@pytest.mark.parametrize(("cortar", "mensagem"), [
    (lambda livro: livro.remove(livro["Distribuídos"]), "sem os números da aba 'Distribuídos'"),
    (lambda livro: livro["Protocolados"].delete_rows(5), "no meio do ano 2020"),
])
def test_planilha_das_classes_cortada_levanta(cortar, mensagem):
    with pytest.raises(PaginaInesperadaError, match=mensagem):
        parse_estatisticas(_planilha_das_classes(cortar), "classes")


def test_pagina_salva_no_lugar_da_planilha_das_classes_levanta():
    with pytest.raises(ValueError, match=r"não é uma planilha \.xlsx"):
        parse_estatisticas(_sample("movimento"), "classes")
