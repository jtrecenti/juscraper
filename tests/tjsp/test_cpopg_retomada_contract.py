"""Contrato da retomada no ``cpopg`` do TJSP: cada processo vai para a pasta com as suas tabelas.

O laço em disco de ``tjsp/_falhas.py`` passa, com ``retomada``, ao laço de
itens comum (``consultar_em_lote``): cada processo é baixado numa pasta
temporária, lido nas tabelas ``basicos``, ``partes``, ``movimentacoes``,
``peticoes_diversas``, ``audiencias``, ``historico_classes``, ``incidentes`` e
``delegacia``, que vão para a pasta da retomada (uma por arquivo,
``Retomada.gravar`` com as tabelas por nome), e o motivo da falha fica no
índice dela, no lugar do ``falhas_download.json``.
"""
from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.core.failures import notas_do_erro
from juscraper.courts._esaj import cpopg_download, cpopg_parse
from juscraper.utils.cnj import clean_cnj
from juscraper.utils.pagination import retomada
from tests._helpers import PDF_FALSO, chamadas_para, load_sample_bytes, params_enviados
from tests.tjsp._pasta_do_composto import pastas_da_chamada
from tests.tjsp.test_cpopg_contract import (
    CNJ,
    CNJ_INCIDENTE,
    CNJ_INEXISTENTE,
    ESAJ,
    _registrar_busca_por_cnj,
)
from tests.tjsp.test_cpopg_documentos_contract import (
    PUBLICOS,
    ROTA_DOCUMENTO,
    _registrar_documento,
    _registrar_processo,
)

TABELAS = [
    "basicos", "partes", "movimentacoes", "peticoes_diversas",
    "audiencias", "historico_classes", "incidentes", "delegacia",
]
INVALIDO = "123"
IDS = [CNJ_INEXISTENTE, INVALIDO, CNJ, CNJ_INCIDENTE]
# As linhas de cada tabela, por processo de IDS: o processo lido tem as dele; o que falhou, só a de basicos.
MOTIVOS = ["nao_encontrado", "entrada_invalida", None, None]


def _registrar(cnj: str, falha: Exception | None = None) -> None:
    if falha is not None:
        _registrar_busca_por_cnj(cnj, body=falha)
    elif cnj == CNJ_INEXISTENTE:
        _registrar_busca_por_cnj(
            cnj, body=load_sample_bytes("tjsp", "cpopg/search_sem_informacoes.html"),
            content_type="text/html;charset=UTF-8",
        )
    elif cnj == CNJ_INCIDENTE:
        _registrar_processo()
    else:
        _registrar_busca_por_cnj(
            cnj, body=load_sample_bytes("tjsp", "cpopg/search.html"), content_type="text/html; charset=utf-8",
        )


def _consultados() -> list[str]:
    """Os CNJs pedidos à busca, na ordem."""
    return [
        str(params_enviados(pedido)["dadosConsulta.valorConsultaNuUnificado"]) for pedido in chamadas_para("search.do")
    ]


