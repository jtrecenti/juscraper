"""Contratos de ``baixar_acordaos_por_processo`` no TJAC, pela movimentação do processo.

Samples de ``tests/fixtures/capture/tjac.py``: o processo
0700021-98.2018.8.01.0001 tem dois acórdãos, a apelação (julgada em
13/04/2026, movimentação de 21/04, documento 8, tipo "Acórdão") e os
embargos (julgados em 27/10/2026, movimentação de 28/10, documento 33, tipo
"Embargos de Declaração"). As certidões entre os dois pedem senha.
"""

import logging
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import pytest
import requests
import responses
from bs4 import BeautifulSoup

import juscraper as jus
from juscraper.core.exceptions import BloqueioAntiBotWarning, WafChallengeError
from juscraper.courts._esaj.acordao import (
    AcordaoNaoEncontradoError,
    EntradaInvalidaError,
    ProcessoNaoEncontradoError,
    RespostaInesperadaError,
    RespostaNaoPdfError,
)
from juscraper.courts._esaj.pasta import parse_parametros_pasta, tipo_documento
from tests._baixar_um import baixar_um
from tests._helpers import PDF_FALSO, chamadas_para, load_sample, params_enviados, registrar_rota_acordao, url_enviada
from tests.tjac._acordao_contract import CNJ

BASE = "https://esaj.tjac.jus.br/"
CD_PROCESSO = "P0000213J0000"


@pytest.fixture
def tjac(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjac", download_path=str(tmp_path))


@responses.activate
def test_baixa_acordao_da_apelacao_pela_data_de_julgamento(tjac, tmp_path):
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")

    caminho = baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="13/04/2026")

    assert caminho == str(tmp_path / "acordaos" / f"07000219820188010001_{CD_PROCESSO}_8.pdf")
    assert Path(caminho).read_bytes() == PDF_FALSO
    busca = params_enviados(chamadas_para("search.do")[0])
    assert busca["dePesquisaNuUnificado"] == CNJ
    assert busca["numeroDigitoAnoUnificado"] == "0700021-98.2018"
    assert busca["foroNumeroUnificado"] == "0001"
    assert busca["uuidCaptcha"] == ""
    parametros = parse_parametros_pasta(load_sample("tjac", f"acordao/dois_acordaos/pasta_{CD_PROCESSO}_8.html"))
    assert url_enviada(chamadas_para("getPDF.do")[0]) == f"{BASE}pastadigital/getPDF.do?{parametros}"
    # As movimentações vêm na página do processo: sem AJAX nem show.do.
    assert not chamadas_para("carregarMovimentacoesAjax.do")
    assert not chamadas_para("show.do")


@responses.activate
def test_pula_documentos_com_senha_e_aceita_acordao_de_embargos(tjac, caplog):
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")

    with caplog.at_level(logging.WARNING, logger="juscraper._esaj.acordao"):
        caminho = baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="22/04/2026")

    assert caminho.endswith(f"_{CD_PROCESSO}_33.pdf")
    verificados = [
        params_enviados(r)["cdDocumento"] for r in chamadas_para("verificarAcessoMovimentacao.do")
    ]
    # Do mais antigo ao mais novo a partir da data; cada 403 de senha uma vez só, sem retry.
    assert verificados == ["10", "11", "12", "13", "14", "16", "17", "19", "20", "21", "22", "23", "27", "33"]
    # O acórdão da data pode ser um dos documentos com senha: quem chama fica sabendo.
    avisos = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(avisos) == 1
    assert "documento(s) com senha pulado(s) antes do documento 33" in avisos[0].getMessage()
    assert "pode não ser o da data 22/04/2026" in avisos[0].getMessage()


@responses.activate
def test_sem_documento_com_senha_antes_nao_avisa(tjac, caplog):
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")

    with caplog.at_level(logging.WARNING, logger="juscraper._esaj.acordao"):
        baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="13/04/2026")

    assert not [r for r in caplog.records if r.levelno == logging.WARNING]


