"""Contratos offline do inteiro teor do TJPB (``baixar_acordao`` e ``baixar_acordaos``).

A API responde HTTP 200 também ao id que não conhece, com ``"found": false``
(samples ``cjsg/documento_*.json``, de 24/12/2026).
"""

import json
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
from juscraper.courts.tjpb.acordao import DocumentoIndisponivelError
from juscraper.courts.tjpb.download import CLASSES_URL, SEARCH_URL
from tests._helpers import load_sample
from tests.tjpb._acordao_contract import ID_ACORDAO, ID_INEXISTENTE, ID_MONOCRATICA, documento, registrar, tabela
from tests.tjpb._helpers import add_get_classes

pytestmark = pytest.mark.usefixtures("pausas")

ARQUIVO = f"{ID_ACORDAO}-b0326d53.html"
OUTRO = "AZYsPDrYEuDQsCBjfIGY"
URL = "https://pje-jurisprudencia.tjpb.jus.br/api/jurisprudencia/view/"


def _tjpb():
    return jus.scraper("tjpb")


def _com_texto(valor: object) -> dict:
    dados = documento("acordao")
    dados["_source"]["inteiro_teor"] = valor
    return dados


def _registrar_desafio(url: str, metodo: str = responses.GET) -> None:
    responses.add(
        metodo, url, body="Just a moment...", status=403,
        headers={"cf-mitigated": "challenge", "cf-ray": "a6f22ee33956b898-GRU"},
    )


def _linhas(caminho: str) -> list[str]:
    return (html_para_texto(Path(caminho).read_text(encoding="utf-8")) or "").splitlines()


@responses.activate
def test_acordao_e_gravado_como_o_portal_o_manda_e_vai_ate_a_assinatura(tmp_path):
    registrar(ID_ACORDAO)

    caminho = _tjpb().baixar_acordao(ID_ACORDAO, diretorio=tmp_path)

    assert Path(caminho) == tmp_path / "acordaos" / ARQUIVO
    gravado = Path(caminho).read_bytes().decode("utf-8")
    assert gravado == '<!DOCTYPE html>\n<meta charset="utf-8">\n' + documento("acordao")["_source"]["inteiro_teor"]
    linhas = _linhas(caminho)
    assert linhas[0] == "Processo nº: 0803201-29.2015.8.15.0751"
    assert {"ACÓRDÃO", "RELATÓRIO", "É como voto."} <= set(linhas)
    assert linhas[-2:] == ["RITA DE CÁSSIA MARTINS ANDRADE", "Relatora"]
    assert len(responses.calls) == 1  # sem o GET do token da busca


@responses.activate
def test_monocratica_traz_a_decisao_e_nao_o_acordao_da_ementa(tmp_path):
    """O registro da monocrática repete a ementa e a data do acórdão do processo; o texto é o dela."""
    acordao, monocratica = documento("acordao")["_source"], documento("monocratica")["_source"]
    assert monocratica["ementa"] == acordao["ementa"]
    assert monocratica["dt_ementa"] == acordao["dt_ementa"] == "23/08/2024"
    assert monocratica["dt_teor"] == "26/04/2024"
    registrar(ID_MONOCRATICA, documento("monocratica"))

    linhas = _linhas(_tjpb().baixar_acordao(ID_MONOCRATICA, diretorio=tmp_path))

    assert "DECISÃO" in linhas
    assert linhas[-3:] == ["João Pessoa, 26 de abril de 2024.", "TULIA GOMES DE SOUZA NEVES", "RELATORA"]


@pytest.mark.parametrize(
    ("corpo", "erro"),
    [
        ({**documento("inexistente"), "_id": ID_ACORDAO}, DocumentoIndisponivelError),
        (_com_texto(None), DocumentoIndisponivelError),
        (_com_texto("<p>&nbsp;</p>"), DocumentoIndisponivelError),
        (documento("monocratica"), PaginaInesperadaError),
        ({"_id": ID_ACORDAO, "found": True, "_source": {"ementa": "x"}}, PaginaInesperadaError),
        ({"_id": ID_ACORDAO, "found": True}, PaginaInesperadaError),
        ({}, PaginaInesperadaError),
    ],
    ids=["inexistente", "texto-nulo", "texto-em-branco", "outro-documento", "sem-o-campo", "sem-registro", "vazio"],
)
@responses.activate
def test_resposta_sem_o_texto_levanta_e_nao_grava(tmp_path, corpo, erro):
    registrar(ID_ACORDAO, corpo)

    with pytest.raises(erro, match=ID_ACORDAO):
        _tjpb().baixar_acordao(ID_ACORDAO, diretorio=tmp_path)

    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_decisao_so_com_imagem_e_gravada(tmp_path):
    registrar(ID_ACORDAO, _com_texto('<p><img src="data:image/png;base64,AAAA"></p>'))

    assert "<img" in Path(_tjpb().baixar_acordao(ID_ACORDAO, diretorio=tmp_path)).read_text(encoding="utf-8")


