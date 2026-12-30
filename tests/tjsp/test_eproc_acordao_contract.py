"""Contratos offline do inteiro teor do eproc do TJSP (``baixar_acordaos``).

O portal responde HTTP 200 com o documento ou com a página de erro (samples
``cjsg/eproc_documento_*.html``, de 25/12/2026).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.common.texto import html_para_texto
from juscraper.core.exceptions import (
    BloqueioAntiBotWarning,
    BotChallengeBlockedError,
    ColetaParcialError,
    PaginaInesperadaError,
)
from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_RESPOSTA_INESPERADA,
    EntradaInvalidaError,
)
from juscraper.core.http import USER_AGENT_DO_JUSCRAPER
from tests._baixar_um import baixar_um
from tests.tjsp._eproc import responder
from tests.tjsp._eproc_acordao_contract import ID_ACORDAO, ID_COLEGIO, documento, registrar, tabela

pytestmark = pytest.mark.usefixtures("pausas")

DESCONHECIDO = "1" * 30
OUTRO = "611797338482474721964634186597"
PDF_DO_ESAJ = "https://esaj.tjsp.jus.br/cjsg/getArquivo.do"
BLOQUEIO = b"<html><body>Avi Vantage</body></html>"
MISTA = pd.DataFrame({
    "processo": ["p0", "p1"],
    "cd_acordao": ["123", None],
    "cd_foro": ["0", None],
    "id_jurisprudencia": [None, ID_ACORDAO],
    "fonte": ["esaj", "eproc"],
}, dtype=object)


def _tjsp():
    return jus.scraper("tjsp")


def _linhas(nome: str) -> list[str]:
    return (html_para_texto(documento(nome).decode("latin-1")) or "").splitlines()


@pytest.mark.parametrize(
    ("id_jurisprudencia", "sample"), [(ID_ACORDAO, "acordao"), (ID_COLEGIO, "colegio_recursal")]
)
@responses.activate
def test_documento_e_gravado_como_veio(tmp_path, id_jurisprudencia, sample):
    registrar(id_jurisprudencia, documento(sample))

    caminho = baixar_um(_tjsp().baixar_acordaos, tmp_path, id_jurisprudencia=id_jurisprudencia, fonte="eproc")

    assert Path(caminho) == tmp_path / "acordaos" / f"{id_jurisprudencia}.html"
    assert Path(caminho).read_bytes() == documento(sample)
    assert responses.calls[0].request.headers["User-Agent"] == USER_AGENT_DO_JUSCRAPER


@pytest.mark.parametrize(
    ("sample", "resultado", "numero"),
    [
        ("acordao", "nos termos do relatório, votos e notas de julgamento", "4129301-24.2026.8.26.0000"),
        ("colegio_recursal", "negar provimento, nos termos do relatório", "4019779-56.2026.8.26.0002"),
    ],
)
def test_acordao_vai_do_relatorio_ao_fim(sample, resultado, numero):
    """O relatório e o voto, que a busca não traz, e o resultado, que ela traz em ``decisao``, até a última linha."""
    linhas = _linhas(sample)

    assert [linha for linha in linhas if linha in ("RELATÓRIO", "VOTO", "EMENTA", "ACÓRDÃO")] == [
        "RELATÓRIO", "VOTO", "EMENTA", "ACÓRDÃO"
    ]
    assert any(resultado in linha for linha in linhas[linhas.index("ACÓRDÃO"):])
    assert any(numero in linha for linha in linhas)
    assert linhas[-1] == "Identificações de pessoas físicas foram ocultadas"


@pytest.mark.parametrize(
    "corpo", [documento("erro"), b"", b"<html><title>:: eproc ::</title></html>"], ids=["erro", "vazio", "inicial"]
)
@responses.activate
def test_resposta_sem_o_documento_levanta_e_nao_grava(tmp_path, corpo):
    registrar(DESCONHECIDO, corpo)

    with pytest.raises(PaginaInesperadaError, match=DESCONHECIDO):
        baixar_um(_tjsp().baixar_acordaos, tmp_path, id_jurisprudencia=DESCONHECIDO, fonte="eproc")

    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_bloqueio_do_portal_levanta(tmp_path):
    registrar(ID_ACORDAO, BLOQUEIO, status=403)

    with pytest.raises(BotChallengeBlockedError, match="Avi Vantage"):
        baixar_um(_tjsp().baixar_acordaos, tmp_path, id_jurisprudencia=ID_ACORDAO, fonte="eproc")


@pytest.mark.parametrize("valor", ["", "abc", ID_ACORDAO[:-1], f"{ID_ACORDAO}0", float(ID_ACORDAO), None, True])
@responses.activate
def test_id_fora_da_forma_levanta_sem_pedido(tmp_path, valor):
    with pytest.raises(EntradaInvalidaError, match="dtype="):
        baixar_um(_tjsp().baixar_acordaos, tmp_path, id_jurisprudencia=valor, fonte="eproc")

    assert len(responses.calls) == 0


@responses.activate
def test_documento_ja_baixado_volta_sem_pedido(tmp_path):
    destino = tmp_path / "acordaos" / f"{ID_ACORDAO}.html"
    destino.parent.mkdir()
    destino.write_bytes(documento("acordao"))

    assert baixar_um(
        _tjsp().baixar_acordaos, tmp_path, id_jurisprudencia=f" {ID_ACORDAO} ", fonte="eproc"
    ) == str(destino)
    assert len(responses.calls) == 0


@responses.activate
def test_lote_so_do_eproc_com_o_motivo_e_a_pausa(pausas, tmp_path):
    registrar(ID_ACORDAO)
    registrar(DESCONHECIDO, documento("erro"))

    # A coluna que o cjsg do eproc traz: o documento é achado pelo id, seja qual for o tipo.
    linhas = tabela(ID_ACORDAO, None, DESCONHECIDO).assign(tipo_decisao=["acordao", "monocratica", "acordao"])
    with pytest.warns(UserWarning, match="2 download"):
        df = _tjsp().baixar_acordaos(linhas, diretorio=tmp_path)

    assert list(df.columns) == [
        "processo", "id_jurisprudencia", "fonte", "tipo_decisao", "caminho_acordao", "motivo_falha",
    ]
    assert list(df["motivo_falha"]) == [None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_RESPOSTA_INESPERADA]
    assert df["caminho_acordao"].tolist() == [str(tmp_path / "acordaos" / f"{ID_ACORDAO}.html"), None, None]
    assert pausas == [3.0]


@responses.activate
def test_lote_le_a_saida_do_cjsg(tmp_path):
    responder("cjsg/eproc_texto_completo_acordao.html")
    tjsp = _tjsp()
    cjsg = tjsp.cjsg("x", fonte="eproc", data_julgamento_inicio="01/12/2026", data_julgamento_fim="01/12/2026")
    registrar(cjsg["id_jurisprudencia"].iloc[0])

    df = tjsp.baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df["motivo_falha"].isna().all()
    assert Path(df["caminho_acordao"].iloc[0]).read_bytes() == documento("acordao")


@responses.activate
def test_lote_das_duas_fontes_leva_cada_linha_a_sua_rota(tmp_path):
    responses.add(responses.GET, PDF_DO_ESAJ, body=b"%PDF-1.4", content_type="application/pdf")
    registrar(ID_ACORDAO)

    df = _tjsp().baixar_acordaos(MISTA, diretorio=tmp_path)

    pasta = tmp_path / "acordaos"
    assert df["caminho_acordao"].tolist() == [str(pasta / "123.pdf"), str(pasta / f"{ID_ACORDAO}.html")]
    assert df["motivo_falha"].isna().all()


@pytest.mark.parametrize("coluna", ["cd_acordao", "cd_foro", "id_jurisprudencia"])
@responses.activate
def test_lote_das_duas_fontes_exige_as_colunas_das_duas(coluna):
    with pytest.raises(ValueError, match=coluna):
        _tjsp().baixar_acordaos(MISTA.drop(columns=coluna))

    assert len(responses.calls) == 0


@responses.activate
def test_bloqueio_encerra_o_lote(tmp_path):
    registrar(ID_ACORDAO, BLOQUEIO, status=403)

    with pytest.warns(BloqueioAntiBotWarning, match="2 download"):
        df = _tjsp().baixar_acordaos(tabela(ID_ACORDAO, ID_COLEGIO), diretorio=tmp_path)

    assert list(df["motivo_falha"]) == [MOTIVO_BLOQUEIO_ANTI_BOT] * 2
    assert len(responses.calls) == 2  # o primeiro documento e a repetição dele


@responses.activate
def test_retomada_pede_so_o_que_faltou(tmp_path):
    registrar(ID_ACORDAO)
    registrar(ID_COLEGIO, BLOQUEIO, status=403)
    cjsg = tabela(ID_ACORDAO, ID_COLEGIO, OUTRO)
    argumentos = {"diretorio": tmp_path / "destino", "retomada": tmp_path / "pasta"}

    with pytest.raises(ColetaParcialError):
        _tjsp().baixar_acordaos(cjsg, **argumentos)
    responses.reset()
    registrar(ID_COLEGIO, documento("colegio_recursal"))
    registrar(OUTRO)
    df = _tjsp().baixar_acordaos(cjsg, **argumentos)

    assert df["motivo_falha"].isna().all()
    assert len(responses.calls) == 2


@responses.activate
def test_busca_do_eproc_sem_resultado_volta_com_as_mesmas_colunas(tmp_path):
    vazia = _tjsp().baixar_acordaos(tabela(), diretorio=tmp_path)

    assert list(vazia.columns) == [*tabela().columns, "caminho_acordao", "motivo_falha"]
    assert len(responses.calls) == 0