@responses.activate
def test_sem_acordao_depois_da_data_explica_documentos_com_senha(tjac, tmp_path):
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    responses.add(
        responses.GET,
        f"{BASE}cposg5/verificarAcessoMovimentacao.do",
        body=load_sample("tjac", f"acordao/dois_acordaos/verificar_acesso_{CD_PROCESSO}_10.html"),
        status=403,
    )

    with pytest.raises(AcordaoNaoEncontradoError, match=r"29/10/2026.*1 pede\(m\) a senha do processo"):
        baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="29/10/2026")

    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_processo_fora_da_consulta_publica(tjac):
    registrar_rota_acordao("tjac", "sem_informacoes", BASE, "cposg5/")

    with pytest.raises(ProcessoNaoEncontradoError, match="segredo de justiça") as erro:
        baixar_um(tjac.baixar_acordaos_por_processo, processo="0700000-00.2026.8.01.0001", data_julgamento="01/01/2026")

    assert erro.value.motivo == "nao_encontrado"


@responses.activate
def test_resposta_que_nao_e_pdf_nao_vira_arquivo(tjac, tmp_path):
    responses.add(
        responses.GET,
        f"{BASE}pastadigital/getPDF.do",
        body="<html>Sessão expirada</html>",
        content_type="text/html;charset=UTF-8",
    )
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")

    with pytest.raises(RespostaNaoPdfError, match="Sessão expirada"):
        baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="13/04/2026")

    assert not list(tmp_path.rglob("*.pdf"))


@responses.activate
def test_baixar_acordaos_por_processo_devolve_caminho_e_motivo_por_linha(tjac):
    responses.add(
        responses.GET,
        f"{BASE}cposg5/search.do",
        body=load_sample("tjac", "acordao/sem_informacoes/search.html"),
        content_type="text/html;charset=UTF-8",
        match=[
            responses.matchers.query_param_matcher(
                {"dePesquisaNuUnificado": "0700000-00.2026.8.01.0001"}, strict_match=False
            )
        ],
    )
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    cjsg = pd.DataFrame(
        {
            "processo": [CNJ, "0700000-00.2026.8.01.0001", CNJ],
            "data_julgamento": ["13/04/2026", "01/01/2026", "27/10/2026"],
            "cd_acordao": ["1", "2", "3"],
        }
    )

    with pytest.warns(
        UserWarning,
        match=r"1 download\(s\) de acórdão falharam.*0700000-00.2026.8.01.0001: nao_encontrado"
        r"\. nao_encontrado: a consulta pública do eSAJ não mostra o número.*no eproc.*\. As linhas",
    ):
        saida = tjac.baixar_acordaos_por_processo(cjsg)

    assert list(saida.columns) == ["processo", "data_julgamento", "cd_acordao", "caminho_acordao", "motivo_falha"]
    assert saida["caminho_acordao"].str.rsplit("_", n=1).str[-1].tolist()[::2] == ["8.pdf", "33.pdf"]
    assert saida["caminho_acordao"].isna().tolist() == [False, True, False]
    assert saida["motivo_falha"].tolist() == [None, "nao_encontrado", None]


def test_baixar_acordaos_por_processo_exige_colunas_do_cjsg(tjac):
    with pytest.raises(ValueError, match="data_julgamento"):
        tjac.baixar_acordaos_por_processo(pd.DataFrame({"processo": [CNJ]}))


@pytest.mark.parametrize("data", ["2026-13-01", "ontem", 20260413, "31/02/2026", pd.NaT, float("nan"), None, ""])
def test_data_de_julgamento_invalida(tjac, data):
    with pytest.raises(EntradaInvalidaError, match="data_julgamento inválida") as erro:
        baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento=data)

    assert erro.value.motivo == "entrada_invalida"
    assert issubclass(EntradaInvalidaError, ValueError)


