"""Offline contract tests for TJSP cpopg (``method='html'``).

Mocks the request flows against samples captured by
``tests/fixtures/capture/tjsp.py``. Validates that the public ``.cpopg()``
call returns a dict of DataFrames with the expected keys and minimum
schema.

HTML flow: GET ``cpopg/search.do?…`` → scraper extracts one
``processo.codigo`` → saves the search response itself (the eSAJ returns
the process details directly when the CNJ is unique).
"""
import warnings
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest
import requests
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts._esaj import cpopg_parse as esaj_cpopg_parse
from juscraper.courts.tjsp.cpopg_parse import cpopg_parse_manager, cpopg_parse_single_html, get_cpopg_download_links
from tests._helpers import chamadas_para, com_nota, falhar_leitura_em, load_sample, load_sample_bytes, params_enviados
from tests.tjsp._pasta_do_composto import arquivos_alheios, intactos, pasta_da_chamada_fixa, pastas_da_chamada

ESAJ = "https://esaj.tjsp.jus.br"

CNJ = "1000149-71.2024.8.26.0346"

# As tabelas do cpopg HTML, na ordem pública.
CPOPG_TABELAS = [
    "basicos", "partes", "movimentacoes", "peticoes_diversas",
    "audiencias", "historico_classes", "incidentes", "delegacia",
]
CPOPG_BASICOS_MIN = {"id_processo", "classe", "assunto"}


# ---------- method='html' -----------------------------------------------

@responses.activate
def test_cpopg_html_single_match(tmp_path, mocker):
    """HTML flow: search.do returns the process page directly (1 match)."""
    mocker.patch("time.sleep")
    search_params = {
        "conversationId": "",
        "cbPesquisa": "NUMPROC",
        "numeroDigitoAnoUnificado": "1000149-71.2024",
        "foroNumeroUnificado": "0346",
        "dadosConsulta.valorConsultaNuUnificado": CNJ,
        "dadosConsulta.valorConsulta": "",
        "dadosConsulta.tipoNuProcesso": "UNIFICADO",
    }
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/search.do",
        body=load_sample_bytes("tjsp", "cpopg/search.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(search_params)],
    )

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ, method="html")

    assert isinstance(result, dict)
    assert set(result.keys()) >= set(CPOPG_TABELAS)
    basicos = result["basicos"]
    assert isinstance(basicos, pd.DataFrame)
    assert set(basicos.columns) >= CPOPG_BASICOS_MIN
    assert len(basicos) == 1
    assert basicos.iloc[0]["id_processo"] == CNJ


@responses.activate
def test_cpopg_download_html_usa_diretorio_sem_alterar_download_path(tmp_path, mocker):
    """O destino alternativo do HTML não deve alterar o destino configurado."""
    mocker.patch("time.sleep")
    search_params = {
        "conversationId": "",
        "cbPesquisa": "NUMPROC",
        "numeroDigitoAnoUnificado": "1000149-71.2024",
        "foroNumeroUnificado": "0346",
        "dadosConsulta.valorConsultaNuUnificado": CNJ,
        "dadosConsulta.valorConsulta": "",
        "dadosConsulta.tipoNuProcesso": "UNIFICADO",
    }
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/search.do",
        body=load_sample_bytes("tjsp", "cpopg/search.html"),
        status=200,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(search_params)],
    )
    caminho = tmp_path / "padrao"
    alternativo = tmp_path / "alternativo"
    scraper = jus.scraper("tjsp", download_path=str(caminho))

    scraper.cpopg_download(CNJ, method="html", diretorio=alternativo)

    assert (alternativo / "cpopg").is_dir()
    assert not (caminho / "cpopg").exists()
    assert scraper.download_path == str(caminho)


# ---------- method='html': processo que falha não some (#460) ------------

# Número sem processo no TJSP; a busca responde "Não existem informações
# disponíveis para os parâmetros informados." (captura de 15/11/2026).
CNJ_INEXISTENTE = "0000001-12.2024.8.26.0100"
CNJ_SEM_CONEXAO = "1000000-00.2024.8.26.0001"


def _registrar_busca_por_cnj(cnj, **resposta):
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/search.do",
        match=[query_param_matcher({"dadosConsulta.valorConsultaNuUnificado": cnj}, strict_match=False)],
        **resposta,
    )


@responses.activate
def test_cpopg_html_todo_cnj_pedido_sai_em_basicos_com_motivo_falha(tmp_path, mocker):
    """O processo que não foi baixado fica em ``basicos``, com o motivo, e o aviso o nomeia.

    Antes, o CNJ que falhava saía só no log, e o inexistente era tratado
    como falha depois de cinco tentativas.
    """
    mocker.patch("time.sleep")
    _registrar_busca_por_cnj(
        CNJ, body=load_sample_bytes("tjsp", "cpopg/search.html"), content_type="text/html; charset=utf-8",
    )
    _registrar_busca_por_cnj(
        CNJ_INEXISTENTE, body=load_sample_bytes("tjsp", "cpopg/search_sem_informacoes.html"),
        content_type="text/html;charset=UTF-8",
    )
    _registrar_busca_por_cnj(CNJ_SEM_CONEXAO, body=requests.ConnectionError("recusada"))

    with pytest.warns(
        UserWarning,
        match=rf"TJSPScraper\.cpopg: 2 consulta\(s\) de processo falharam\. Falhas: {CNJ_INEXISTENTE}: nao_encontrado; "
        rf"{CNJ_SEM_CONEXAO}: conexao\..*segredo de justiça",
    ):
        result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg([CNJ, CNJ_INEXISTENTE, CNJ_SEM_CONEXAO])

    basicos = result["basicos"]
    assert basicos[["id_processo", "motivo_falha"]].to_dict("records") == [
        {"id_processo": CNJ, "motivo_falha": None},
        {"id_processo": CNJ_INEXISTENTE, "motivo_falha": "nao_encontrado"},
        {"id_processo": CNJ_SEM_CONEXAO, "motivo_falha": "conexao"},
    ]
    assert basicos.iloc[0]["classe"] is not None
    assert basicos.iloc[1:].drop(columns=["id_processo", "motivo_falha"]).isna().all().all()
    assert set(result["partes"]["file_path"]) == {basicos.iloc[0]["file_path"]}
    buscas = [params_enviados(c.request)["dadosConsulta.valorConsultaNuUnificado"] for c in responses.calls]
    assert buscas.count(CNJ_INEXISTENTE) == 1
    assert buscas.count(CNJ_SEM_CONEXAO) == 5


