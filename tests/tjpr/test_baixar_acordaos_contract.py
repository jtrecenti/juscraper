"""Contratos offline do arquivo das decisões do TJPR (``baixar_acordaos``).

O endereço do arquivo sai da página da decisão, e o portal serve um PDF ou, nas
decisões mais novas, um ZIP com um ou mais PDFs (sondas de 24/12/2026). As
páginas são respostas reais; o arquivo é fictício.
"""
from pathlib import Path

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_NAO_PDF,
)
from juscraper.courts.tjpr.inteiro_teor import (
    ArquivoIndisponivelError,
    ArquivoInesperadoError,
    IdDocumentoInvalidoError,
    url_da_decisao,
)
from juscraper.courts.tjpr.parse import cjsg_parse
from tests._baixar_um import baixar_um
from tests._helpers import PDF_FALSO, load_sample
from tests.tjpr._helpers import add_home, add_search_page
from tests.tjpr._inteiro_teor_contract import (
    ACORDAO,
    ARQUIVO_URL,
    EM_SEGREDO,
    MONOCRATICA,
    add_arquivo,
    add_decisao,
    add_selecionadas,
    tabela,
)

pytestmark = pytest.mark.usefixtures("pausas")

ZIP_FALSO = b"PK\x03\x04 corpo curto"
SEGREDO = "cjsg/decisao_em_segredo.html"


@pytest.mark.parametrize(("conteudo", "extensao"), [(PDF_FALSO, ".pdf"), (ZIP_FALSO, ".zip")], ids=["pdf", "zip"])
@responses.activate
def test_arquivo_e_gravado_como_veio(pausas, tmp_path, conteudo, extensao):
    add_decisao()
    add_arquivo(conteudo)
    tjpr = jus.scraper("tjpr", sleep_time=2)

    caminho = baixar_um(tjpr.baixar_acordaos, tmp_path, id_documento=MONOCRATICA)

    assert Path(caminho) == tmp_path / "acordaos" / f"{MONOCRATICA}{extensao}"
    assert Path(caminho).read_bytes() == conteudo
    assert str(responses.calls[1].request.url).startswith(f"{ARQUIVO_URL}?tjpr.url.crypto=")
    assert pausas == [2]
    # O arquivo já baixado, PDF ou ZIP, volta sem pedido.
    assert baixar_um(tjpr.baixar_acordaos, tmp_path, id_documento=f" {MONOCRATICA} ") == caminho
    assert len(responses.calls) == 2


@responses.activate
def test_sem_diretorio_grava_em_download_path(tmp_path):
    add_decisao()
    add_arquivo()

    caminho = baixar_um(jus.scraper("tjpr", download_path=str(tmp_path)).baixar_acordaos, id_documento=MONOCRATICA)

    assert Path(caminho).parent == tmp_path / "acordaos"


@pytest.mark.parametrize(("resposta", "erro"), [
    ({"sample": SEGREDO}, ArquivoIndisponivelError),
    ({"body": "<html>0 registro(s) encontrado(s)</html>"}, ArquivoIndisponivelError),
    ({"body": "<html>Sistema em manutenção</html>"}, PaginaInesperadaError),
], ids=["em-segredo", "id-desconhecido", "outra-pagina"])
@responses.activate
def test_decisao_sem_arquivo_levanta(tmp_path, resposta, erro):
    add_decisao(EM_SEGREDO, **resposta)

    with pytest.raises(erro, match=EM_SEGREDO):
        baixar_um(jus.scraper("tjpr").baixar_acordaos, tmp_path, id_documento=EM_SEGREDO)

    assert len(responses.calls) == 1


@responses.activate
def test_pagina_de_outra_decisao_levanta_e_nao_grava(tmp_path):
    """O portal guarda decisões na sessão: o arquivo de outra ficaria na pasta com o id pedido, e valeria por ele."""
    add_decisao(ACORDAO, body=load_sample("tjpr", "cjsg/decisao_com_arquivo.html"))

    with pytest.raises(PaginaInesperadaError, match=ACORDAO):
        baixar_um(jus.scraper("tjpr").baixar_acordaos, tmp_path, id_documento=ACORDAO)

    assert len(responses.calls) == 1
    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_resposta_que_nao_e_pdf_nem_zip_levanta_e_nao_grava(tmp_path):
    add_decisao()
    add_arquivo(b"<html><title>Erro</title></html>")

    with pytest.raises(ArquivoInesperadoError, match="Erro"):
        baixar_um(jus.scraper("tjpr").baixar_acordaos, tmp_path, id_documento=MONOCRATICA)

    assert not (tmp_path / "acordaos").exists()