@pytest.mark.parametrize("processo", [float("nan"), None, 700021982018801000, "0700021-98.2018.8.01"])
def test_processo_invalido(tjac, processo):
    with pytest.raises(EntradaInvalidaError, match="processo inválido"):
        baixar_um(tjac.baixar_acordaos_por_processo, processo=processo, data_julgamento="13/04/2026")


@responses.activate
def test_baixar_acordaos_por_processo_registra_entrada_invalida_e_segue(tjac):
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    # O cjsg só grava o campo quando a página o traz: a célula vazia chega como NaN, None ou NaT.
    cjsg = pd.DataFrame(
        {
            "processo": [float("nan"), CNJ, CNJ, CNJ],
            "data_julgamento": ["13/04/2026", None, pd.NaT, "13/04/2026"],
        }
    )

    with pytest.warns(UserWarning, match=r"3 download\(s\) de acórdão falharam.*\(sem processo\): entrada_invalida"):
        saida = tjac.baixar_acordaos_por_processo(cjsg)

    assert saida["motivo_falha"].tolist() == ["entrada_invalida"] * 3 + [None]
    assert saida["caminho_acordao"].isna().tolist() == [True, True, True, False]
    assert saida["caminho_acordao"].iloc[-1].endswith(f"_{CD_PROCESSO}_8.pdf")
    # A linha válida foi a única a consultar o tribunal.
    assert len(chamadas_para("search.do")) == 1


@pytest.mark.parametrize("data", [date(2026, 4, 13), datetime(2026, 4, 13, 10, 30, tzinfo=timezone.utc), "2026-04-13"])
@responses.activate
def test_data_de_julgamento_aceita_date_e_formatos_canonicos(tjac, data):
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")

    assert baixar_um(
        tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento=data
    ).endswith(f"_{CD_PROCESSO}_8.pdf")


@pytest.mark.parametrize(
    ("rota", "corpo", "mensagem"),
    [
        ("cposg5/search.do", "<html><body></body></html>", "não é a página do processo"),
        # A pasta digital traz o mesmo input[name=cdProcesso], sem ser a página do
        # processo: lida, daria processo sem movimentações e sairia sem_acordao.
        (
            "cposg5/search.do",
            load_sample("tjac", f"acordao/dois_acordaos/pasta_{CD_PROCESSO}_8.html"),
            "não é a página do processo",
        ),
        ("pastadigital/abrirDocumentoEdt.do", "<html><body>pasta</body></html>", "não traz 'parametros'"),
    ],
)
@responses.activate
def test_pagina_fora_do_formato_levanta_resposta_inesperada(tjac, rota, corpo, mensagem):
    responses.add(responses.GET, f"{BASE}{rota}", body=corpo, content_type="text/html;charset=UTF-8")
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")

    with pytest.raises(RespostaInesperadaError, match=mensagem):
        baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="13/04/2026")


@responses.activate
def test_url_da_pasta_em_outro_host_nao_e_seguida(tjac, tmp_path):
    responses.add(
        responses.GET,
        f"{BASE}cposg5/verificarAcessoMovimentacao.do",
        body="https://outro.host/pastadigital/abrirDocumentoEdt.do?cdDocumento=8",
        content_type="text/html;charset=UTF-8",
        match=[responses.matchers.query_param_matcher({"cdDocumento": "8"}, strict_match=False)],
    )
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")

    with pytest.raises(RespostaInesperadaError, match="documento 8 não devolveu a URL"):
        baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="13/04/2026")

    assert not [c for c in responses.calls if urlparse(c.request.url).hostname == "outro.host"]
    assert not list(tmp_path.rglob("*.pdf"))


@responses.activate
def test_baixar_acordaos_por_processo_registra_falha_de_rede_e_segue(tjac):
    responses.add(responses.GET, f"{BASE}cposg5/search.do", body=requests.ConnectionError("sem rede"))
    responses.add(
        responses.GET, f"{BASE}cposg5/search.do",
        body=load_sample("tjac", "acordao/dois_acordaos/search.html"), content_type="text/html;charset=UTF-8",
    )
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    cjsg = pd.DataFrame({"processo": [CNJ, CNJ], "data_julgamento": ["13/04/2026", "13/04/2026"]})

    with pytest.warns(UserWarning, match=f"{CNJ}: conexao"):
        saida = tjac.baixar_acordaos_por_processo(cjsg)

    assert saida["motivo_falha"].tolist() == ["conexao", None]