@responses.activate
def test_cpopg_html_lote_sem_nenhum_processo_baixado_devolve_as_linhas_de_falha(tmp_path, mocker):
    """Sem arquivo para ler, ``cpopg`` devolve as tabelas vazias e as linhas de falha, sem erro de leitura."""
    mocker.patch("time.sleep")
    _registrar_busca_por_cnj(
        CNJ_INEXISTENTE, body=load_sample_bytes("tjsp", "cpopg/search_sem_informacoes.html"),
        content_type="text/html;charset=UTF-8",
    )

    with pytest.warns(UserWarning, match=f"{CNJ_INEXISTENTE}: nao_encontrado"):
        result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg([CNJ_INEXISTENTE, "123"])

    assert result["basicos"][["id_processo", "motivo_falha"]].to_dict("records") == [
        {"id_processo": CNJ_INEXISTENTE, "motivo_falha": "nao_encontrado"},
        {"id_processo": "123", "motivo_falha": "entrada_invalida"},
    ]
    assert {"classe", "situacao"} <= set(result["basicos"].columns)
    assert all(result[tabela].empty for tabela in ("partes", "movimentacoes", "peticoes_diversas"))
    assert len(responses.calls) == 1


@responses.activate
def test_cpopg_html_busca_com_status_de_erro_sai_com_o_status(tmp_path, mocker):
    """A página de erro da busca não é lida como "nenhum link": o processo sai com ``http_<status>``."""
    mocker.patch("time.sleep")
    _registrar_busca_por_cnj(CNJ, status=503, body="<html>Serviço indisponível</html>")

    with pytest.warns(UserWarning, match=f"{CNJ}: http_503"):
        result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ)

    assert result["basicos"][["id_processo", "motivo_falha"]].to_dict("records") == [
        {"id_processo": CNJ, "motivo_falha": "http_503"},
    ]
    assert len(responses.calls) == 5


def test_cpopg_lote_so_com_entrada_invalida_nao_deixa_pasta_da_chamada(tmp_path):
    """Sem nenhuma requisição, ``cpopg`` devolve as linhas sem erro e apaga a pasta da chamada."""
    pasta = tmp_path / "download"

    with pytest.warns(UserWarning, match="123: entrada_invalida"):
        # Entrada inválida de propósito.
        result = jus.scraper("tjsp", download_path=str(pasta)).cpopg(["123", float("nan")])  # type: ignore[list-item]

    assert result["basicos"]["motivo_falha"].tolist() == ["entrada_invalida", "entrada_invalida"]
    assert result["basicos"]["id_processo"].iloc[0] == "123"
    assert pastas_da_chamada(pasta, "cpopg") == []


# ---------- method='html': movimentações sob demanda ---------------------

# Cumprimento de sentença com nomes de pessoa física trocados por fictícios.
# A página vem com "Exibir movimentações"; a lista sai em três páginas do
# carregarMovimentacoesAjax.do (5, 5 e 4 linhas), ligadas pelos cursores.
CNJ_INCIDENTE = "0000564-95.2025.8.26.0068"
CD_INCIDENTE = "1W001DU0E0000"
CURSOR_PAGINA_2 = (
    "Ly37POn0CVp5DMEvd-UxaY_2NU4d6snRUMs3hcLnMG0EdZGGdzdjNPqaF1who3O4V5Gz4oZNWEDLN_ZgTQAKiDiLgswAcOEr"
)
CURSOR_PAGINA_3 = (
    "-P67GCMeMTLX-HZTDWpeIXCZboP_NcGh0DigPh9ITLFHb-k4m9J7GtfS3ENX_xjdtriApOPL6TUKA4OYJWVULf64xhjw9AI"
)
URL_MOVIMENTACOES = f"{ESAJ}/cpopg/carregarMovimentacoesAjax.do"
# Resposta do eSAJ quando recusa uma página de movimentações.
RECUSA_MOVIMENTACOES = (
    '<div class="mensagemErroMovimentacoes">\n\tNão foi possível realizar a operação '
    "requisitada, tente novamente mais tarde.\n</div>\n"
)


def _registrar_busca_incidente():
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/search.do",
        body=load_sample_bytes("tjsp", "cpopg/show_incidente.html"),
        status=200,
        content_type="text/html;charset=UTF-8",
        match=[query_param_matcher({
            "conversationId": "",
            "cbPesquisa": "NUMPROC",
            "numeroDigitoAnoUnificado": "0000564-95.2025",
            "foroNumeroUnificado": "0068",
            "dadosConsulta.valorConsultaNuUnificado": CNJ_INCIDENTE,
            "dadosConsulta.valorConsulta": "",
            "dadosConsulta.tipoNuProcesso": "UNIFICADO",
        })],
    )


def _registrar_pagina_movimentacoes(pagina, cursor=None, body=None):
    parametros = {"processo.codigo": CD_INCIDENTE, **({"cursor": cursor} if cursor else {})}
    responses.add(
        responses.GET,
        URL_MOVIMENTACOES,
        body=body if body is not None else load_sample_bytes("tjsp", f"cpopg/movimentacoes_pagina_{pagina}.html"),
        status=200,
        content_type="text/html;charset=UTF-8",
        match=[query_param_matcher(parametros)],
    )


@responses.activate
def test_cpopg_html_carrega_todas_as_paginas_de_movimentacoes(tmp_path, mocker):
    """A página só traz o botão; o download segue o cursor até a última página."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ_INCIDENTE, method="html")

    assert [params_enviados(r).get("cursor") for r in chamadas_para("carregarMovimentacoesAjax.do")] == [
        None, CURSOR_PAGINA_2, CURSOR_PAGINA_3,
    ]
    movimentacoes = result["movimentacoes"]
    assert len(movimentacoes) == 14
    assert movimentacoes["movimento"].ne("").all()
    primeira, ultima = movimentacoes.iloc[0], movimentacoes.iloc[-1]
    assert (primeira["data"], primeira["movimento"]) == (
        "12/11/2025", "Trânsito em Julgado às partes - Proc. em Andamento",
    )
    assert primeira["observacao"].startswith("CERTIDÃO - TRÂNSITO EM JULGADO")
    assert (ultima["data"], ultima["movimento"]) == (
        "27/01/2025", "Execução/Cumprimento de Sentença Iniciada (o)",
    )
    datas = pd.to_datetime(movimentacoes["data"], format="%d/%m/%Y")
    assert datas.is_monotonic_decreasing
    basicos = result["basicos"].iloc[0]
    assert basicos["id_processo"] == CNJ_INCIDENTE
    assert basicos["situacao"] == "Extinto"


@responses.activate
def test_cpopg_html_primeira_pagina_de_movimentacoes_de_outro_tipo_nao_vira_processo(tmp_path, mocker):
    """A página de erro no lugar da primeira página de movimentações sai como falha depois das tentativas."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1, body=load_sample_bytes("tjsp", "cposg/show.html"))

    with pytest.warns(UserWarning, match=f"{CNJ_INCIDENTE}: resposta_inesperada"):
        falhas = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg_download(CNJ_INCIDENTE)

    assert falhas == {CNJ_INCIDENTE: "resposta_inesperada"}
    assert len(chamadas_para("search.do")) > 1
    assert not list(tmp_path.rglob("*.html"))