@responses.activate
def test_ids_que_so_diferem_na_caixa_vao_para_arquivos_diferentes(tmp_path):
    """No macOS e no Windows, ``...IGY.html`` e ``...IGy.html`` seriam o mesmo arquivo."""
    gemeo = f"{OUTRO[:-1]}y"
    registrar(OUTRO, {**_com_texto("<p>um</p>"), "_id": OUTRO})
    registrar(gemeo, {**_com_texto("<p>dois</p>"), "_id": gemeo})

    df = _tjpb().baixar_acordaos(tabela(OUTRO, gemeo), diretorio=tmp_path)

    assert [_linhas(caminho) for caminho in df["caminho_acordao"]] == [["um"], ["dois"]]
    assert df["caminho_acordao"].str.lower().nunique() == 2


@pytest.mark.parametrize("no_token", [True, False], ids=["token", "busca"])
@responses.activate
def test_desafio_do_cloudflare_na_busca_levanta_o_bloqueio(no_token):
    if no_token:
        _registrar_desafio(CLASSES_URL)
    else:
        add_get_classes()
        _registrar_desafio(SEARCH_URL, responses.POST)

    with pytest.raises(BotChallengeBlockedError, match="Cloudflare do TJPB"):
        _tjpb().cjsg("dano moral", paginas=1)

    assert len(responses.calls) == (1 if no_token else 2)


@responses.activate
def test_desafio_do_cloudflare_levanta_sem_nova_tentativa(tmp_path):
    _registrar_desafio(f"{URL}{ID_ACORDAO}")

    with pytest.raises(BotChallengeBlockedError, match="navegador que executa JavaScript") as erro:
        _tjpb().baixar_acordao(ID_ACORDAO, diretorio=tmp_path)

    assert (erro.value.bot_manager, erro.value.reference) == ("Cloudflare", "a6f22ee33956b898-GRU")
    assert "HTTP 403" in str(erro.value)
    assert len(responses.calls) == 1


@pytest.mark.parametrize("valor", ["", "  ", ID_ACORDAO[:-1], f"{ID_ACORDAO}0", "../../../../etc/passwd", None, 1.5])
@responses.activate
def test_id_fora_da_forma_levanta_sem_pedido(tmp_path, valor):
    with pytest.raises(EntradaInvalidaError, match="id_documento do cjsg"):
        _tjpb().baixar_acordao(valor, diretorio=tmp_path)

    assert len(responses.calls) == 0


@responses.activate
def test_documento_ja_baixado_volta_sem_pedido(tmp_path):
    destino = tmp_path / "acordaos" / ARQUIVO
    destino.parent.mkdir()
    destino.write_text("<p>texto</p>", encoding="utf-8")

    assert _tjpb().baixar_acordao(f" {ID_ACORDAO} ", diretorio=tmp_path) == str(destino)
    assert len(responses.calls) == 0


@responses.activate
def test_sem_diretorio_grava_no_download_path(tmp_path):
    registrar(ID_ACORDAO)

    caminho = jus.scraper("tjpb", download_path=str(tmp_path)).baixar_acordao(ID_ACORDAO)

    assert Path(caminho) == tmp_path / "acordaos" / ARQUIVO


@responses.activate
def test_lote_uma_linha_por_documento_com_o_motivo_e_a_pausa(pausas, tmp_path):
    registrar(ID_ACORDAO)
    registrar(ID_INEXISTENTE, documento("inexistente"))
    registrar(OUTRO, {})

    with pytest.warns(UserWarning, match="3 download") as avisos:
        df = _tjpb().baixar_acordaos(tabela(ID_ACORDAO, None, ID_INEXISTENTE, OUTRO), diretorio=tmp_path)

    assert list(df.columns) == ["processo", "id_documento", "caminho_acordao", "motivo_falha"]
    assert list(df["motivo_falha"]) == [
        None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, MOTIVO_RESPOSTA_INESPERADA
    ]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / ARQUIVO)
    assert df.loc[1:, "caminho_acordao"].isna().all()
    assert "o portal não tem o inteiro teor" in str(avisos[0].message)
    assert pausas == [1.0, 1.0]


@responses.activate
def test_lote_o_desafio_do_cloudflare_encerra_o_lote(tmp_path):
    registrar(ID_ACORDAO)
    _registrar_desafio(f"{URL}{OUTRO}")

    with pytest.warns(UserWarning, match=MOTIVO_BLOQUEIO_ANTI_BOT):
        df = _tjpb().baixar_acordaos(tabela(ID_ACORDAO, OUTRO, ID_MONOCRATICA), diretorio=tmp_path)

    assert list(df["motivo_falha"]) == [None, MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_BLOQUEIO_ANTI_BOT]
    assert len(responses.calls) == 2


@responses.activate
def test_lote_le_a_saida_do_cjsg(tmp_path):
    """A primeira linha da busca leva ao acórdão do mesmo processo, com a ementa que a busca cortou."""
    cjsg = _tjpb().cjsg_parse([json.loads(load_sample("tjpb", "cjsg/results_normal_page_01.json"))]).head(1)
    registrar(ID_ACORDAO)

    df = _tjpb().baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df["motivo_falha"].isna().all()
    assert _linhas(df.loc[0, "caminho_acordao"])[0] == f"Processo nº: {df.loc[0, 'processo']}"