@responses.activate
def test_baixar_acordaos_por_processo_registra_pagina_de_erro_e_segue(tjac):
    """A página de erro com HTTP 200 no lugar do processo vira linha ``resposta_inesperada``, sem encerrar o lote."""
    responses.add(
        responses.GET, f"{BASE}cposg5/search.do",
        body=load_sample("tjsp", "cposg/show.html"), content_type="text/html;charset=UTF-8",
    )
    responses.add(
        responses.GET, f"{BASE}cposg5/search.do",
        body=load_sample("tjac", "acordao/dois_acordaos/search.html"), content_type="text/html;charset=UTF-8",
    )
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    cjsg = pd.DataFrame({"processo": [CNJ, CNJ], "data_julgamento": ["13/04/2026", "13/04/2026"]})

    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        saida = tjac.baixar_acordaos_por_processo(cjsg)

    assert saida["motivo_falha"].tolist() == ["resposta_inesperada", None]


def _sem_celula_de_data(html: str) -> str:
    """A primeira movimentação (documento 35) sem o ``td.dataMovimentacaoProcesso``."""
    soup = BeautifulSoup(html, "html.parser")
    celula = soup.select_one("#tabelaTodasMovimentacoes td.dataMovimentacaoProcesso")
    assert celula is not None
    celula.decompose()
    return str(soup)


@pytest.mark.parametrize(
    ("estragar", "mensagem"),
    [
        (_sem_celula_de_data, "sem célula de data"),
        (lambda html: html.replace("29/10/2026", "29/13/2026"), "data fora de DD/MM/AAAA ('29/13/2026')"),
        # Lida como ano 26, tiraria o acórdão da busca sem erro.
        (lambda html: html.replace("29/10/2026", "29/10/26"), "data fora de DD/MM/AAAA ('29/10/26')"),
    ],
    ids=["sem_celula_de_data", "data_impossivel", "ano_com_dois_digitos"],
)
@responses.activate
def test_baixar_acordaos_por_processo_registra_movimentacao_fora_do_formato_e_segue(tjac, caplog, estragar, mensagem):
    """Linha de movimentação sem data legível vira ``resposta_inesperada`` naquela linha; o lote segue."""
    responses.add(
        responses.GET, f"{BASE}cposg5/search.do",
        body=estragar(load_sample("tjac", "acordao/dois_acordaos/search.html")),
        content_type="text/html;charset=UTF-8",
    )
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    cjsg = pd.DataFrame({"processo": [CNJ, CNJ], "data_julgamento": ["13/04/2026", "13/04/2026"]})

    with caplog.at_level(logging.INFO, logger="juscraper._esaj.acordao"), pytest.warns(
        UserWarning, match=f"{CNJ}: resposta_inesperada"
    ):
        saida = tjac.baixar_acordaos_por_processo(cjsg)

    assert saida["motivo_falha"].tolist() == ["resposta_inesperada", None]
    assert saida["caminho_acordao"].isna().tolist() == [True, False]
    assert mensagem in caplog.text


@responses.activate
def test_link_de_documento_sem_cddocumento_levanta_resposta_inesperada(tjac):
    html = load_sample("tjac", "acordao/dois_acordaos/search.html").replace('cdDocumento="35"', "")
    responses.add(responses.GET, f"{BASE}cposg5/search.do", body=html, content_type="text/html;charset=UTF-8")
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")

    with pytest.raises(RespostaInesperadaError, match="link de documento sem cddocumento"):
        baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="13/04/2026")

    assert not chamadas_para("verificarAcessoMovimentacao.do")


