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
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.common.cnj import clean_cnj
from juscraper.common.identidade import impressao_dos_itens
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.core.failures import notas_do_erro
from juscraper.courts._esaj import cpopg as cpopg_esaj
from juscraper.courts._esaj import cpopg_parse
from juscraper.courts._esaj.falhas_processo import com_linhas_de_falha
from juscraper.utils.pagination import pasta as modulo_da_pasta
from tests._esaj._cpopg import TABELAS
from tests._helpers import (
    PDF_FALSO,
    chamadas_para,
    gravar_meta_da_retomada,
    meta_da_retomada,
    params_enviados,
)
from tests.tjsp._cpopg_contract import (
    CNJ,
    CNJ_INCIDENTE,
    CNJ_INEXISTENTE,
    ESAJ,
    registrar_sem_informacoes,
)
from tests.tjsp._cpopg_documentos_contract import (
    PUBLICOS,
    ROTA_DOCUMENTO,
    _registrar_documento,
    _registrar_processo,
)
from tests.tjsp._cpopg_retomada_contract import IDS, _consultados, _registrar, _sem_caminhos
from tests.tjsp._pasta_do_composto import pastas_da_chamada


@pytest.fixture
def tjsp(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjsp", download_path=str(tmp_path / "download"), sleep_time=0)


def _motivos_do_banco(pasta: Path) -> list[str | None]:
    with contextlib.closing(sqlite3.connect(pasta / modulo_da_pasta.BANCO)) as con:
        return [
            linha[0]
            for linha in con.execute("SELECT motivo FROM unidades WHERE ordem_tabela = 0 ORDER BY numero").fetchall()
        ]


@responses.activate
def test_sem_movimentacoes_e_outra_busca_recusada_antes_de_pedir(tjsp, tmp_path):
    for cnj in IDS:
        _registrar(cnj)
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match="nao_encontrado"):
        tjsp.cpopg(IDS, retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="baixar_movimentacoes"):
        tjsp.cpopg(IDS, retomada=pasta, baixar_movimentacoes=False)
    assert not responses.calls


#: A busca que a 0.7.0 gravava na pasta de ``cpopg(["123"], retomada=...)`` e de ``cposg``, com ``method``:
#: uma cópia fixa, e não derivada da busca de hoje, porque a pasta daquela versão não muda.
BUSCA_DA_0_7_0: dict[str, dict[str, object]] = {
    "cpopg": {
        "id_cnj": impressao_dos_itens(["123"]), "baixar_movimentacoes": True, "download_pecas": False,
        "diretorio": None, "paginas": None, "method": "html",
    },
    "cposg": {"id_cnj": impressao_dos_itens(["123"]), "paginas": None, "method": "html"},
}


@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
def test_pasta_gravada_com_method_pela_0_7_0_continua_retomando(tjsp, tmp_path, metodo):
    """``method`` saiu da API e da identidade nova, e a pasta da 0.7.0, com ``method="html"``, segue retomando."""
    pasta = tmp_path / metodo
    with pytest.warns(UserWarning, match="entrada_invalida"):
        getattr(tjsp, metodo)(["123"], retomada=pasta)
    assert "method" not in meta_da_retomada(pasta, "identidade")["busca"]

    def gravar_busca(busca: dict[str, object]) -> None:
        gravar_meta_da_retomada(pasta, "identidade", {"tribunal": "TJSP", "metodo": metodo, "busca": busca})

    gravar_busca(BUSCA_DA_0_7_0[metodo])
    with pytest.warns(UserWarning, match="entrada_invalida"):
        getattr(tjsp, metodo)(["123"], retomada=pasta)

    # Só o valor que a 0.7.0 aceitava sai da busca gravada.
    gravar_busca({**BUSCA_DA_0_7_0[metodo], "method": "api"})
    with pytest.raises(PastaRecusadaError, match="parâmetros que diferem: method"):
        getattr(tjsp, metodo)(["123"], retomada=pasta)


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