def _sem_caminhos(tabelas: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """As tabelas sem ``file_path`` (a pasta temporária de cada chamada), em ordem estável."""
    return {
        nome: tabela.drop(columns="file_path").sort_values(
            [c for c in ("id_processo", "data", "movimento", "nome", "tipo") if c in tabela.columns],
            ignore_index=True, key=lambda coluna: coluna.astype(str),
        )
        for nome, tabela in tabelas.items()
    }


@pytest.fixture
def tjsp(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjsp", download_path=str(tmp_path / "download"), sleep_time=0)


@responses.activate
def test_interrompido_retoma_sem_pedir_de_novo_e_da_o_mesmo_resultado(tjsp, tmp_path, mocker):
    """A interrupção no 4º processo deixa os três primeiros na pasta; ``nao_encontrado`` não é pedido de novo."""
    for cnj in (CNJ_INEXISTENTE, CNJ):
        _registrar(cnj)
    baixar = cpopg_download.cpopg_download_html_single

    def interromper_no_quarto(id_cnj, *args, **kwargs):
        if id_cnj == CNJ_INCIDENTE:
            raise KeyboardInterrupt
        return baixar(id_cnj, *args, **kwargs)

    interrompido = mocker.patch.object(cpopg_download, "cpopg_download_html_single", interromper_no_quarto)
    pasta = tmp_path / "retomada"
    with pytest.raises(KeyboardInterrupt):
        tjsp.cpopg(IDS, retomada=pasta)
    mocker.stop(interrompido)
    assert tjsp.cpopg_parse(pasta)["basicos"]["motivo_falha"].tolist() == MOTIVOS[:3]

    responses.reset()
    _registrar(CNJ_INCIDENTE)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        retomado = tjsp.cpopg(IDS, retomada=pasta)
    assert _consultados() == [CNJ_INCIDENTE]
    assert retomado["basicos"]["motivo_falha"].tolist() == MOTIVOS
    assert pastas_da_chamada(tmp_path / "download", "cpopg") == []

    for cnj in (CNJ_INEXISTENTE, CNJ):
        _registrar(cnj)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        sem_pasta = tjsp.cpopg(IDS)
    assert list(retomado) == TABELAS
    for nome, tabela in _sem_caminhos(sem_pasta).items():
        pd.testing.assert_frame_equal(_sem_caminhos(retomado)[nome], tabela, check_dtype=False, obj=nome)


def _motivos_do_banco(pasta: Path) -> list[str | None]:
    with contextlib.closing(sqlite3.connect(pasta / "retomada.sqlite")) as con:
        return [
            linha[0]
            for linha in con.execute("SELECT motivo FROM unidades WHERE ordem_tabela = 0 ORDER BY numero").fetchall()
        ]


@responses.activate
def test_falha_passageira_e_pedida_de_novo_e_o_motivo_fica_no_banco(tjsp, tmp_path):
    """O motivo de cada processo vai para o banco da pasta, sem o registro de falhas do download."""
    _registrar(CNJ_INEXISTENTE)
    _registrar(CNJ, requests.ConnectionError("caiu"))
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match=f"{CNJ}: conexao"):
        primeira = tjsp.cpopg([CNJ_INEXISTENTE, CNJ], retomada=pasta)
    assert primeira["basicos"]["motivo_falha"].tolist() == ["nao_encontrado", "conexao"]
    assert _motivos_do_banco(pasta) == ["nao_encontrado", "conexao"]
    assert not list(pasta.rglob("falhas_download.json"))

    responses.reset()
    _registrar(CNJ)
    with pytest.warns(UserWarning, match="nao_encontrado") as avisos:
        segunda = tjsp.cpopg([CNJ_INEXISTENTE, CNJ], retomada=pasta)
    assert _consultados() == [CNJ]
    assert "conexao" not in str(avisos[0].message)
    assert segunda["basicos"]["motivo_falha"].tolist() == ["nao_encontrado", None]
    assert segunda["basicos"]["id_processo"].tolist() == [CNJ_INEXISTENTE, CNJ]


@pytest.mark.parametrize(
    "outra",
    [{"id_cnj": IDS[::-1]}, {"baixar_movimentacoes": False}],
    ids=["outra_ordem", "sem_movimentacoes"],
)
@responses.activate
def test_outra_busca_e_recusada_antes_de_pedir(tjsp, tmp_path, outra):
    for cnj in (CNJ_INEXISTENTE, CNJ):
        _registrar(cnj)
    _registrar(CNJ_INCIDENTE)
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match="nao_encontrado"):
        tjsp.cpopg(IDS, retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match=next(iter(outra))):
        tjsp.cpopg(**{"id_cnj": IDS, "retomada": pasta, **outra})
    assert not responses.calls


@responses.activate
def test_download_devolve_a_pasta_que_o_parse_le_e_o_composto_nao_pede_de_novo(tjsp, tmp_path):
    for cnj in (CNJ_INEXISTENTE, CNJ):
        _registrar(cnj)
    _registrar(CNJ_INCIDENTE)
    with pytest.warns(UserWarning, match=r"TJSPScraper\.cpopg_download: .*nao_encontrado"):
        pasta = tjsp.cpopg_download(IDS, retomada=tmp_path / "retomada")
    assert pasta == str(tmp_path / "retomada")
    lidas = tjsp.cpopg_parse(pasta)
    responses.reset()

    with pytest.warns(UserWarning, match=r"TJSPScraper\.cpopg: .*nao_encontrado"):
        compostas = tjsp.cpopg(IDS, retomada=pasta)
    assert not responses.calls
    for nome in TABELAS:
        pd.testing.assert_frame_equal(compostas[nome], lidas[nome], obj=nome)
    assert lidas["basicos"]["motivo_falha"].tolist() == MOTIVOS
    assert len(lidas["partes"]) > 0