@responses.activate
def test_baixar_acordaos_por_processo_desafio_anti_bot_encerra_o_lote_sem_perder_as_linhas(tjac):
    """Desafio na linha 2 de 3: a linha 1 fica (#471), e a 3 sai ``bloqueio_anti_bot`` sem pedido."""
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    responses.add(
        responses.GET, f"{BASE}cposg5/search.do", body=WafChallengeError("TJAC", f"{BASE}cposg5/search.do")
    )
    cjsg = pd.DataFrame({"processo": [CNJ, CNJ, CNJ], "data_julgamento": ["13/04/2026", "13/04/2026", "27/10/2026"]})

    with pytest.warns(BloqueioAntiBotWarning, match=f"2 download\\(s\\) de acórdão falharam.*{CNJ}: bloqueio_anti_bot"):
        saida = tjac.baixar_acordaos_por_processo(cjsg)

    assert saida["caminho_acordao"].isna().tolist() == [False, True, True]
    assert saida["motivo_falha"].tolist() == [None, "bloqueio_anti_bot", "bloqueio_anti_bot"]
    assert len(chamadas_para("search.do")) == 2


def test_parametros_sem_tipo_de_documento():
    assert tipo_documento("cdDocumento=1&numInicial=2") == ""
    assert tipo_documento("deTipoDocDigital=Ac%F3rd%E3o&cdForo=900") == "Acórdão"


@responses.activate
def test_acordao_ja_baixado_nao_pede_a_pasta_nem_o_pdf(tjac, tmp_path):
    """O processo ainda é consultado para achar o documento; a pasta e o PDF dele, não."""
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    destino = tmp_path / "acordaos" / f"07000219820188010001_{CD_PROCESSO}_8.pdf"
    destino.parent.mkdir()
    destino.write_bytes(PDF_FALSO)

    caminho = baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="13/04/2026")

    assert caminho == str(destino)
    assert not chamadas_para("verificarAcessoMovimentacao.do")
    assert not chamadas_para("getPDF.do")


@pytest.mark.parametrize("quebrado", [b"", b"<html>erro</html>"], ids=["vazio", "html"])
@responses.activate
def test_acordao_vazio_ou_html_no_destino_e_baixado_de_novo(tjac, tmp_path, quebrado):
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    destino = tmp_path / "acordaos" / f"07000219820188010001_{CD_PROCESSO}_8.pdf"
    destino.parent.mkdir()
    destino.write_bytes(quebrado)

    baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="13/04/2026")

    assert len(chamadas_para("getPDF.do")) == 1
    assert destino.read_bytes() == PDF_FALSO


@responses.activate
def test_baixar_acordaos_por_processo_aceita_diretorio_path_com_retomada(tjac, tmp_path):
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    cjsg = pd.DataFrame({"processo": [CNJ], "data_julgamento": ["13/04/2026"]})

    saida = tjac.baixar_acordaos_por_processo(cjsg, tmp_path / "destino", retomada=tmp_path / "pasta")

    assert saida["caminho_acordao"].tolist() == [
        str(tmp_path / "destino" / "acordaos" / f"07000219820188010001_{CD_PROCESSO}_8.pdf")
    ]


@responses.activate
def test_acordao_ja_baixado_ainda_avisa_dos_documentos_com_senha_antes(tjac, tmp_path, caplog):
    """O acórdão já na pasta pode não ser o da data, se o da data pediu senha: o aviso continua."""
    registrar_rota_acordao("tjac", "dois_acordaos", BASE, "cposg5/")
    destino = tmp_path / "acordaos" / f"07000219820188010001_{CD_PROCESSO}_33.pdf"
    destino.parent.mkdir()
    destino.write_bytes(PDF_FALSO)

    with caplog.at_level(logging.WARNING, logger="juscraper._esaj.acordao"):
        caminho = baixar_um(tjac.baixar_acordaos_por_processo, processo=CNJ, data_julgamento="22/04/2026")

    assert caminho == str(destino)
    assert not chamadas_para("getPDF.do")
    avisos = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(avisos) == 1
    assert "documento(s) com senha pulado(s) antes do documento 33" in avisos[0]
