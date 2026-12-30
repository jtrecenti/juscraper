"""Contratos offline do inteiro teor do TJTO (``baixar_acordaos``).

O botão "Inteiro Teor" leva ao ``documento.php?uuid=``, que devolve HTML
(ISO-8859-1) com os documentos do julgamento, cada um num ``<fieldset>``; o
``uuid`` que o portal não conhece volta HTTP 200 com o corpo vazio, e o
desafio do AWS WAF, HTTP 202 vazio (sondas de 24/12/2026). O documento é o
sample ``cjsg/documento_<uuid>.html``, do primeiro acórdão de
``cjsg/results_normal_page_01.html``.
"""

import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import responses

import juscraper as jus
from juscraper.common.texto import html_para_texto
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError, RetryExhaustedError
from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
)
from juscraper.courts.tjto.acordao import DocumentoNaoEncontradoError, UuidInvalidoError
from juscraper.courts.tjto.parse import cjsg_parse_manager
from tests._baixar_um import baixar_um
from tests._helpers import load_sample
from tests.tjto._acordao_contract import DOCUMENTO, UUID, registrar, tabela
from tests.tjto._cjsg_contract import _add_post

pytestmark = pytest.mark.usefixtures("pausas")

OUTRO = "a9a493e88b4575de7c18f6411c49348b"
TERCEIRO = "72cc322fd3fa8951141eee7e3cdd5e4d"


def _tjto():
    return jus.scraper("tjto")


@responses.activate
def test_documento_e_gravado_como_veio(tmp_path):
    registrar(UUID)

    caminho = baixar_um(_tjto().baixar_acordaos, tmp_path, uuid=UUID)

    assert Path(caminho) == tmp_path / "acordaos" / f"{UUID}.html"
    assert Path(caminho).read_bytes() == DOCUMENTO
    assert len(responses.calls) == 1


def test_documento_traz_o_voto_o_acordao_e_a_ementa_da_busca():
    """O inteiro teor tem o voto, o acórdão, o relatório e a ata, e a ementa que a busca traz."""
    texto = html_para_texto(DOCUMENTO.decode("latin-1")) or ""
    linhas = texto.splitlines()
    ementa = cjsg_parse_manager([load_sample("tjto", "cjsg/results_normal_page_01.html")]).set_index("uuid")
    doc = json.loads(load_sample("tjto", f"cjsg/ementa_{UUID}.json"))["response"]["docs"][0]

    assert {"VOTO", "ACÓRDÃO", "RELATÓRIO"} <= set(linhas)
    assert any(linha.startswith("EXTRATO DE ATA") for linha in linhas)
    # A primeira linha da ementa difere só no rótulo ("Ementa:" no voto, "EMENTA:" na busca).
    assert str(ementa.loc[UUID, "ementa"]).splitlines()[1] in linhas
    assert (html_para_texto(doc["ementa"]) or "").splitlines()[-1] in linhas


@pytest.mark.parametrize(
    ("corpo", "erro"),
    [(b"", DocumentoNaoEncontradoError), (b"<html><body>Sistema em manutencao</body></html>", PaginaInesperadaError)],
    ids=["uuid-desconhecido", "outra-pagina"],
)
@responses.activate
def test_resposta_sem_o_documento_levanta_e_nao_grava(tmp_path, corpo, erro):
    registrar(UUID, corpo=corpo)

    with pytest.raises(erro, match=UUID):
        baixar_um(_tjto().baixar_acordaos, tmp_path, uuid=UUID)

    assert not (tmp_path / "acordaos").exists()


@pytest.mark.parametrize("uuid", ["", "  ", "abc", f"{UUID}x", UUID.upper(), None, float("nan")])
@responses.activate
def test_uuid_fora_da_forma_levanta_sem_pedido(tmp_path, uuid):
    with pytest.raises(UuidInvalidoError):
        baixar_um(_tjto().baixar_acordaos, tmp_path, uuid=uuid)

    assert len(responses.calls) == 0


@responses.activate
def test_documento_ja_baixado_volta_sem_pedido(tmp_path):
    destino = tmp_path / "acordaos" / f"{UUID}.html"
    destino.parent.mkdir()
    destino.write_bytes(DOCUMENTO)

    assert baixar_um(_tjto().baixar_acordaos, tmp_path, uuid=f" {UUID} ") == str(destino)
    assert len(responses.calls) == 0


@responses.activate
def test_lote_uma_linha_por_documento_com_o_motivo_da_falha(tmp_path):
    registrar(UUID)
    registrar(OUTRO, corpo=b"")
    registrar(TERCEIRO, corpo=b"<html>erro</html>")

    with pytest.warns(UserWarning, match="3 download") as avisos:
        df = _tjto().baixar_acordaos(tabela(UUID, None, OUTRO, TERCEIRO), diretorio=tmp_path)

    assert list(df.columns) == ["processo", "uuid", "caminho_acordao", "motivo_falha"]
    assert list(df["motivo_falha"]) == [
        None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, MOTIVO_RESPOSTA_INESPERADA
    ]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{UUID}.html")
    assert df.loc[1:, "caminho_acordao"].isna().all()
    assert "documento.php respondeu sem documento" in str(avisos[0].message)
    assert len(responses.calls) == 3