@responses.activate
def test_erro_do_raspador_vira_linha_e_a_retomada_pede_o_processo_de_novo(tjsp, tmp_path, mocker):
    """O erro do raspador no 3º processo vira linha ``resposta_inesperada``, e o lote segue.

    Antes, ele subia como ``ColetaParcialError``. O motivo não é definitivo: a
    chamada repetida com a mesma ``retomada=`` pede só esse processo.
    """
    for cnj in (CNJ_INEXISTENTE, CNJ_INCIDENTE):
        _registrar(cnj)
    baixar = cpopg_download.cpopg_download_html_single

    def quebrar_no_terceiro(id_cnj, *args, **kwargs):
        if id_cnj == CNJ:
            raise AttributeError("quebrou")
        return baixar(id_cnj, *args, **kwargs)

    quebrado = mocker.patch.object(cpopg_download, "cpopg_download_html_single", quebrar_no_terceiro)
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        primeira = tjsp.cpopg(IDS, retomada=pasta)
    assert primeira["basicos"]["motivo_falha"].tolist() == [*MOTIVOS[:2], "resposta_inesperada", None]

    mocker.stop(quebrado)
    responses.reset()
    _registrar(CNJ)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        segunda = tjsp.cpopg(IDS, retomada=pasta)
    assert _consultados() == [CNJ]
    assert segunda["basicos"]["motivo_falha"].tolist() == MOTIVOS


@pytest.mark.parametrize("estrago", ["alheio", "banco"])
@responses.activate
def test_pasta_alheia_ou_corrompida_e_recusada_antes_de_pedir_sem_apagar(tjsp, tmp_path, estrago):
    pasta = tmp_path / "retomada"
    pasta.mkdir()
    arquivo = pasta / ("planilha.csv" if estrago == "alheio" else "retomada.sqlite")
    arquivo.write_text("{quebrado", encoding="utf-8")

    with pytest.raises(PastaRecusadaError):
        tjsp.cpopg(IDS, retomada=pasta)
    assert not responses.calls
    assert arquivo.read_text(encoding="utf-8") == "{quebrado"


@responses.activate
def test_download_pecas_grava_os_pdfs_em_diretorio_e_o_caminho_na_pasta(tjsp, tmp_path):
    """Com ``retomada``, os PDFs vão para ``diretorio`` antes de a tabela ir para a pasta, que guarda o caminho."""
    _registrar_processo()
    for cd in PUBLICOS:
        _registrar_documento(cd)
    diretorio = tmp_path / "pdfs"

    movimentacoes = tjsp.cpopg(
        CNJ_INCIDENTE, download_pecas=True, diretorio=diretorio, retomada=tmp_path / "retomada",
    )["movimentacoes"]

    caminhos = movimentacoes["caminho_documento"].dropna().tolist()
    assert sorted(Path(c).name for c in caminhos) == [f"{cd}.pdf" for cd in sorted(PUBLICOS)]
    assert all(Path(c).is_relative_to(diretorio) and Path(c).read_bytes() == PDF_FALSO for c in caminhos)
    assert pastas_da_chamada(tmp_path / "download", "cpopg") == []
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="diretorio"):
        tjsp.cpopg(CNJ_INCIDENTE, download_pecas=True, diretorio=tmp_path / "outro", retomada=tmp_path / "retomada")
    assert not responses.calls


@responses.activate
def test_diretorio_entra_resolvido_e_o_download_path_temporario_nao_entra(tmp_path, monkeypatch, mocker):
    """O mesmo ``diretorio`` escrito de outro jeito, ou o raspador de outra sessão, retoma a mesma pasta."""
    mocker.patch("time.sleep")
    _registrar_processo()
    for cd in PUBLICOS:
        _registrar_documento(cd)
    monkeypatch.chdir(tmp_path)
    retomada = tmp_path / "retomada"
    tjsp = jus.scraper("tjsp", sleep_time=0)
    tjsp.cpopg(CNJ_INCIDENTE, download_pecas=True, diretorio="pdfs", retomada=retomada)
    tjsp.cpopg_download(CNJ_INCIDENTE, download_pecas=True, retomada=tmp_path / "sem_diretorio")
    responses.reset()

    tjsp.cpopg(CNJ_INCIDENTE, download_pecas=True, diretorio=tmp_path / "pdfs", retomada=retomada)
    outra_sessao = jus.scraper("tjsp", sleep_time=0)
    outra_sessao.cpopg_download(CNJ_INCIDENTE, download_pecas=True, retomada=tmp_path / "sem_diretorio")
    assert not responses.calls


@responses.activate
def test_cnj_repetido_e_baixado_e_lido_uma_vez_como_sem_retomada(tjsp, tmp_path):
    _registrar(CNJ)
    repetidos = [CNJ, CNJ.replace("-", "").replace(".", ""), CNJ]
    com_pasta = tjsp.cpopg(repetidos, retomada=tmp_path / "retomada")
    assert _consultados() == [CNJ]
    sem_pasta = tjsp.cpopg(repetidos)
    for nome, tabela in _sem_caminhos(com_pasta).items():
        pd.testing.assert_frame_equal(tabela, _sem_caminhos(sem_pasta)[nome], check_dtype=False)
    assert len(com_pasta["basicos"]) == 1


def _documentos_pedidos() -> list[str]:
    """Os ``cdDocumento`` pedidos à rota do documento, na ordem."""
    return [str(params_enviados(pedido)["cdDocumento"]) for pedido in chamadas_para(ROTA_DOCUMENTO)]


