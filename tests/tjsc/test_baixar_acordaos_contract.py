"""Contratos offline do inteiro teor do TJSC (``baixar_acordaos``).

O id de 30 dígitos (eproc) vai a ``download_inteiro_teor``, e o de 7 (sistemas
anteriores), a ``tj_sc@jurisprudenciaInteiroTeor/inteiroTeor``. O portal
responde sempre HTTP 200: o documento, a página "Conteúdo Indisponível" ou a
de erro (samples ``cjsg/documento_*.html``, de 24/12/2026).
"""

import re
from pathlib import Path

import pytest
import responses

import juscraper as jus
from juscraper.common.texto import html_para_texto
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    EntradaInvalidaError,
)
from juscraper.courts.tjsc.acordao import DocumentoIndisponivelError
from juscraper.courts.tjsc.parse import cjsg_parse_manager
from tests._baixar_um import baixar_um
from tests._helpers import load_sample
from tests.tjsc._acordao_contract import (
    ACAO_ANTERIOR,
    ACAO_DO_EPROC,
    ID_ACORDAO,
    ID_ANTIGO,
    documento,
    registrar,
    tabela,
)

pytestmark = pytest.mark.usefixtures("pausas")

OUTRO = "321794595646721337597328499283"
TERCEIRO = "321794595646721337597327768528"
CAPTCHA = "<html><body><h1>Verificação de segurança</h1><img src='captcha'></body></html>"
# O título da página que recusou todos os pedidos em 24/12/2026, com HTTP 298.
BLOQUEIO = (
    b"<!DOCTYPE html><html><head><title>Tribunal de Justi&ccedil;a de Santa Catarina - "
    b"Bloqueio tempor&aacute;rio do portal institucional</title></head><body><p>Prezado(a)</p></body></html>"
)


def _tjsc():
    return jus.scraper("tjsc")


def _texto(nome: str) -> str:
    return html_para_texto(documento(nome).decode("latin-1")) or ""


@pytest.mark.parametrize(
    ("id_jurisprudencia", "acao", "sample"),
    [(ID_ACORDAO, ACAO_DO_EPROC, "acordao"), (ID_ANTIGO, ACAO_ANTERIOR, "antigo")],
    ids=["eproc", "sistema-anterior"],
)
@responses.activate
def test_documento_sai_da_rota_do_id_e_e_gravado_como_veio(tmp_path, id_jurisprudencia, acao, sample):
    registrar(id_jurisprudencia, documento(sample), acao)

    caminho = baixar_um(_tjsc().baixar_acordaos, tmp_path, id_jurisprudencia=id_jurisprudencia)

    assert Path(caminho) == tmp_path / "acordaos" / f"{id_jurisprudencia}.html"
    assert Path(caminho).read_bytes() == documento(sample)
    assert len(responses.calls) == 1


@responses.activate
def test_documento_antigo_de_paragrafo_sem_atributo_e_documento(tmp_path):
    """Acórdãos de 2006 (3068475, 3070555 e 3068138, em 24/12/2026) vêm com ``<p>``, sem o ``align``."""
    corpo = documento("antigo").replace(b'<p align="justify">', b"<p>")
    registrar(ID_ANTIGO, corpo, ACAO_ANTERIOR)

    assert Path(baixar_um(_tjsc().baixar_acordaos, tmp_path, id_jurisprudencia=ID_ANTIGO)).read_bytes() == corpo


@pytest.mark.parametrize(
    "sample",
    [
        "results_normal_page_01", "results_normal_page_02", "single_page", "processo_sufixo_sc", "processo_sem_link",
        "monocratica",
    ],
)
def test_tamanho_do_id_diz_a_rota_que_o_portal_usa(sample):
    """Em cada resultado, o link do portal leva o id de 30 dígitos à rota do eproc, e o de 7 à anterior."""
    pagina = load_sample("tjsc", f"cjsg/{sample}.html", encoding="latin-1")
    links = re.findall(r'data-link="externo_controlador\.php\?acao=([^"&]+)&[^"]*?id_jurisprudencia=(\d+)', pagina)

    assert [id_ for _, id_ in links] == cjsg_parse_manager([pagina])["id_jurisprudencia"].tolist()
    assert all(acao == (ACAO_DO_EPROC if len(id_) == 30 else ACAO_ANTERIOR) for acao, id_ in links)


def test_acordao_vai_do_relatorio_ao_extrato_da_ata():
    """O texto que a busca corta em ``decisao`` está inteiro no documento, até a assinatura da secretaria."""
    linhas = _texto("acordao").splitlines()
    df = cjsg_parse_manager([load_sample("tjsc", "cjsg/results_normal_page_01.html", encoding="latin-1")])
    linha = df.iloc[0].to_dict()

    assert linha["id_jurisprudencia"] == ID_ACORDAO
    assert {"RELATÓRIO", "VOTO", "EMENTA", "ACÓRDÃO", "Secretária"} <= set(linhas)
    assert set(linha["ementa"].splitlines()) <= set(linhas)
    assert linha["decisao"] in linhas
    assert linhas[-1] == "Identificações de pessoas físicas foram ocultadas"


