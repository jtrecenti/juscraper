"""Offline contract tests for TJSP cpopg.

Mocks the request flows against samples captured by
``tests/fixtures/capture/tjsp.py``. Validates that the public ``.cpopg()``
call returns a dict of DataFrames with the expected keys and minimum
schema.

HTML flow: GET ``cpopg/search.do?…`` → scraper extracts one
``processo.codigo`` → saves the search response itself (the eSAJ returns
the process details directly when the CNJ is unique).
"""
import warnings
from contextlib import nullcontext
from datetime import date

import numpy as np
import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from tests._esaj._cpopg import TABELAS
from tests._helpers import (
    chamadas_para,
    linhas_com_none,
    load_sample,
    load_sample_bytes,
    params_enviados,
    rotas_enviadas,
    trocar,
)
from tests.tjsp._cpopg_contract import (
    CD_INCIDENTE,
    CNJ,
    CNJ_INCIDENTE,
    CNJ_INEXISTENTE,
    CURSOR_PAGINA_2,
    CURSOR_PAGINA_3,
    ESAJ,
    _registrar_busca_incidente,
    _registrar_busca_por_cnj,
    _registrar_pagina_movimentacoes,
)
from tests.tjsp._pasta_do_composto import arquivos_alheios, intactos, pasta_da_chamada_fixa, pastas_da_chamada

CPOPG_BASICOS_MIN = {"processo", "classe", "assunto"}


# ---------- consulta ----------------------------------------------------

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

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ)

    assert isinstance(result, dict)
    assert set(result.keys()) >= set(TABELAS)
    basicos = result["basicos"]
    assert isinstance(basicos, pd.DataFrame)
    assert set(basicos.columns) >= CPOPG_BASICOS_MIN
    assert len(basicos) == 1
    assert basicos.iloc[0]["processo"] == CNJ


@responses.activate
def test_baixar_cpopg_usa_diretorio_sem_alterar_download_path(tmp_path, mocker):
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

    scraper.cpopg_download(CNJ, diretorio=alternativo)

    assert (alternativo / "cpopg").is_dir()
    assert not (caminho / "cpopg").exists()
    assert scraper.download_path == str(caminho)


# ---------- processo que falha não some (#460) ------------