@responses.activate
def test_pdf_que_falhou_por_motivo_passageiro_pede_o_processo_de_novo_e_so_o_pdf_que_falta(tjsp, tmp_path):
    """A peça que falhou deixa o motivo dela no índice, e não na tabela: a retomada pede o processo de novo.

    Os PDFs vão direto para ``diretorio``: o que já foi baixado não é pedido de novo.
    """
    _registrar_processo()
    _registrar_documento(PUBLICOS[0])
    responses.add(
        responses.GET, f"{ESAJ}/cpopg/{ROTA_DOCUMENTO}", status=500,
        match=[query_param_matcher({"cdDocumento": PUBLICOS[1]}, strict_match=False)],
    )
    diretorio, pasta = tmp_path / "pdfs", tmp_path / "retomada"

    with pytest.warns(UserWarning, match=f"{PUBLICOS[1]}: http_500"):
        primeira = tjsp.cpopg(CNJ_INCIDENTE, download_pecas=True, diretorio=diretorio, retomada=pasta)
    assert primeira["basicos"]["motivo_falha"].isna().all()
    assert sorted(Path(c).stem for c in primeira["movimentacoes"]["caminho_documento"].dropna()) == [PUBLICOS[0]]
    assert _motivos_do_banco(pasta) == ["http_500"]

    responses.reset()
    _registrar_processo()
    _registrar_documento(PUBLICOS[1])
    retomado = tjsp.cpopg(CNJ_INCIDENTE, download_pecas=True, diretorio=diretorio, retomada=pasta)
    assert len(chamadas_para("search.do")) == 1
    assert _documentos_pedidos() == [PUBLICOS[1]]
    caminhos = retomado["movimentacoes"]["caminho_documento"].dropna().unique()
    assert sorted(Path(c).stem for c in caminhos) == sorted(PUBLICOS)
    assert all(Path(c).is_relative_to(diretorio) and Path(c).read_bytes() == PDF_FALSO for c in caminhos)

    responses.reset()
    tjsp.cpopg(CNJ_INCIDENTE, download_pecas=True, diretorio=diretorio, retomada=pasta)
    assert not responses.calls


@responses.activate
def test_erro_do_parse_vira_linha_resposta_inesperada(tjsp, tmp_path, mocker):
    """O erro do raspador no parse (aqui, ``KeyError``) é falha da linha, como no download; o lote segue."""
    _registrar(CNJ_INEXISTENTE)
    _registrar(CNJ)
    _quebrar_o_parse_no_cnj(mocker, KeyError("quebrou"))

    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        resultado = tjsp.cpopg([CNJ_INEXISTENTE, CNJ], retomada=tmp_path / "retomada")

    assert resultado["basicos"]["motivo_falha"].tolist() == ["nao_encontrado", "resposta_inesperada"]


@responses.activate
def test_erro_do_parse_que_propaga_sobe_e_deixa_os_arquivos(tjsp, tmp_path, mocker):
    """O erro que a matriz propaga (a instalação quebrada) sobe como veio, e os arquivos do processo ficam."""
    _registrar(CNJ_INEXISTENTE)
    _registrar(CNJ)
    _quebrar_o_parse_no_cnj(mocker, ImportError("cannot import name 'x'"))

    with pytest.raises(ImportError) as erro:
        tjsp.cpopg([CNJ_INEXISTENTE, CNJ], retomada=tmp_path / "retomada")

    [chamada] = pastas_da_chamada(tmp_path / "download", "cpopg")
    assert list((chamada / "cpopg" / clean_cnj(CNJ)).glob("*.html"))
    assert f"Os arquivos baixados ficaram em {chamada.resolve()}." in notas_do_erro(erro.value)


def _quebrar_o_parse_no_cnj(mocker, erro: Exception) -> None:
    ler = cpopg_parse.cpopg_parse_single

    def quebrar_no_cnj(path: str) -> dict[str, pd.DataFrame]:
        if clean_cnj(CNJ) in path:
            raise erro
        return ler(path)

    mocker.patch.object(cpopg_parse, "cpopg_parse_single", quebrar_no_cnj)


@responses.activate
def test_cpopg_parse_abre_o_banco_da_pasta_uma_vez(tjsp, tmp_path, mocker):
    """As tabelas saem de uma leitura do banco (``tabelas_da_retomada``), e não de uma por tabela."""
    _registrar(CNJ)
    pasta = tjsp.cpopg_download([CNJ], retomada=tmp_path / "retomada")
    validar = mocker.spy(retomada, "_banco_para_ler")
    tabelas = tjsp.cpopg_parse(pasta)
    assert validar.call_count == 1
    assert list(tabelas) == TABELAS
