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
import json
import sqlite3
from pathlib import Path

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.core.failures import notas_do_erro
from juscraper.courts._esaj import cpopg_parse
from juscraper.utils.cnj import clean_cnj
from juscraper.utils.pagination import retomada
from juscraper.utils.pagination._identidade import impressao_dos_itens
from tests._esaj._cpopg import TABELAS
from tests._helpers import PDF_FALSO, chamadas_para, params_enviados
from tests.tjsp._cpopg_contract import (
    CNJ,
    CNJ_INCIDENTE,
    CNJ_INEXISTENTE,
    ESAJ,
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
    with contextlib.closing(sqlite3.connect(pasta / "retomada.sqlite")) as con:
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


#: A busca que a 0.7.0 gravava na pasta de ``cpopg(["123"], retomada=...)`` e de ``cposg``, com ``method``.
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
    banco = pasta / "retomada.sqlite"
    with pytest.warns(UserWarning, match="entrada_invalida"):
        getattr(tjsp, metodo)(["123"], retomada=pasta)
    with contextlib.closing(sqlite3.connect(banco)) as con:
        gravada = json.loads(con.execute("SELECT valor FROM meta WHERE chave = 'identidade'").fetchone()[0])
    assert gravada["busca"] == {chave: valor for chave, valor in BUSCA_DA_0_7_0[metodo].items() if chave != "method"}

    def gravar_busca(busca: dict[str, object]) -> None:
        identidade = {"tribunal": "TJSP", "metodo": metodo, "busca": busca}
        with contextlib.closing(sqlite3.connect(banco)) as con, con:
            con.execute("UPDATE meta SET valor = ? WHERE chave = 'identidade'", (json.dumps(identidade),))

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