@responses.activate
def test_cpopg_html_refaz_a_busca_quando_o_esaj_recusa_as_movimentacoes(tmp_path, mocker):
    """A recusa do eSAJ (div mensagemErroMovimentacoes) refaz a busca, que abre a sessão de novo."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1, body=RECUSA_MOVIMENTACOES)
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ_INCIDENTE, method="html")

    assert len(chamadas_para("search.do")) == 2
    assert len(result["movimentacoes"]) == 14


@responses.activate
def test_cpopg_html_refaz_a_busca_quando_o_esaj_recusa_uma_pagina_seguinte(tmp_path, mocker):
    """A recusa no meio da paginação também refaz a busca, em vez de virar falha do processo.

    Sem a checagem da div ``mensagemErroMovimentacoes``, a recusa da página 2
    seria lida como página sem linhas, e o processo sairia como falha.
    """
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2, body=RECUSA_MOVIMENTACOES)
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ_INCIDENTE, method="html")

    assert len(chamadas_para("search.do")) == 2
    assert len(result["movimentacoes"]) == 14


@responses.activate
def test_cpopg_html_para_quando_o_cursor_se_repete(tmp_path, mocker):
    """Cursor repetido não avança a paginação: o processo fica sem arquivo, com o motivo no retorno e no aviso."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    pagina_2 = load_sample("tjsp", "cpopg/movimentacoes_pagina_2.html").replace(CURSOR_PAGINA_3, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2, body=pagina_2)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    erro = mocker.patch("juscraper.courts._esaj.cpopg_download.logger.error")

    with pytest.warns(UserWarning, match=f"{CNJ_INCIDENTE}: resposta_inesperada"):
        falhas = scraper.cpopg_download(CNJ_INCIDENTE, method="html")

    assert falhas == {CNJ_INCIDENTE: "resposta_inesperada"}

    assert len(chamadas_para("carregarMovimentacoesAjax.do")) == 2
    assert "a paginação não avançaria" in str(erro.call_args.args[-1])
    assert not list((tmp_path / "cpopg").rglob("*.html"))


@responses.activate
def test_cpopg_html_para_quando_a_pagina_se_repete_com_cursor_novo(tmp_path, mocker):
    """Página igual à anterior, com cursor novo, não avança a paginação: o processo fica sem arquivo, com o motivo.

    Em 02/11/2026 o eSAJ chegou a devolver a mesma página com um cursor novo a
    cada chamada (#474); sem a checagem, o download seguiria sem fim.
    """
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    pagina_2 = load_sample_bytes("tjsp", "cpopg/movimentacoes_pagina_2.html")
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_3, body=pagina_2.replace(CURSOR_PAGINA_3.encode(), b"cursor-novo"))
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    erro = mocker.patch("juscraper.courts._esaj.cpopg_download.logger.error")

    with pytest.warns(UserWarning, match=f"{CNJ_INCIDENTE}: resposta_inesperada"):
        falhas = scraper.cpopg_download(CNJ_INCIDENTE, method="html")

    assert falhas == {CNJ_INCIDENTE: "resposta_inesperada"}

    assert len(chamadas_para("carregarMovimentacoesAjax.do")) == 3
    assert "repetiu a página anterior" in str(erro.call_args.args[-1])
    assert not list((tmp_path / "cpopg").rglob("*.html"))


@responses.activate
def test_cpopg_html_para_quando_a_segunda_pagina_repete_a_primeira(tmp_path, mocker):
    """A página do cursor igual à primeira, que vem no bloco inicial, também não avança a paginação."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    primeira = load_sample_bytes("tjsp", "cpopg/movimentacoes_pagina_1.html")
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2, body=primeira)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    erro = mocker.patch("juscraper.courts._esaj.cpopg_download.logger.error")

    with pytest.warns(UserWarning, match=f"{CNJ_INCIDENTE}: resposta_inesperada"):
        falhas = scraper.cpopg_download(CNJ_INCIDENTE, method="html")

    assert falhas == {CNJ_INCIDENTE: "resposta_inesperada"}
    assert f"o cursor {CURSOR_PAGINA_2!r} repetiu a página anterior" in str(erro.call_args.args[-1])


@responses.activate
def test_cpopg_html_para_quando_a_pagina_seguinte_vem_sem_linhas(tmp_path, mocker):
    """Página seguinte sem movimentações não avança a paginação: o processo fica sem arquivo, com o motivo."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2, body="")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    erro = mocker.patch("juscraper.courts._esaj.cpopg_download.logger.error")

    with pytest.warns(UserWarning, match=f"{CNJ_INCIDENTE}: resposta_inesperada"):
        falhas = scraper.cpopg_download(CNJ_INCIDENTE, method="html")

    assert falhas == {CNJ_INCIDENTE: "resposta_inesperada"}

    assert "página sem linhas" in str(erro.call_args.args[-1])
    assert not list((tmp_path / "cpopg").rglob("*.html"))


@responses.activate
def test_cpopg_html_refaz_a_busca_quando_a_primeira_pagina_vem_fora_do_formato(tmp_path, mocker):
    """Primeira página sem a tabela (sessão expirada, por exemplo) é tratada como recusa, não como lista vazia."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1, body="<html><body>Sessão expirada</body></html>")
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ_INCIDENTE, method="html")

    assert len(chamadas_para("search.do")) == 2
    assert len(result["movimentacoes"]) == 14


@responses.activate
def test_cpopg_html_sem_movimentacoes_nao_chama_o_ajax(tmp_path, mocker):
    """Com ``baixar_movimentacoes=False`` não há requisição de movimentações nem aviso."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(
        CNJ_INCIDENTE, method="html", baixar_movimentacoes=False,
    )

    assert not chamadas_para("carregarMovimentacoesAjax.do")
    assert result["movimentacoes"].empty
    assert result["basicos"].iloc[0]["situacao"] == "Extinto"


