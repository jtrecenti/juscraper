"""Contratos offline do inteiro teor do TJBA (``baixar_acordaos``)."""
import json
from pathlib import Path

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import (
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    EntradaInvalidaError,
)
from juscraper.courts.tjba.acordao import DocumentoNaoEncontradoError
from tests._baixar_um import baixar_um
from tests._helpers import load_sample
from tests.tjba._acordao_contract import HASH_PJE, HASH_PROJUDI, documento, registrar, tabela

pytestmark = pytest.mark.usefixtures("pausas")

TERCEIRO = "1f819970-0329-3fe8-8c14-8d8f992223b4"
PDF = b"%PDF-1.2\r\n%resto"
DOC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1resto"


def _tjba():
    return jus.scraper("tjba")


@pytest.mark.parametrize(
    ("corpo", "content_type", "extensao"),
    [
        (documento("pje"), "text/html", ".html"),
        (documento("projudi"), "text/html", ".html"),
        (PDF, "application/pdf", ".pdf"),
        (DOC, "application/msword", ".doc"),
    ],
    ids=["pje", "projudi", "pdf", "doc"],
)
@responses.activate
def test_documento_e_gravado_como_veio_e_nao_e_pedido_de_novo(tmp_path, corpo, content_type, extensao):
    registrar(HASH_PJE, corpo, content_type=content_type)
    tjba = _tjba()

    caminho = baixar_um(tjba.baixar_acordaos, tmp_path, hash=f" {HASH_PJE} ")

    assert Path(caminho) == tmp_path / "acordaos" / f"{HASH_PJE}{extensao}"
    assert Path(caminho).read_bytes() == corpo
    assert baixar_um(tjba.baixar_acordaos, tmp_path, hash=HASH_PJE) == caminho
    assert len(responses.calls) == 1


@pytest.mark.parametrize(
    ("corpo", "content_type"),
    [
        (b"", "text/html"),
        (b" \n", "text/html"),
        (b"<html><head><title>Request Rejected</title></head></html>", "text/html"),
        (b'<html><body class="tribunal">Servico temporariamente indisponivel</body></html>', "text/html"),
        (b'{"erro": 1}', "application/json"),
        (b"<p>PDF que veio cortado</p>", "application/pdf"),
    ],
    ids=["vazio", "espacos", "pagina-de-erro", "erro-sem-titulo", "json", "pdf-sem-cabecalho"],
)
@responses.activate
def test_resposta_que_nao_e_o_documento_levanta_e_nao_grava(tmp_path, corpo, content_type):
    registrar(HASH_PJE, corpo, content_type=content_type)

    with pytest.raises(PaginaInesperadaError, match=HASH_PJE):
        baixar_um(_tjba().baixar_acordaos, tmp_path, hash=HASH_PJE)

    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_hash_que_o_portal_nao_conhece_nao_e_pedido_de_novo(tmp_path):
    registrar(HASH_PJE, b"", status=404)

    with pytest.raises(DocumentoNaoEncontradoError, match=HASH_PJE) as erro:
        baixar_um(_tjba().baixar_acordaos, tmp_path, hash=HASH_PJE)

    assert erro.value.hash == HASH_PJE
    assert len(responses.calls) == 1


@responses.activate
def test_404_com_pagina_nao_diz_que_o_documento_falta(tmp_path):
    registrar(HASH_PJE, b"<html><body>404 Not Found</body></html>", status=404)

    with pytest.warns(UserWarning, match="1 download"):
        df = _tjba().baixar_acordaos(tabela(HASH_PJE), diretorio=tmp_path)

    assert list(df["motivo_falha"]) == ["http_404"]


@pytest.mark.parametrize("valor", [None, float("nan"), "", "abc", HASH_PJE[:-1], f"../{HASH_PJE}", 123])
@responses.activate
def test_hash_fora_da_forma_levanta_sem_pedido(tmp_path, valor):
    with pytest.raises(EntradaInvalidaError, match="monocráticas do PJe"):
        baixar_um(_tjba().baixar_acordaos, tmp_path, hash=valor)

    assert len(responses.calls) == 0


@responses.activate
def test_lote_uma_linha_por_decisao_com_o_motivo_e_a_pausa(pausas, tmp_path):
    registrar(HASH_PJE)
    registrar(HASH_PROJUDI, b"", status=404)
    registrar(TERCEIRO, b"")

    with pytest.warns(UserWarning, match="3 download") as avisos:
        df = _tjba().baixar_acordaos(tabela(HASH_PJE, None, HASH_PROJUDI, TERCEIRO, HASH_PJE), diretorio=tmp_path)

    destino = str(tmp_path / "acordaos" / f"{HASH_PJE}.html")
    assert list(df["motivo_falha"]) == [
        None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, MOTIVO_RESPOSTA_INESPERADA, None
    ]
    assert df["caminho_acordao"].tolist() == [destino, None, None, None, destino]
    assert "o portal não tem inteiro teor" in str(avisos[0].message)
    assert pausas == [1.0, 1.0]


@responses.activate
def test_lote_le_a_saida_do_cjsg(tmp_path):
    registrar(HASH_PJE)
    tjba = _tjba()
    cjsg = tjba.cjsg_parse([json.loads(load_sample("tjba", "cjsg/decisao_pje.json"))])

    df = tjba.baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df["motivo_falha"].isna().all()