@pytest.mark.parametrize("falha", ["sem_o_processo", "sem_conexao"])
@responses.activate
def test_consulta_refeita_pela_peca_que_falhou_sem_o_processo_mantem_as_tabelas(tjsp, tmp_path, falha):
    """O processo gravado com a peça de motivo passageiro, refeito sem o processo, mantém as oito tabelas gravadas.

    Antes, a consulta refeita que falhava ou não achava o processo (``nao_encontrado``, definitivo) gravava só a linha
    de falha em ``basicos``: as tabelas do processo se perdiam, e o PDF que faltava não era mais pedido.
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

    responses.reset()
    if falha == "sem_o_processo":
        registrar_sem_informacoes(CNJ_INCIDENTE)
    with pytest.warns(UserWarning, match=f"consulta refeita voltou sem os dados de 1 item.*{CNJ_INCIDENTE}"):
        mantida = tjsp.cpopg(CNJ_INCIDENTE, download_pecas=True, diretorio=diretorio, retomada=pasta)
    for nome, tabela in primeira.items():
        pd.testing.assert_frame_equal(mantida[nome], tabela)
    assert _motivos_do_banco(pasta) == ["http_500"]

    responses.reset()
    _registrar_processo()
    _registrar_documento(PUBLICOS[1])
    retomado = tjsp.cpopg(CNJ_INCIDENTE, download_pecas=True, diretorio=diretorio, retomada=pasta)
    assert sorted(Path(c).stem for c in retomado["movimentacoes"]["caminho_documento"].dropna().unique()) == sorted(
        PUBLICOS
    )
    assert _motivos_do_banco(pasta) == [None]


@responses.activate
def test_consulta_refeita_sem_pecas_mantem_o_processo_lido_em_parte(tjsp, tmp_path, mocker):
    """Sem ``download_pecas``, o processo gravado com os dados e um arquivo recusado, refeito sem conexão, fica.

    O arquivo recusado (o incidente que o parse não lê) deixa ``resposta_inesperada``, motivo passageiro, no índice, e
    a retomada pede o processo de novo. Antes, a consulta refeita que falhava trocava as tabelas pela linha de falha.
    """
    _registrar(CNJ)
    ler = cpopg_esaj.tabelas_do_processo

    def com_um_arquivo_recusado(arquivos: list[Path], sem_arquivo: dict[str, str]) -> dict[str, pd.DataFrame]:
        tabelas = ler(arquivos, sem_arquivo)
        recusado = {"processo": CNJ, "motivo_falha": "resposta_inesperada"}
        return {**tabelas, "basicos": com_linhas_de_falha(tabelas["basicos"], [recusado])} if arquivos else tabelas

    mocker.patch.object(cpopg_esaj, "tabelas_do_processo", com_um_arquivo_recusado)
    pasta = tmp_path / "retomada"
    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        primeira = tjsp.cpopg([CNJ], retomada=pasta)
    assert _motivos_do_banco(pasta) == ["resposta_inesperada"]
    responses.reset()

    with (
        pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"),
        pytest.warns(UserWarning, match=f"consulta refeita voltou sem os dados de 1 item.*{CNJ}: conexao"),
    ):
        mantida = tjsp.cpopg([CNJ], retomada=pasta)

    assert len(responses.calls) > 0
    for nome, tabela in primeira.items():
        pd.testing.assert_frame_equal(mantida[nome], tabela)
    assert _motivos_do_banco(pasta) == ["resposta_inesperada"]


@responses.activate
def test_caminho_documento_vai_resolvido_para_a_pasta(tmp_path, monkeypatch, mocker):
    """O ``diretorio`` relativo grava o caminho absoluto: retomar de outra pasta corrente acha os PDFs gravados.

    Antes, ``caminho_documento`` guardava o caminho como veio, relativo à pasta corrente da coleta.
    """
    mocker.patch("time.sleep")
    _registrar_processo()
    for cd in PUBLICOS:
        _registrar_documento(cd)
    monkeypatch.chdir(tmp_path)
    retomada = tmp_path / "retomada"
    gravada = jus.scraper("tjsp", sleep_time=0).cpopg(
        CNJ_INCIDENTE, download_pecas=True, diretorio="pdfs", retomada=retomada,
    )
    caminhos = gravada["movimentacoes"]["caminho_documento"].dropna()
    assert len(caminhos) == len(PUBLICOS)
    assert all(Path(c).is_relative_to((tmp_path / "pdfs").resolve()) for c in caminhos)
    responses.reset()

    outra = tmp_path / "outra"
    outra.mkdir()
    monkeypatch.chdir(outra)
    retomado = jus.scraper("tjsp", sleep_time=0).cpopg(
        CNJ_INCIDENTE, download_pecas=True, diretorio=tmp_path / "pdfs", retomada=retomada,
    )
    assert not responses.calls
    pd.testing.assert_frame_equal(retomado["movimentacoes"], gravada["movimentacoes"])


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
    ler = cpopg_parse.linhas_do_html

    def quebrar_no_cnj(arquivo: Path) -> dict[str, list[dict]]:
        if clean_cnj(CNJ) in str(arquivo):
            raise erro
        return ler(arquivo)

    mocker.patch.object(cpopg_parse, "linhas_do_html", quebrar_no_cnj)


@responses.activate
def test_cpopg_parse_abre_o_banco_da_pasta_uma_vez(tjsp, tmp_path, mocker):
    """As tabelas saem de uma leitura do banco (``tabelas_da_retomada``), e não de uma por tabela."""
    _registrar(CNJ)
    pasta = tjsp.cpopg_download([CNJ], retomada=tmp_path / "retomada")
    validar = mocker.spy(modulo_da_pasta, "_pasta_para_ler")
    tabelas = tjsp.cpopg_parse(pasta)
    assert validar.call_count == 1
    assert list(tabelas) == TABELAS


@responses.activate
def test_pasta_gravada_antes_da_identidade_ganha_as_colunas_na_leitura(tjsp, tmp_path, mocker):
    """As tabelas gravadas sem ``id_cnj`` e ``cd_processo`` os ganham do ``file_path`` que guardam (#1467)."""
    for cnj in IDS:
        _registrar(cnj)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        esperado = tjsp.cpopg(IDS, retomada=tmp_path / "nova")
    ler = cpopg_esaj.tabelas_do_processo

    def sem_identidade(arquivos: list[Path], sem_arquivo: dict[str, str]) -> dict[str, pd.DataFrame]:
        return {n: t.drop(columns=["id_cnj", "cd_processo"]) for n, t in ler(arquivos, sem_arquivo).items()}

    mocker.patch.object(cpopg_esaj, "tabelas_do_processo", sem_identidade)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        antiga = tjsp.cpopg(IDS, retomada=tmp_path / "antiga")

    assert esperado["basicos"]["id_cnj"].tolist() == IDS
    assert esperado["basicos"]["cd_processo"].notna().tolist() == [False, False, True, True]
    for nome, tabela in _sem_caminhos(antiga).items():
        pd.testing.assert_frame_equal(tabela, _sem_caminhos(esperado)[nome])