@responses.activate
@pytest.mark.parametrize("anterior", ["sem_movimentacoes", "versao_antiga"])
def test_cpopg_download_com_movimentacoes_baixa_de_novo_o_salvo_sem_elas(tmp_path, mocker, anterior):
    """HTML salvo sem as movimentações não conta como baixado quando o download as pede."""
    mocker.patch("time.sleep")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    if anterior == "sem_movimentacoes":
        _registrar_busca_incidente()
        scraper.cpopg_download(CNJ_INCIDENTE, method="html", baixar_movimentacoes=False)
    else:
        pasta = tmp_path / "cpopg" / CNJ_INCIDENTE.replace("-", "").replace(".", "")
        pasta.mkdir(parents=True)
        (pasta / f"{pasta.name}_{CD_INCIDENTE}.html").write_bytes(
            load_sample_bytes("tjsp", "cpopg/show_incidente.html"),
        )
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)

    scraper.cpopg_download(CNJ_INCIDENTE, method="html")

    assert len(chamadas_para("carregarMovimentacoesAjax.do")) == 3
    assert len(scraper.cpopg_parse(str(tmp_path / "cpopg"))["movimentacoes"]) == 14


@responses.activate
@pytest.mark.parametrize(("primeiro", "segundo"), [(True, True), (True, False), (False, False)])
def test_cpopg_download_pula_o_processo_ja_salvo(tmp_path, mocker, primeiro, segundo):
    """Só o arquivo sem movimentações, num download que as pede, é baixado de novo."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    scraper.cpopg_download(CNJ_INCIDENTE, method="html", baixar_movimentacoes=primeiro)
    scraper.cpopg_download(CNJ_INCIDENTE, method="html", baixar_movimentacoes=segundo)

    assert len(chamadas_para("search.do")) == 1


# ---------- method='api': removido ----------------------------------------

@pytest.mark.parametrize("metodo", ["cpopg", "cpopg_download", "cposg", "cposg_download"])
@responses.activate
def test_method_api_removido_levanta_erro_sem_rede(tmp_path, metodo):
    """``method='api'`` levanta ``ValidationError`` explicando a remoção, antes de qualquer requisição."""
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.raises(ValidationError, match="method='api' foi removido"):
        getattr(scraper, metodo)(CNJ, method="api")

    assert not responses.calls
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("metodo", ["cpopg", "cpopg_download", "cposg", "cposg_download"])
@responses.activate
def test_id_cnj_que_nao_e_colecao_levanta_type_error_sem_rede(tmp_path, metodo):
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.raises(TypeError, match="id_cnj deve ser um número CNJ ou uma coleção"):
        getattr(scraper, metodo)(123)

    assert not responses.calls


@responses.activate
def test_cpopg_falhas_de_download_e_de_leitura_saem_num_unico_aviso(tmp_path, mocker):
    """Lote com falha de download e de leitura avisa uma vez, com as duas, como o composto do TRF.

    Antes, saíam dois avisos: o do download e o do parse.
    """
    mocker.patch("time.sleep")
    _registrar_busca_por_cnj(CNJ_SEM_CONEXAO, body=requests.ConnectionError("recusada"))
    # Processos já na pasta da chamada: um legível e um que o parse recusa.
    legivel = pasta_da_chamada_fixa(tmp_path, mocker, "cpopg") / "cpopg" / "10093677620178260344"
    legivel.mkdir(parents=True)
    (legivel / "show_outros_assuntos.html").write_text(
        load_sample("tjsp", "cpopg/show_outros_assuntos.html"), encoding="utf-8",
    )
    ilegivel = legivel.parent / "10001497120248260346"
    ilegivel.mkdir()
    (ilegivel / "quebrado.html").write_bytes(b"\xff\xfe\xfa invalido em utf-8")

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        # Sem movimentações, os dois processos salvos contam como baixados e não são pedidos de novo.
        result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(
            ["1009367-76.2017.8.26.0344", CNJ, CNJ_SEM_CONEXAO], baixar_movimentacoes=False,
        )

    assert len(avisos) == 1
    mensagem = str(avisos[0].message)
    assert mensagem.startswith(
        "TJSPScraper.cpopg: 2 consulta(s) de processo ou leitura(s) de arquivo falharam. "
        f"Falhas: {CNJ_SEM_CONEXAO}: conexao; "
    )
    assert "quebrado.html: resposta_inesperada" in mensagem
    assert result["basicos"][["id_processo", "motivo_falha"]].to_dict("records") == [
        {"id_processo": "1009367-76.2017.8.26.0344", "motivo_falha": None},
        {"id_processo": CNJ, "motivo_falha": "resposta_inesperada"},
        {"id_processo": CNJ_SEM_CONEXAO, "motivo_falha": "conexao"},
    ]


@responses.activate
def test_cpopg_le_so_os_processos_do_lote(tmp_path, mocker):
    """Processo e falha de um ``cpopg_download`` anterior na mesma pasta ficam fora do composto.

    Antes, o ``cpopg`` lia a pasta de download inteira: o lote de um CNJ
    devolvia também o processo salvo antes e a falha registrada antes.
    """
    mocker.patch("time.sleep")
    _registrar_busca_por_cnj(CNJ_INEXISTENTE, body=requests.ConnectionError("recusada"))
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    with pytest.warns(UserWarning, match=f"{CNJ_INEXISTENTE}: conexao"):
        scraper.cpopg_download(CNJ_INEXISTENTE)
    anterior = tmp_path / "cpopg" / "10093677620178260344"
    anterior.mkdir(parents=True)
    (anterior / "show_outros_assuntos.html").write_text(
        load_sample("tjsp", "cpopg/show_outros_assuntos.html"), encoding="utf-8",
    )
    # A página de 2º grau do mesmo CNJ, de um cposg_download na mesma pasta, também fica de fora.
    segundo_grau = tmp_path / "cposg" / "10001497120248260346"
    segundo_grau.mkdir(parents=True)
    (segundo_grau / "show.html").write_text(load_sample("tjsp", "cposg/show.html"), encoding="utf-8")
    _registrar_busca_por_cnj(
        CNJ, body=load_sample_bytes("tjsp", "cpopg/search.html"), content_type="text/html; charset=utf-8",
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = scraper.cpopg(CNJ, baixar_movimentacoes=False)

    assert result["basicos"][["id_processo", "motivo_falha"]].to_dict("records") == [
        {"id_processo": CNJ, "motivo_falha": None},
    ]


@responses.activate
def test_cpopg_arquivos_ilegiveis_com_falha_de_download_devolvem_as_linhas(tmp_path, mocker):
    """Antes, o lote em que todo arquivo é ilegível levantava ``ValueError`` mesmo com falha de download."""
    mocker.patch("time.sleep")
    _registrar_busca_por_cnj(CNJ_SEM_CONEXAO, body=requests.ConnectionError("recusada"))
    ilegivel = pasta_da_chamada_fixa(tmp_path, mocker, "cpopg") / "cpopg" / "10001497120248260346"
    ilegivel.mkdir(parents=True)
    (ilegivel / "quebrado.html").write_bytes(b"\xff\xfe\xfa invalido em utf-8")

    with pytest.warns(UserWarning, match=rf"{CNJ_SEM_CONEXAO}: conexao; .*quebrado\.html: resposta_inesperada"):
        result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(
            [CNJ, CNJ_SEM_CONEXAO], baixar_movimentacoes=False,
        )

    assert result["basicos"][["id_processo", "motivo_falha"]].to_dict("records") == [
        {"id_processo": CNJ, "motivo_falha": "resposta_inesperada"},
        {"id_processo": CNJ_SEM_CONEXAO, "motivo_falha": "conexao"},
    ]
    assert all(result[tabela].empty for tabela in ("partes", "movimentacoes", "peticoes_diversas"))


@responses.activate
def test_cpopg_parse_devolve_o_processo_que_o_download_nao_baixou(tmp_path, mocker):
    """No fluxo em duas etapas, o CNJ que o download não baixou sai em ``basicos``, como no ``cpopg``."""
    mocker.patch("time.sleep")
    _registrar_busca_por_cnj(
        CNJ, body=load_sample_bytes("tjsp", "cpopg/search.html"), content_type="text/html; charset=utf-8",
    )
    _registrar_busca_por_cnj(CNJ_SEM_CONEXAO, body=requests.ConnectionError("recusada"))
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.warns(UserWarning, match=rf"cpopg_download: .*{CNJ_SEM_CONEXAO}: conexao.*cpopg_parse os devolve"):
        scraper.cpopg_download([CNJ, CNJ_SEM_CONEXAO, "123"])
    with pytest.warns(UserWarning, match=rf"cpopg_parse: 2 consulta\(s\) de processo falharam.*{CNJ_SEM_CONEXAO}"):
        result = scraper.cpopg_parse(str(tmp_path))

    assert result["basicos"][["id_processo", "motivo_falha"]].to_dict("records") == [
        {"id_processo": CNJ, "motivo_falha": None},
        {"id_processo": CNJ_SEM_CONEXAO, "motivo_falha": "conexao"},
        {"id_processo": "123", "motivo_falha": "entrada_invalida"},
    ]


@responses.activate
def test_cpopg_download_que_passa_depois_tira_a_falha_anterior(tmp_path, mocker):
    """O CNJ que falhou e foi baixado depois, na mesma pasta, não sai mais como falha no parse."""
    mocker.patch("time.sleep")
    _registrar_busca_por_cnj(CNJ, body=requests.ConnectionError("recusada"))
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    with pytest.warns(UserWarning, match=f"{CNJ}: conexao"):
        scraper.cpopg_download(CNJ)
    with pytest.warns(UserWarning, match=f"{CNJ}: conexao"):
        assert scraper.cpopg_parse(str(tmp_path))["basicos"]["motivo_falha"].tolist() == ["conexao"]

    responses.replace(
        responses.GET, f"{ESAJ}/cpopg/search.do",
        body=load_sample_bytes("tjsp", "cpopg/search.html"), content_type="text/html; charset=utf-8",
    )
    scraper.cpopg_download(CNJ)

    basicos = scraper.cpopg_parse(str(tmp_path))["basicos"]
    assert basicos[["id_processo", "motivo_falha"]].to_dict("records") == [{"id_processo": CNJ, "motivo_falha": None}]
    assert not (tmp_path / "cpopg" / "falhas_download.json").exists()


def test_cpopg_lote_vazio_devolve_as_tabelas_vazias(tmp_path):
    """``cpopg([])`` devolve as tabelas vazias, com ``motivo_falha`` em ``basicos``, sem erro de leitura."""
    result = jus.scraper("tjsp", download_path=str(tmp_path / "x")).cpopg([])

    assert all(tabela.empty for tabela in result.values())
    assert "motivo_falha" in result["basicos"].columns


def test_cpopg_entrada_que_nao_e_texto_vira_linha_de_falha(tmp_path):
    """Número de uma coluna numérica (``numpy.int64``) e ``None`` saem ``entrada_invalida``, sem quebrar o registro.

    A célula vazia sai ``None`` na linha e ``(vazio)`` no aviso; antes, o texto ``"None"`` nos dois.
    """
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    with pytest.warns(UserWarning, match=r"123: entrada_invalida; \(vazio\): entrada_invalida"):
        # Entrada inválida de propósito.
        result = scraper.cpopg([np.int64(123), None])  # type: ignore[list-item]

    assert result["basicos"][["id_processo", "motivo_falha"]].to_dict("records") == [
        {"id_processo": "123", "motivo_falha": "entrada_invalida"},
        {"id_processo": None, "motivo_falha": "entrada_invalida"},
    ]


@pytest.mark.parametrize("metodo", ["cpopg_download", "cposg_download"])
def test_download_devolve_chave_str_para_entrada_que_nao_e_texto(tmp_path, metodo):
    """As falhas saem com chave ``str``, a mesma que ``*_parse`` devolve em ``id_processo``; a célula vazia, ``""``."""
    with pytest.warns(UserWarning, match="entrada_invalida"):
        falhas = getattr(jus.scraper("tjsp", download_path=str(tmp_path)), metodo)([np.int64(123), None])

    assert falhas == {"123": "entrada_invalida", "": "entrada_invalida"}


@responses.activate
def test_cpopg_show_do_com_pagina_de_erro_nao_vira_processo(tmp_path, mocker):
    """O ``show.do`` que responde 200 com a página de erro do eSAJ sai como falha depois das tentativas, sem arquivo."""
    mocker.patch("time.sleep")
    _registrar_busca_por_cnj(
        CNJ, body=load_sample_bytes("tjsp", "cpopg/search_lista.html"), content_type="text/html; charset=utf-8",
    )
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/show.do",
        body=load_sample_bytes("tjsp", "cposg/show.html"),
        content_type="text/html; charset=utf-8",
    )

    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        falhas = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg_download(CNJ, baixar_movimentacoes=False)

    assert falhas == {CNJ: "resposta_inesperada"}
    assert not list(tmp_path.rglob("*.html"))


@pytest.mark.parametrize("falha", [False, True], ids=["sucesso", "falha"])
@responses.activate
def test_cpopg_preserva_arquivos_que_ja_estavam_em_download_path(tmp_path, mocker, falha):
    """``cpopg`` baixa numa pasta própria e apaga só ela; antes, apagava ``download_path`` inteiro."""
    mocker.patch("time.sleep")
    if falha:
        _registrar_busca_por_cnj(CNJ, status=503, body="<html>Serviço indisponível</html>")
    else:
        _registrar_busca_por_cnj(
            CNJ, body=load_sample_bytes("tjsp", "cpopg/search.html"), content_type="text/html; charset=utf-8",
        )
    alheios = arquivos_alheios(tmp_path, "cpopg")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ)

    esperado: list[str | None] = ["http_503"] if falha else [None]
    assert result["basicos"]["motivo_falha"].tolist() == esperado
    assert intactos(alheios)
    assert pastas_da_chamada(tmp_path, "cpopg") == []


# ---------- leitura dos samples (cpopg_parse) ----------------------------

_SAMPLES = Path(__file__).parent / "samples" / "cpopg"
_COLUNAS_MOVIMENTACOES = [
    "file_path", "data", "movimento", "observacao", "cd_documento", "documento_publico", "caminho_documento",
]
_SEM_MOVIMENTACOES = pytest.mark.filterwarnings("ignore:.*não traz as movimentações:UserWarning")


def _ler_com_troca(tmp_path, sample: str, antes: str, depois: str) -> dict[str, pd.DataFrame]:
    """Lê ``sample`` com um único trecho ``antes`` trocado por ``depois``."""
    html = load_sample("tjsp", f"cpopg/{sample}")
    assert html.count(antes) == 1
    arquivo = tmp_path / "processo.html"
    arquivo.write_text(html.replace(antes, depois), encoding="utf-8")
    return cpopg_parse_single_html(str(arquivo))


@pytest.mark.parametrize(
    ("sample", "links"),
    [
        # Ação penal + execução da pena e o colapso "Incidentes e recursos" (href="#"), que fica de fora.
        ("search_lista.html", ["processo.codigo=8L0002YR00000", "processo.codigo=DY00007260000"]),
        # O aviso de consultas simultâneas não tem processos; quem trata é o download.
        ("search_consultas_simultaneas.html", []),
    ],
)
def test_get_cpopg_download_links_le_so_os_links_de_processo(sample, links):
    """Da listagem saem só os links para ``show.do``, na ordem da página."""
    resultado = get_cpopg_download_links(Mock(text=load_sample("tjsp", f"cpopg/{sample}")))

    assert len(resultado) == len(links)
    for link, codigo in zip(resultado, links, strict=True):
        assert link.startswith("/cpopg/show.do?")
        assert codigo in link


def test_cpopg_parse_manager_le_pasta_e_arquivo(tmp_path):
    """Na pasta, a numeração segue entre os arquivos; um arquivo avulso também é lido; outra extensão levanta."""
    for nome in ("show_outros_assuntos.html", "show_sociedade_advogados.html"):
        (tmp_path / nome).write_text(load_sample("tjsp", f"cpopg/{nome}"), encoding="utf-8")

    result = cpopg_parse_manager(str(tmp_path))

    assert result["basicos"]["id_processo"].tolist() == ["1009367-76.2017.8.26.0344", "1001774-51.2020.8.26.0615"]
    assert result["basicos"].index.tolist() == [0, 1]
    assert len(cpopg_parse_manager(str(tmp_path / "show_outros_assuntos.html"))["basicos"]) == 1
    outro = tmp_path / "outro.txt"
    outro.write_text("outro", encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown file extension"):
        cpopg_parse_manager(str(outro))


def test_cpopg_parse_manager_pasta_sem_arquivo_candidato_levanta(tmp_path):
    """A pasta sem arquivo candidato levanta em vez de devolver ``{}``."""
    with pytest.raises(ValueError, match="nenhum arquivo candidato") as excinfo:
        cpopg_parse_manager(str(tmp_path))

    assert str(tmp_path) in str(excinfo.value)


def test_cpopg_parse_manager_todos_os_arquivos_falhando_levanta(tmp_path):
    """Com todo candidato ilegível, a mensagem traz a contagem de falhas e o primeiro erro."""
    (tmp_path / "quebrado.html").write_bytes(b"\xff\xfe\xfa invalido em utf-8")

    with pytest.raises(ValueError, match=r"1 arquivo\(s\) candidato\(s\), 1 com erro") as excinfo:
        cpopg_parse_manager(str(tmp_path))

    assert str(tmp_path) in str(excinfo.value)
    assert "Primeiro erro, em quebrado.html" in str(excinfo.value)


def test_cpopg_parse_manager_todos_falhando_mostra_as_notas_do_primeiro_erro(tmp_path, monkeypatch):
    """As notas do primeiro erro entram na mensagem, que o ``{erro}`` escondia."""
    (tmp_path / "quebrado.html").write_text("<html></html>", encoding="utf-8")

    falhar_leitura_em(
        monkeypatch, esaj_cpopg_parse, "cpopg_parse_single", "quebrado.html",
        erro=lambda _mensagem: com_nota(ValueError("marcação ilegível"), "Os arquivos baixados ficaram em /tmp/x."),
    )
    with pytest.raises(ValueError, match=r"quebrado\.html: ValueError\('marcação ilegível'\) Os arquivos baixados"):
        cpopg_parse_manager(str(tmp_path))


def test_cpopg_parse_manager_arquivo_quebrado_vira_linha_de_falha(tmp_path):
    """Um arquivo quebrado ao lado de um legível vira linha com ``motivo_falha`` e entra num aviso."""
    pasta = tmp_path / "10093677620178260344"
    pasta.mkdir()
    valido = pasta / "show_outros_assuntos.html"
    valido.write_text(load_sample("tjsp", "cpopg/show_outros_assuntos.html"), encoding="utf-8")
    quebrado = pasta / "quebrado.html"
    quebrado.write_bytes(b"\xff\xfe\xfa invalido em utf-8")

    with pytest.warns(UserWarning, match=r"cpopg_parse: 1 leitura\(s\) de arquivo falharam.*quebrado\.html"):
        result = cpopg_parse_manager(str(tmp_path))

    assert list(result) == CPOPG_TABELAS
    basicos = result["basicos"]
    assert basicos[["file_path", "id_processo", "motivo_falha"]].to_dict("records") == [
        {"file_path": str(valido), "id_processo": "1009367-76.2017.8.26.0344", "motivo_falha": None},
        {"file_path": str(quebrado), "id_processo": "1009367-76.2017.8.26.0344", "motivo_falha": "resposta_inesperada"},
    ]
    assert basicos.index.tolist() == [0, 1]  # a linha de falha continua a numeração, sem índice repetido
    assert basicos.iloc[1].drop(["file_path", "id_processo", "motivo_falha"]).isna().all()


@pytest.mark.parametrize(
    ("sample_name", "basic_values", "party_values", "n_movimentacoes", "petition"),
    [
        pytest.param(
            "show_outros_assuntos.html",
            {
                "id_processo": "1009367-76.2017.8.26.0344",
                "classe": "Procedimento do Juizado Especial da Fazenda Pública",
                "assunto": "Repetição de indébito",
                "foro": "Foro de Marília",
                "vara": "Vara da Fazenda Pública",
                "juiz": "WALMIR IDALENCIO DOS SANTOS CRUZ",
                "data_distribuicao": "06/06/2017 às 09:08 - Livre",
                "valor_acao": "R$         10.000,00",
                "situacao": "Extinto",
                "tipo_distribuicao": "Livre",
                "controle": "2017/006364",
                "area": "Cível",
                "outros_assuntos": "ICMS/ Imposto sobre Circulação de Mercadorias",
            },
            {
                "tipo": "Reqte",
                "nome": "Parte Ficticia 1",
                "advogados": ["Advogado Ficticio 1", "Advogado Ficticio 2"],
                "reu_preso": False,
            },
            35,
            {"data": "06/07/2017", "tipo": "Contestação"},
            id="principal",
        ),
        pytest.param(
            "show_incidente.html",
            {
                "id_processo": "0000564-95.2025.8.26.0068",
                "classe": "Cumprimento de sentença",
                "assunto": "Atraso de vôo",
                "foro": "Foro de Barueri",
                "vara": "1ª Vara do Juizado Especial Cível e Criminal",
                "juiz": None,
                "data_distribuicao": "27/11/2024 às 18:14",
                "valor_acao": None,
                "situacao": "Extinto",
                "tipo_distribuicao": None,
                "processo_principal": "1013762-56.2023.8.26.0068",
                "controle": "2023/002711",
                "area": "Cível",
            },
            {
                "tipo": "Exeqte",
                "nome": "Exequente Ficticio",
                "advogados": ["Advogado do Exequente"],
                "reu_preso": False,
            },
            0,
            {"data": "13/02/2025", "tipo": "Pedido de Expedição de Mandado de Levantamento"},
            id="incidente",
            marks=_SEM_MOVIMENTACOES,
        ),
    ],
)
def test_cpopg_parse_sample_contract(sample_name, basic_values, party_values, n_movimentacoes, petition):
    """Ordem dos campos e forma das tabelas no processo principal e no incidente.

    ``show_outros_assuntos.html`` é o arquivo que o ``cpopg_download`` grava, com as
    movimentações; ``show_incidente.html`` é a página crua, sem elas, no modelo de
    incidente (CNJ dentro de ``span.unj-larger``, sem ``#numeroProcesso``, e com
    "Processo principal"). Das petições diversas, confere uma petição real.
    """
    sample_path = _SAMPLES / sample_name
    result = cpopg_parse_single_html(str(sample_path))

    assert list(result) == CPOPG_TABELAS
    assert list(result["basicos"].columns) == ["file_path", *basic_values]
    assert result["basicos"].iloc[0].to_dict() == {"file_path": str(sample_path), **basic_values}
    assert list(result["partes"].columns) == ["file_path", "tipo", "nome", "advogados", "reu_preso"]
    assert result["partes"].iloc[0].to_dict() == {"file_path": str(sample_path), **party_values}
    assert list(result["movimentacoes"].columns) == _COLUNAS_MOVIMENTACOES
    assert len(result["movimentacoes"]) == n_movimentacoes
    peticoes = result["peticoes_diversas"]
    assert list(peticoes.columns) == ["file_path", "data", "tipo"]
    assert petition in peticoes[["data", "tipo"]].to_dict("records")


def test_cpopg_parse_movimentacoes_gravadas_pelo_download():
    """Movimentações que o ``cpopg_download`` junta à página: com e sem documento vinculado."""
    sample_path = _SAMPLES / "show_outros_assuntos.html"

    movimentacoes = cpopg_parse_single_html(str(sample_path))["movimentacoes"]

    primeira = movimentacoes.iloc[0]
    assert (primeira["data"], primeira["movimento"], primeira["observacao"]) == (
        "08/04/2025", "Arquivado Definitivamente", "",
    )
    assert pd.isna(primeira["cd_documento"])
    assert primeira["documento_publico"] is None
    com_documento = movimentacoes[movimentacoes["cd_documento"].notna()]
    assert com_documento.iloc[0].to_dict() == {
        "file_path": str(sample_path),
        "data": "08/04/2025",
        "movimento": "Trânsito em Julgado às partes",
        "observacao": (
            "Certifico e dou fé que a r. Sentença transitou em julgado em 17/02/2025. "
            "Certifico ainda que, não havendo atos a cumprir, o processo foi definitivamente "
            "baixado no sistema."
        ),
        "cd_documento": "96501176",
        "documento_publico": False,
        "caminho_documento": None,
    }


def test_cpopg_parse_avisa_movimentacoes_nao_carregadas():
    """Página salva sem a lista carregada avisa em vez de parecer processo sem movimentações."""
    with pytest.warns(UserWarning, match="não traz as movimentações"):
        result = cpopg_parse_single_html(str(_SAMPLES / "show_principal.html"))

    assert result["movimentacoes"].empty


@_SEM_MOVIMENTACOES
@pytest.mark.parametrize(
    ("sample_name", "n_peticoes", "primeira"),
    [
        ("search.html", 27, ("14/02/2024", "Emenda à Inicial")),
        ("show_principal.html", 4, ("17/02/2025", "Contestação")),
        ("show_incidente.html", 1, ("13/02/2025", "Pedido de Expedição de Mandado de Levantamento")),
        (
            "show_sociedade_advogados.html",
            5,
            ("24/02/2021", "Impugnação aos Embargos à Execução Fiscal (ART. 17, DA LEI 6.830/80)"),
        ),
    ],
)
def test_cpopg_parse_peticoes_diversas_ignora_separador_do_cabecalho(sample_name, n_peticoes, primeira):
    """A linha separadora do ``<thead>`` (duas ``<td>`` vazias) não vira petição."""
    peticoes = cpopg_parse_single_html(str(_SAMPLES / sample_name))["peticoes_diversas"]

    assert len(peticoes) == n_peticoes
    assert (peticoes[["data", "tipo"]] != "").all(axis=None)
    assert tuple(peticoes.iloc[0][["data", "tipo"]]) == primeira


@_SEM_MOVIMENTACOES
def test_cpopg_parse_principal_situacao_e_advogada():
    """Situação vem do labelSituacaoProcesso, não da etiqueta de prioridade; "Advogada:" separa como "Advogado:".

    As partes vêm da lista completa (``tableTodasPartes``), com os 9 autores;
    a tabela principal mostra só o primeiro e a ré.
    """
    result = cpopg_parse_single_html(str(_SAMPLES / "show_principal.html"))

    assert result["basicos"].iloc[0]["situacao"] == "Extinto"
    partes = result["partes"]
    assert len(partes) == 10
    assert partes.iloc[0][["tipo", "nome"]].tolist() == ["Reqte", "Autor Um"]
    assert partes.iloc[0]["advogados"] == ["Advogado Ficticio", "Advogada Ficticia"]
    assert partes.iloc[8]["nome"] == "Autor Nove"
    assert partes.iloc[9][["tipo", "nome"]].tolist() == ["Reqda", "AZUL LINHAS AÉREAS BRASILEIRAS"]
    assert partes.iloc[9]["advogados"] == ["Advogado da Re"]
    assert not partes["nome"].str.contains("Advogad").any()


@_SEM_MOVIMENTACOES
def test_cpopg_parse_processo_em_andamento_sem_situacao(tmp_path):
    """Sem etiqueta de situação no cabeçalho, a coluna sai ``None``."""
    result = _ler_com_troca(
        tmp_path, "show_principal.html", '<span id="labelSituacaoProcesso" class="unj-tag">Extinto</span>', "",
    )

    assert result["basicos"].iloc[0]["situacao"] is None


def test_cpopg_parse_movimento_com_documento_vinculado():
    """Na tabela antiga, a descrição das linhas com documento fica dentro do link."""
    movimentacoes = cpopg_parse_single_html(str(_SAMPLES / "search.html"))["movimentacoes"]

    assert len(movimentacoes) == 118
    assert movimentacoes["movimento"].ne("").all()
    assert movimentacoes.iloc[1]["movimento"] == "Certidão de Cartório Expedida"


@pytest.mark.parametrize("rotulo", ["Soc. Advogados:", "Def. Púb:", "Procurador:"])
def test_cpopg_parse_separa_representante_por_qualquer_rotulo(tmp_path, rotulo):
    """Qualquer rótulo de representante separa o nome da parte, não só "Advogado:"/"Advogada:".

    O sample traz "Soc. Advogados:" (baixado com ``baixar_movimentacoes=False``);
    "Def. Púb:" e "Procurador:" aparecem em outros processos e trocam só o texto do rótulo.
    """
    result = _ler_com_troca(tmp_path, "show_sociedade_advogados.html", "Soc. Advogados:", rotulo)

    partes = result["partes"]
    assert partes[["tipo", "nome"]].values.tolist() == [
        ["Embargte", "Banco Bradesco S.A."],
        ["Embargdo", "PREFEITURA MUNICIPAL DE TANABI"],
    ]
    assert partes["advogados"].tolist() == [["Advogado do Banco"], ["PROCURADORIA DO MUNICÍPIO DE TANABI"]]
    assert result["movimentacoes"].empty


@pytest.mark.parametrize(
    ("rotulo", "chave"),
    [
        (
            "Remessa à Câmara Competência até Juízo Órgão Cônjuge Observações Último Freqüência",
            "remessa_a_camara_competencia_ate_juizo_orgao_conjuge_observacoes_ultimo_frequencia",
        ),
        ("Crèche Maître Flûte Naïf", "creche_maitre_flute_naif"),
        ("Nº de controle", "n_de_controle"),
        ("1ª Vara:", "1_vara"),
    ],
    ids=["vogais_do_portugues", "acento_fora_do_portugues", "ordinal_masculino_sai", "ordinal_feminino_sai"],
)
def test_cpopg_parse_campo_dinamico_tira_qualquer_acento_e_so_o_acento(tmp_path, rotulo, chave):
    """O rótulo de um campo dinâmico vira a chave sem acento; "º" e "ª" não são acento e saem da chave.

    O sample traz só "Área", "Distribuição" e "Valor da ação"; o rótulo aqui
    troca o texto de "Controle" para exercitar as demais letras.
    """
    result = _ler_com_troca(
        tmp_path, "show_outros_assuntos.html", 'class="unj-label">Controle<', f'class="unj-label">{rotulo}<',
    )

    basicos = result["basicos"].iloc[0]
    assert basicos[chave] == "2017/006364"
    assert "controle" not in basicos.index


def test_cpopg_parse_rotulo_dinamico_preenche_campo_que_o_id_nao_achou(tmp_path):
    """O rótulo "Valor da ação" preenche ``valor_acao`` quando a div do valor vem sem o id ``valorAcaoProcesso``.

    Os campos que o seletor por id já preencheu ficam com o valor do seletor.
    """
    result = _ler_com_troca(tmp_path, "show_outros_assuntos.html", '<div id="valorAcaoProcesso">', "<div>")

    basicos = result["basicos"].iloc[0]
    assert basicos["valor_acao"] == "R$         10.000,00"
    assert basicos["data_distribuicao"] == "06/06/2017 às 09:08 - Livre"