CNJ_SEM_CONEXAO = "1000000-00.2024.8.26.0001"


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
    assert basicos[["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ, "motivo_falha": None},
        {"processo": CNJ_INEXISTENTE, "motivo_falha": "nao_encontrado"},
        {"processo": CNJ_SEM_CONEXAO, "motivo_falha": "conexao"},
    ]
    assert basicos.iloc[0]["classe"] is not None
    assert basicos.iloc[1:].drop(columns=["id_cnj", "processo", "motivo_falha"]).isna().all().all()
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

    assert result["basicos"][["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ_INEXISTENTE, "motivo_falha": "nao_encontrado"},
        {"processo": "123", "motivo_falha": "entrada_invalida"},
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

    assert result["basicos"][["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ, "motivo_falha": "http_503"},
    ]
    assert len(responses.calls) == 5


def test_cpopg_lote_so_com_entrada_invalida_nao_deixa_pasta_da_chamada(tmp_path):
    """Sem nenhuma requisição, ``cpopg`` devolve as linhas sem erro e apaga a pasta da chamada."""
    pasta = tmp_path / "download"

    with pytest.warns(UserWarning, match="123: entrada_invalida"):
        # Entrada inválida de propósito.
        result = jus.scraper("tjsp", download_path=str(pasta)).cpopg(["123", float("nan")])  # type: ignore[list-item]

    assert result["basicos"]["motivo_falha"].tolist() == ["entrada_invalida", "entrada_invalida"]
    assert result["basicos"]["processo"].iloc[0] == "123"
    assert pastas_da_chamada(pasta, "cpopg") == []


@responses.activate
def test_cpopg_busca_com_dois_processos_liga_as_tabelas_pelo_codigo(tmp_path, mocker):
    """Os dois processos que a busca lista saem com o número pedido e o código de cada um em todas as tabelas (#1467).

    Antes, só ``file_path``, o caminho de um arquivo já apagado, ligava as tabelas, e nada dizia o número pedido.
    """
    mocker.patch("time.sleep")
    paginas = {"8L0002YR00000": "show_outros_assuntos.html", "DY00007260000": "show_criminal.html"}
    _registrar_busca_por_cnj(
        CNJ, body=load_sample_bytes("tjsp", "cpopg/search_lista.html"), content_type="text/html; charset=utf-8",
    )
    for codigo, nome in paginas.items():
        responses.add(
            responses.GET,
            f"{ESAJ}/cpopg/show.do",
            body=load_sample_bytes("tjsp", f"cpopg/{nome}"),
            content_type="text/html; charset=utf-8",
            match=[query_param_matcher({"processo.codigo": codigo}, strict_match=False)],
        )
    _registrar_busca_por_cnj(
        CNJ_INEXISTENTE, body=load_sample_bytes("tjsp", "cpopg/search_sem_informacoes.html"),
        content_type="text/html;charset=UTF-8",
    )
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.warns(UserWarning, match=f"{CNJ_INEXISTENTE}: nao_encontrado"):
        tabelas = scraper.cpopg([CNJ, CNJ_INEXISTENTE], baixar_movimentacoes=False)

    assert linhas_com_none(tabelas["basicos"][["id_cnj", "cd_processo", "motivo_falha"]]) == [
        *({"id_cnj": CNJ, "cd_processo": codigo, "motivo_falha": None} for codigo in paginas),
        {"id_cnj": CNJ_INEXISTENTE, "cd_processo": None, "motivo_falha": "nao_encontrado"},
    ]
    assert set(tabelas["partes"]["cd_processo"]) == set(paginas)
    for tabela in tabelas.values():
        por_codigo = tabela.merge(tabelas["basicos"], on=["id_cnj", "cd_processo"], suffixes=("", "_basicos"))
        assert len(por_codigo) == len(tabela)


# ---------- movimentações sob demanda ---------------------

# Resposta do eSAJ quando recusa uma página de movimentações.
RECUSA_MOVIMENTACOES = (
    '<div class="mensagemErroMovimentacoes">\n\tNão foi possível realizar a operação '
    "requisitada, tente novamente mais tarde.\n</div>\n"
)


@responses.activate
def test_cpopg_html_carrega_todas_as_paginas_de_movimentacoes(tmp_path, mocker):
    """A página só traz o botão; o download segue o cursor até a última página."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ_INCIDENTE)

    assert [params_enviados(r).get("cursor") for r in chamadas_para("carregarMovimentacoesAjax.do")] == [
        None, CURSOR_PAGINA_2, CURSOR_PAGINA_3,
    ]
    movimentacoes = result["movimentacoes"]
    assert len(movimentacoes) == 14
    assert movimentacoes["movimento"].ne("").all()
    primeira, ultima = movimentacoes.iloc[0], movimentacoes.iloc[-1]
    assert (primeira["data"], primeira["movimento"]) == (
        date(2025, 11, 12), "Trânsito em Julgado às partes - Proc. em Andamento",
    )
    assert primeira["observacao"].startswith("CERTIDÃO - TRÂNSITO EM JULGADO")
    assert (ultima["data"], ultima["movimento"]) == (
        date(2025, 1, 27), "Execução/Cumprimento de Sentença Iniciada (o)",
    )
    assert movimentacoes["data"].is_monotonic_decreasing
    basicos = result["basicos"].iloc[0]
    assert basicos["processo"] == CNJ_INCIDENTE
    assert basicos["situacao"] == "Extinto"


@responses.activate
@pytest.mark.parametrize(("sleep_time", "pausa"), [(0.5, 0.5), (300, 60)])
def test_cpopg_pausa_entre_os_pedidos_do_mesmo_processo(tmp_path, pausas, sleep_time, pausa):
    """Todos os pedidos saem a ``sleep_time`` um do outro, com o teto de 60 s, que a sessão aguenta."""
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)

    assert jus.scraper("tjsp", download_path=str(tmp_path), sleep_time=sleep_time).cpopg_download(CNJ_INCIDENTE) == {}

    pedidos = rotas_enviadas()
    assert pedidos[-3:] == ["carregarMovimentacoesAjax.do"] * 3
    assert pausas == [pausa] * (len(pedidos) - 1)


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

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ_INCIDENTE)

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

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ_INCIDENTE)

    assert len(chamadas_para("search.do")) == 2
    assert len(result["movimentacoes"]) == 14


@responses.activate
def test_cpopg_html_para_quando_o_cursor_se_repete(tmp_path, mocker):
    """Cursor repetido não avança a paginação: o processo fica sem arquivo, com o motivo no retorno e no aviso."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    pagina_2 = trocar(load_sample("tjsp", "cpopg/movimentacoes_pagina_2.html"), CURSOR_PAGINA_3, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2, body=pagina_2)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    erro = mocker.patch("juscraper.courts._esaj.cpopg_download.logger.error")

    with pytest.warns(UserWarning, match=f"{CNJ_INCIDENTE}: resposta_inesperada"):
        falhas = scraper.cpopg_download(CNJ_INCIDENTE)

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
        falhas = scraper.cpopg_download(CNJ_INCIDENTE)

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
        falhas = scraper.cpopg_download(CNJ_INCIDENTE)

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
        falhas = scraper.cpopg_download(CNJ_INCIDENTE)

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

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ_INCIDENTE)

    assert len(chamadas_para("search.do")) == 2
    assert len(result["movimentacoes"]) == 14


@responses.activate
def test_cpopg_html_sem_movimentacoes_nao_chama_o_ajax(tmp_path, mocker):
    """Com ``baixar_movimentacoes=False`` não há requisição de movimentações nem aviso."""
    mocker.patch("time.sleep")
    _registrar_busca_incidente()

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(
        CNJ_INCIDENTE, baixar_movimentacoes=False,
    )

    assert not chamadas_para("carregarMovimentacoesAjax.do")
    assert result["movimentacoes"].empty
    assert result["basicos"].iloc[0]["situacao"] == "Extinto"


_CONTAINER = '<div id="containerMovimentacoes"></div>'


def _registrar_incidente_com(container):
    """A busca do incidente com ``container`` no lugar do container vazio das movimentações, e as três páginas delas."""
    pagina = trocar(load_sample("tjsp", "cpopg/show_incidente.html"), _CONTAINER, container)
    # O bloco do botão "Exibir movimentações" também sai com outro atributo antes do id.
    botao = 'id="containerExibirMovimentacoes"'
    pagina = trocar(pagina, f"<div {botao}", f'<div class="x" {botao}')
    _registrar_busca_por_cnj(CNJ_INCIDENTE, body=pagina, content_type="text/html;charset=UTF-8")
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)


OUTRAS_MARCACOES = pytest.mark.parametrize(
    "container",
    [
        '<div class="x" id="containerMovimentacoes"></div>',
        "<div id='containerMovimentacoes' class='x'></div>",
        '<div id="containerMovimentacoes">Carregando...</div>',
        f'<!-- {_CONTAINER} --><div class="x" id="containerMovimentacoes"></div>',
        '<div id="containerMovimentacoes"><table><tbody id="tabelaPrimeiraPaginaMovimentacoes"></tbody></table></div>',
        '<div id="containerMovimentacoes"><table><tr class="movimentacaoProcesso"><td>x</td></tr></table></div>',
    ],
    ids=["outro_atributo_antes", "aspas_simples", "texto_de_carregamento", "comentario_antes",
         "tabela_sem_linhas_dentro", "linha_do_outro_grau"],
)


@OUTRAS_MARCACOES
@responses.activate
def test_cpopg_container_com_outra_marcacao_recebe_as_movimentacoes(tmp_path, mocker, container):
    """Antes, o processo saía sem movimentações e sem ``motivo_falha``; o salvo sem elas também é baixado de novo."""
    mocker.patch("time.sleep")
    _registrar_incidente_com(container)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    # Sem as movimentações, nenhum pedido delas nem aviso.
    scraper.cpopg_download(CNJ_INCIDENTE, baixar_movimentacoes=False)
    assert not chamadas_para("carregarMovimentacoesAjax.do")
    assert scraper.cpopg_parse(str(tmp_path / "cpopg"))["movimentacoes"].empty

    # O segundo download completa o arquivo, e o terceiro não pede mais nada.
    for _ in range(2):
        scraper.cpopg_download(CNJ_INCIDENTE)
    assert len(chamadas_para("search.do")) == 2
    assert len(chamadas_para("carregarMovimentacoesAjax.do")) == 3
    assert len(scraper.cpopg_parse(str(tmp_path / "cpopg"))["movimentacoes"]) == 14


@pytest.mark.parametrize("com_botao", [True, False])
@responses.activate
def test_cpopg_container_que_ja_traz_linhas_fica_como_veio(tmp_path, mocker, com_botao):
    """As linhas da página não se repetem nem somem, mesmo sem o id da tabela e com o botão que as pediria."""
    mocker.patch("time.sleep")
    linha = '<tr class="containerMovimentacao"><td>01/02/2024</td><td></td><td>Baixa</td></tr>'
    cheio = f'<div id="containerMovimentacoes"><table>{linha}</table></div>'
    _registrar_incidente_com(cheio + ('<button id="btnExibirMovimentacoes"></button>' if com_botao else ""))

    tabelas = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ_INCIDENTE)

    assert tabelas["movimentacoes"]["movimento"].tolist() == ["Baixa"]
    assert not chamadas_para("carregarMovimentacoesAjax.do")


@responses.activate
def test_cpopg_container_que_nao_se_acha_no_html_sai_resposta_inesperada(tmp_path, mocker):
    """Uma busca só, nenhum pedido da lista, e nada na pasta."""
    mocker.patch("time.sleep")
    _registrar_incidente_com('<div title="a > b" id="containerMovimentacoes"></div>')

    with pytest.warns(UserWarning, match=f"{CNJ_INCIDENTE}: resposta_inesperada"):
        falhas = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg_download(CNJ_INCIDENTE)

    assert falhas == {CNJ_INCIDENTE: "resposta_inesperada"}
    assert len(responses.calls) == 1
    assert not list(tmp_path.rglob("*.html"))


@responses.activate
@pytest.mark.parametrize("anterior", ["sem_movimentacoes", "versao_antiga"])
def test_cpopg_download_com_movimentacoes_baixa_de_novo_o_salvo_sem_elas(tmp_path, mocker, anterior):
    """HTML salvo sem as movimentações não conta como baixado quando o download as pede."""
    mocker.patch("time.sleep")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    if anterior == "sem_movimentacoes":
        _registrar_busca_incidente()
        scraper.cpopg_download(CNJ_INCIDENTE, baixar_movimentacoes=False)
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

    scraper.cpopg_download(CNJ_INCIDENTE)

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

    scraper.cpopg_download(CNJ_INCIDENTE, baixar_movimentacoes=primeiro)
    scraper.cpopg_download(CNJ_INCIDENTE, baixar_movimentacoes=segundo)

    assert len(chamadas_para("search.do")) == 1


# ---------- method: removido ----------------------------------------------

@pytest.mark.parametrize(
    ("args", "kwargs", "mensagem"),
    [
        ((), {"method": "html"}, "unexpected keyword argument 'method'"),
        ((), {"method": "api"}, "unexpected keyword argument 'method'"),
        (("html",), {}, "positional argument"),
    ],
    ids=["html", "api", "posicional"],
)
@pytest.mark.parametrize("metodo", ["cpopg", "cpopg_download", "cposg", "cposg_download"])
@responses.activate
def test_method_removido_levanta_type_error_sem_rede(tmp_path, metodo, args, kwargs, mensagem):
    """``method``, removido depois da 0.7.0, levanta ``TypeError``, por nome ou na 2ª posição, sem requisição.

    Na posição, o ``"html"`` não vira ``diretorio`` do ``*_download``, que vai só por nome.
    """
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.raises(TypeError, match=mensagem):
        getattr(scraper, metodo)(CNJ, *args, **kwargs)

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
    assert result["basicos"][["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": "1009367-76.2017.8.26.0344", "motivo_falha": None},
        {"processo": CNJ, "motivo_falha": "resposta_inesperada"},
        {"processo": CNJ_SEM_CONEXAO, "motivo_falha": "conexao"},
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

    assert result["basicos"][["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ, "motivo_falha": None},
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

    assert result["basicos"][["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ, "motivo_falha": "resposta_inesperada"},
        {"processo": CNJ_SEM_CONEXAO, "motivo_falha": "conexao"},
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

    assert result["basicos"][["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ, "motivo_falha": None},
        {"processo": CNJ_SEM_CONEXAO, "motivo_falha": "conexao"},
        {"processo": "123", "motivo_falha": "entrada_invalida"},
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
    assert basicos[["processo", "motivo_falha"]].to_dict("records") == [{"processo": CNJ, "motivo_falha": None}]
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

    assert result["basicos"][["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": "123", "motivo_falha": "entrada_invalida"},
        {"processo": None, "motivo_falha": "entrada_invalida"},
    ]


@pytest.mark.parametrize("metodo", ["cpopg_download", "cposg_download"])
def test_download_devolve_chave_str_para_entrada_que_nao_e_texto(tmp_path, metodo):
    """As falhas saem com chave ``str``, a mesma que ``*_parse`` devolve em ``processo``; a célula vazia, ``""``."""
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

    aviso = pytest.warns(UserWarning, match=f"{CNJ}: http_503") if falha else nullcontext()
    with aviso:
        result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ)

    esperado: list[str | None] = ["http_503"] if falha else [None]
    assert result["basicos"]["motivo_falha"].tolist() == esperado
    assert intactos(alheios)
    assert pastas_da_chamada(tmp_path, "cpopg") == []