def test_monocratica_vai_ate_a_assinatura_e_a_busca_ja_traz_o_texto():
    """Na monocrática, a ``decisao`` da busca é a decisão, do primeiro ao último parágrafo antes da assinatura."""
    linhas = _texto("monocratica").splitlines()
    df = cjsg_parse_manager([load_sample("tjsc", "cjsg/monocratica.html", encoding="latin-1")])
    decisao = str(df.loc[0, "decisao"]).splitlines()

    assert df["tipo_documento"].tolist() == ["Decisões Monocráticas do Tribunal de Justiça"]
    inicio, fim = linhas.index(decisao[0]), linhas.index(decisao[-1])
    assert fim - inicio == len(decisao) - 1
    assert linhas[inicio - 1] == "DESPACHO/DECISÃO"
    assert linhas[fim + 1].startswith("Documento eletrônico assinado por ANTONIO AUGUSTO BAGGIO E UBALDO")


def test_documento_antigo_vai_ate_a_assinatura():
    assert _texto("antigo").splitlines()[-4:] == [
        "Florianópolis, 24 de fevereiro de 2010.",
        "Cláudio Valdyr Helfenstein",
        "Relator",
        "Gabinete Des. Cláudio Valdyr Helfenstein",
    ]


@pytest.mark.parametrize(
    ("corpo", "erro"),
    [
        (documento("indisponivel"), DocumentoIndisponivelError),
        (documento("erro"), PaginaInesperadaError),
        (b"", PaginaInesperadaError),
        (b"<b>Fatal error</b>: Out of memory", PaginaInesperadaError),
        (b"<script></script>" + CAPTCHA.encode("latin-1"), BotChallengeBlockedError),
        (CAPTCHA.encode("latin-1"), BotChallengeBlockedError),
        (CAPTCHA.encode(), BotChallengeBlockedError),
        (BLOQUEIO, BotChallengeBlockedError),
    ],
    ids=[
        "indisponivel", "erro", "vazio", "trecho-de-erro", "captcha-com-script", "captcha-latin1", "captcha-utf8",
        "bloqueio-temporario",
    ],
)
@pytest.mark.parametrize(
    ("id_jurisprudencia", "acao"), [(ID_ACORDAO, ACAO_DO_EPROC), (ID_ANTIGO, ACAO_ANTERIOR)], ids=["eproc", "anterior"]
)
@responses.activate
def test_resposta_sem_o_documento_levanta_e_nao_grava(tmp_path, id_jurisprudencia, acao, corpo, erro):
    registrar(id_jurisprudencia, corpo, acao)

    with pytest.raises(erro, match=id_jurisprudencia):
        baixar_um(_tjsc().baixar_acordaos, tmp_path, id_jurisprudencia=id_jurisprudencia)

    assert not (tmp_path / "acordaos").exists()


@pytest.mark.parametrize("valor", ["", "  ", "abc", ID_ACORDAO[:-1], f"{ID_ACORDAO}0", float(ID_ACORDAO), None, True])
@responses.activate
def test_id_fora_da_forma_levanta_sem_pedido(tmp_path, valor):
    """O id de 30 dígitos lido de CSV como número perde dígitos: é recusado, com a saída na mensagem."""
    with pytest.raises(EntradaInvalidaError, match="dtype="):
        baixar_um(_tjsc().baixar_acordaos, tmp_path, id_jurisprudencia=valor)

    assert len(responses.calls) == 0


@responses.activate
def test_documento_ja_baixado_volta_sem_pedido(tmp_path):
    destino = tmp_path / "acordaos" / f"{ID_ACORDAO}.html"
    destino.parent.mkdir()
    destino.write_bytes(documento("acordao"))

    assert baixar_um(_tjsc().baixar_acordaos, tmp_path, id_jurisprudencia=f" {ID_ACORDAO} ") == str(destino)
    assert len(responses.calls) == 0


@responses.activate
def test_lote_uma_linha_por_documento_com_o_motivo_e_a_pausa(pausas, tmp_path):
    registrar(ID_ACORDAO)
    registrar(OUTRO, documento("indisponivel"))
    registrar(TERCEIRO, documento("erro"))

    with pytest.warns(UserWarning, match="3 download") as avisos:
        df = _tjsc().baixar_acordaos(tabela(ID_ACORDAO, None, OUTRO, TERCEIRO), diretorio=tmp_path)

    assert list(df.columns) == ["processo", "id_jurisprudencia", "caminho_acordao", "motivo_falha"]
    assert list(df["motivo_falha"]) == [
        None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, MOTIVO_RESPOSTA_INESPERADA
    ]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{ID_ACORDAO}.html")
    assert df.loc[1:, "caminho_acordao"].isna().all()
    assert "Conteúdo Indisponível" in str(avisos[0].message)
    assert pausas == [1.0, 1.0]


@pytest.mark.parametrize("barreira", [CAPTCHA.encode("latin-1"), BLOQUEIO], ids=["captcha", "bloqueio-temporario"])
@responses.activate
def test_lote_a_barreira_do_portal_encerra_o_lote(tmp_path, barreira):
    registrar(ID_ACORDAO)
    registrar(OUTRO, barreira)

    with pytest.warns(UserWarning, match=MOTIVO_BLOQUEIO_ANTI_BOT):
        df = _tjsc().baixar_acordaos(tabela(ID_ACORDAO, OUTRO, TERCEIRO), diretorio=tmp_path)

    assert list(df["motivo_falha"]) == [None, MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_BLOQUEIO_ANTI_BOT]
    assert len(responses.calls) == 2


@responses.activate
def test_lote_le_a_saida_do_cjsg(tmp_path):
    """A tabela do ``cjsg`` entra como veio, com todas as colunas, e ganha as duas do lote."""
    pagina = load_sample("tjsc", "cjsg/results_normal_page_01.html", encoding="latin-1")
    cjsg = cjsg_parse_manager([pagina]).head(1)
    registrar(ID_ACORDAO)

    df = _tjsc().baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df["motivo_falha"].isna().all()