@pytest.mark.parametrize("valor", ["", "abc", "12/../3", None, float("nan"), True, 3.2007000882970202e22])
@responses.activate
def test_id_fora_da_forma_levanta_sem_pedido(tmp_path, valor):
    with pytest.raises(IdDocumentoInvalidoError, match="id_documento"):
        baixar_um(jus.scraper("tjpr").baixar_acordaos, tmp_path, id_documento=valor)

    assert len(responses.calls) == 0


@pytest.mark.parametrize("tipo", [int, float])
@responses.activate
def test_id_lido_de_csv_como_numero_exato_serve(tmp_path, tipo):
    add_decisao()
    add_arquivo()

    caminho = baixar_um(jus.scraper("tjpr").baixar_acordaos, tmp_path, id_documento=tipo(MONOCRATICA))

    assert Path(caminho).stem == MONOCRATICA


@responses.activate
def test_lote_uma_linha_por_decisao_com_o_motivo_da_falha(tmp_path):
    add_decisao()
    add_arquivo()
    add_decisao(EM_SEGREDO, SEGREDO)

    with pytest.warns(UserWarning, match="nao_encontrado: o portal não oferece o arquivo da decisão"):
        df = jus.scraper("tjpr").baixar_acordaos(tabela(MONOCRATICA, None, EM_SEGREDO), diretorio=tmp_path)

    assert list(df.columns) == ["processo", "id_documento", "caminho_acordao", "motivo_falha"]
    assert list(df["motivo_falha"]) == [None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{MONOCRATICA}.pdf")


@responses.activate
def test_lote_com_resposta_sem_arquivo_segue(tmp_path):
    add_decisao(ACORDAO)
    add_decisao()
    add_arquivo(b"<html>erro</html>")
    add_arquivo()

    with pytest.warns(UserWarning, match=MOTIVO_NAO_PDF):
        df = jus.scraper("tjpr").baixar_acordaos(tabela(ACORDAO, MONOCRATICA), diretorio=tmp_path)

    assert list(df["motivo_falha"]) == [MOTIVO_NAO_PDF, None]


@responses.activate
def test_bloqueio_encerra_o_lote_e_a_retomada_segue_dali(tmp_path):
    cjsg = tabela(MONOCRATICA, ACORDAO, EM_SEGREDO)
    pasta = tmp_path / "retomada"
    add_decisao()
    add_arquivo()
    add_decisao(ACORDAO, body="", status=403, headers={"Server": "CloudFront"})
    with pytest.warns(UserWarning, match=MOTIVO_BLOQUEIO_ANTI_BOT):
        df = jus.scraper("tjpr").baixar_acordaos(cjsg, diretorio=tmp_path / "a")
    assert list(df["motivo_falha"]) == [None, MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_BLOQUEIO_ANTI_BOT]
    assert len(responses.calls) == 3
    with pytest.raises(ColetaParcialError):
        jus.scraper("tjpr").baixar_acordaos(cjsg, diretorio=tmp_path / "b", retomada=pasta)

    responses.reset()
    add_decisao(ACORDAO)
    add_arquivo()
    add_decisao(EM_SEGREDO, SEGREDO)
    with pytest.warns(UserWarning, match=MOTIVO_NAO_ENCONTRADO):
        df = jus.scraper("tjpr").baixar_acordaos(cjsg, diretorio=tmp_path / "b", retomada=pasta)

    assert [str(call.request.url).split("?")[0] for call in responses.calls] == [
        url_da_decisao(ACORDAO), ARQUIVO_URL, url_da_decisao(EM_SEGREDO)
    ]
    assert list(df["motivo_falha"]) == [None, None, MOTIVO_NAO_ENCONTRADO]


@responses.activate
def test_lote_le_a_saida_do_cjsg(tmp_path):
    cjsg = cjsg_parse([load_sample("tjpr", "cjsg/results_normal_page_01.html")]).head(1)
    add_decisao(cjsg["id_documento"].iloc[0])
    add_arquivo()

    df = jus.scraper("tjpr").baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df["motivo_falha"].isna().all()


@responses.activate
def test_arquivo_logo_depois_da_busca_espera_o_intervalo(pausas, tmp_path):
    add_home()
    add_search_page("quilombola", 1, "cjsg/single_page.html")
    add_selecionadas()
    add_decisao()
    add_arquivo()
    tjpr = jus.scraper("tjpr", sleep_time=2)

    tjpr.cjsg_download("quilombola", paginas=1)
    baixar_um(tjpr.baixar_acordaos, tmp_path, id_documento=MONOCRATICA)

    # Antes da busca (depois da home), das ementas, da página da decisão e do arquivo.
    assert pausas == [2] * 4


def test_endereco_da_decisao_tem_algo_depois_do_id():
    """Só ``/j/<id>`` responde 404 (24/12/2026); o que vem depois do id o portal não confere."""
    assert url_da_decisao("123") == "https://portal.tjpr.jus.br/jurisprudencia/j/123/decisao"