@pytest.mark.parametrize(("sleep_time", "pausa"), [(1.0, 120), (300, 300)])
@responses.activate
def test_lote_espera_120_s_ou_sleep_time_maior_entre_os_documentos(pausas, tmp_path, sleep_time, pausa):
    """O WAF conta buscas e documentos juntos: 120 s entre os pedidos, mesmo com ``sleep_time`` menor."""
    for uuid in (UUID, OUTRO, TERCEIRO):
        registrar(uuid)

    jus.scraper("tjto", sleep_time=sleep_time).baixar_acordaos(tabela(UUID, OUTRO, TERCEIRO), diretorio=tmp_path)

    assert pausas == [pausa, pausa]


@responses.activate
def test_busca_e_documento_se_espacam_nos_dois_sentidos(pausas, tmp_path):
    """A busca conta como um pedido no intervalo do raspador: nem o documento sai colado nela, nem ela no documento."""
    _add_post("dano moral", start=0, sample_path="cjsg/results_normal_page_01.html")
    registrar(UUID)
    tjto = _tjto()

    tjto.cjsg("dano moral", paginas=1)
    baixar_um(tjto.baixar_acordaos, tmp_path, uuid=UUID)
    tjto.cjsg("dano moral", paginas=1)

    assert pausas == [120, 1.0]


@responses.activate
def test_falha_do_servidor_tem_uma_nova_tentativa_a_120_s(pausas, tmp_path):
    """Em segundos, a nova tentativa gastaria a cota do WAF, que conta cada pedido."""
    registrar(UUID, corpo=b"", status=503)

    with pytest.raises(RetryExhaustedError, match="after 2 attempts"):
        baixar_um(_tjto().baixar_acordaos, tmp_path, uuid=UUID)

    assert len(responses.calls) == 2
    assert pausas == [120]


@pytest.mark.parametrize("inicio", [b"\xef\xbb\xbf<fieldset>", b'\n  <FIELDSET class="doc">'], ids=["bom", "atributos"])
@responses.activate
def test_fieldset_com_bom_ou_atributos_e_documento(tmp_path, inicio):
    corpo = inicio + DOCUMENTO.lstrip().removeprefix(b"<fieldset>")
    registrar(UUID, corpo=corpo)

    assert Path(baixar_um(_tjto().baixar_acordaos, tmp_path, uuid=UUID)).read_bytes() == corpo


@pytest.mark.parametrize(
    "cabecalhos", [{"x-amzn-waf-action": "challenge"}, {}], ids=["desafio", "desafio-sem-cabecalho"]
)
@responses.activate
def test_lote_bloqueio_do_waf_encerra_o_lote(tmp_path, cabecalhos):
    registrar(UUID)
    registrar(OUTRO, corpo=b"", status=202, headers=cabecalhos)

    with pytest.warns(UserWarning, match=MOTIVO_BLOQUEIO_ANTI_BOT):
        df = _tjto().baixar_acordaos(tabela(UUID, OUTRO, TERCEIRO), diretorio=tmp_path)

    assert list(df["motivo_falha"]) == [None, MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_BLOQUEIO_ANTI_BOT]
    assert len(responses.calls) == 2


@responses.activate
def test_lote_com_retomada_baixa_so_o_que_falta(tmp_path):
    """O bloqueio grava a linha baixada; a retomada pede só a bloqueada e a seguinte."""
    pasta = tmp_path / "retomada"
    cjsg = tabela(UUID, OUTRO, TERCEIRO)
    registrar(UUID)
    registrar(OUTRO, corpo=b"", status=202)
    with pytest.raises(ColetaParcialError):
        _tjto().baixar_acordaos(cjsg, diretorio=tmp_path, retomada=pasta)

    responses.reset()
    registrar(OUTRO)
    registrar(TERCEIRO)
    df = _tjto().baixar_acordaos(cjsg, diretorio=tmp_path, retomada=pasta)

    pedidos = [parse_qs(urlsplit(str(call.request.url)).query)["uuid"][0] for call in responses.calls]
    assert pedidos == [OUTRO, TERCEIRO]
    assert df["motivo_falha"].isna().all()
    assert df["caminho_acordao"].notna().all()


@responses.activate
def test_lote_le_a_saida_do_cjsg(tmp_path):
    """A tabela do ``cjsg`` entra como veio, com todas as colunas, e ganha as duas do lote."""
    cjsg = cjsg_parse_manager([load_sample("tjto", "cjsg/results_normal_page_01.html")]).head(1)
    registrar(UUID)

    df = _tjto().baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{UUID}.html")
