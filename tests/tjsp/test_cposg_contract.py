"""Offline contract tests for TJSP cposg.

HTML flow: GET ``cposg/search.do``, which returns the process page itself or
a modal/listing whose processes each come from ``show.do``. The CNJ used here
gets the process page from the search, and the scraper saves it under its
``cdProcesso`` value. The page leaves the movements to
``carregarMovimentacoesAjax.do`` (five rows per page, next page by
``cursor``), which the scraper follows and writes into the saved HTML.
"""
import warnings
from contextlib import nullcontext
from datetime import date

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts._esaj.cposg_parse import cposg_parse_manager, cposg_parse_single_html
from juscraper.courts._esaj.processo import parse_cursor
from tests._helpers import (
    caminho_do_sample,
    chamadas_para,
    load_sample,
    load_sample_bytes,
    params_enviados,
    relogio_do_intervalo,
    rotas_enviadas,
    timeout_enviado,
    trocar,
    trocar_todas,
    url_enviada,
)
from tests.tjsp._cposg_contract import (
    CD_PROCESSO,
    CNJ,
    CNJ_SEM_INFORMACOES,
    CPOSG_COLUNAS_ORDENADAS,
    ESAJ,
    _registrar_busca,
    _registrar_busca_sem_informacoes,
    _registrar_movimentacoes,
    registrar_busca_do_cposg,
)
from tests.tjsp._pasta_do_composto import arquivos_alheios, intactos, pastas_da_chamada

CPOSG_BASICOS_MIN = {"id_original", "classe", "status"}


# ---------- consulta ----------------------------------------------------

@responses.activate
def test_cposg_html_simple_response(tmp_path, mocker):
    """HTML flow — a busca abre o processo, com as movimentações das cinco páginas AJAX."""
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_movimentacoes()

    df = jus.scraper("tjsp", download_path=str(tmp_path)).cposg(CNJ)

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    assert set(df.columns) >= CPOSG_BASICOS_MIN
    assert list(df.columns) == CPOSG_COLUNAS_ORDENADAS
    row = df.iloc[0]
    assert row["classe"] == "Apelação Cível"
    assert row["relator"] is not None
    movimentacoes = row["movimentacoes"]
    assert len(movimentacoes) == 24
    assert movimentacoes[:2] == [
        {
            "data": date(2025, 6, 25),
            "movimento": "Expedido Certidão de Baixa de Recurso",
            "descricao": "Certidão de Baixa de Recurso - [Digital]",
        },
        {"data": date(2025, 6, 25), "movimento": "Baixa Definitiva", "descricao": ""},
    ]
    datas = [mov["data"] for mov in movimentacoes]
    assert datas[-1] == date(2025, 2, 5)
    assert len(set(map(str, movimentacoes))) == len(movimentacoes)


@responses.activate
def test_cposg_html_movimentacoes_fora_do_formato_falha_alto(tmp_path, mocker, caplog):
    """Sem a sessão do processo, o eSAJ devolve a página sem a tabela: nada é gravado, e o CNJ sai com o motivo."""
    mocker.patch("time.sleep")
    _registrar_busca()
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/carregarMovimentacoesAjax.do",
        body=load_sample_bytes("tjsp", "cposg/open.html"),
        status=200,
        content_type="text/html;charset=UTF-8",
    )

    with pytest.warns(
        UserWarning, match=rf"TJSPScraper\.cposg: 1 consulta\(s\) de processo falharam.*{CNJ}: resposta_inesperada",
    ):
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cposg(CNJ)

    assert df[["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ, "motivo_falha": "resposta_inesperada"},
    ]
    assert list(df.columns) == CPOSG_COLUNAS_ORDENADAS
    assert "a página 1 veio sem #tabelaMovimentacoesAjax" in caplog.text


@responses.activate
def test_cposg_html_pagina_seguinte_fora_do_formato_nao_corta_a_lista(tmp_path, mocker, caplog):
    """Página 2 sem a linha de metadados (sessão perdida) não encerra a lista em silêncio."""
    mocker.patch("time.sleep")
    _registrar_busca()
    primeira = load_sample("tjsp", "cposg/movimentacoes_pagina_1.html")
    url = f"{ESAJ}/cposg/carregarMovimentacoesAjax.do"
    responses.add(responses.GET, url, body=primeira, match=[query_param_matcher({"cdProcesso": CD_PROCESSO})])
    responses.add(
        responses.GET, url, body=load_sample_bytes("tjsp", "cposg/open.html"),
        match=[query_param_matcher({"cdProcesso": CD_PROCESSO, "cursor": parse_cursor(primeira) or ""})],
    )

    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cposg(CNJ)

    assert df["motivo_falha"].tolist() == ["resposta_inesperada"]
    assert "a página 2 veio sem #metaPaginaMovimentacoes" in caplog.text


@responses.activate
def test_baixar_cposg_usa_diretorio_sem_alterar_download_path(tmp_path, mocker):
    """O destino alternativo do HTML não deve alterar o destino configurado."""
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_movimentacoes()
    caminho = tmp_path / "padrao"
    alternativo = tmp_path / "alternativo"
    scraper = jus.scraper("tjsp", download_path=str(caminho))

    scraper.cposg_download(CNJ, diretorio=alternativo)

    assert (alternativo / "cposg").is_dir()
    assert not (caminho / "cposg").exists()
    assert scraper.download_path == str(caminho)


@responses.activate
def test_cposg_processo_sem_informacoes_sai_como_nao_encontrado(tmp_path, mocker):
    """O número que o 2º grau não tem sai numa linha ``nao_encontrado``, e o aviso o nomeia."""
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_movimentacoes()
    _registrar_busca_sem_informacoes()

    with pytest.warns(UserWarning, match=f"{CNJ_SEM_INFORMACOES}: nao_encontrado.*segredo de justiça"):
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cposg([CNJ_SEM_INFORMACOES, CNJ])

    assert df[["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ, "motivo_falha": None},
        {"processo": CNJ_SEM_INFORMACOES, "motivo_falha": "nao_encontrado"},
    ]
    assert df["classe"].iloc[0] is not None


@responses.activate
def test_cposg_so_processo_sem_informacoes_avisa_e_devolve_a_linha(tmp_path, mocker):
    """Só o número sem informações: uma linha ``nao_encontrado``, com as colunas de sempre."""
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_busca_sem_informacoes()

    with pytest.warns(UserWarning, match=CNJ_SEM_INFORMACOES):
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cposg(CNJ_SEM_INFORMACOES)

    assert df[["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ_SEM_INFORMACOES, "motivo_falha": "nao_encontrado"},
    ]
    assert list(df.columns) == CPOSG_COLUNAS_ORDENADAS


@responses.activate
def test_cposg_so_processo_sem_informacoes_nao_le_o_cpopg(tmp_path, mocker):
    """Com o ``cpopg/`` no mesmo ``download_path``, o número sem informações não traz processo de 1º grau.

    O parse devolve só a linha do número, com o motivo que o download gravou.
    """
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_busca_sem_informacoes()
    cpopg = tmp_path / "cpopg" / "10001497120248260346"
    cpopg.mkdir(parents=True)
    (cpopg / "10001497120248260346.html").write_bytes(load_sample_bytes("tjsp", "cposg/show_com_incidentes.html"))
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.warns(UserWarning, match=CNJ_SEM_INFORMACOES):
        scraper.cposg_download(CNJ_SEM_INFORMACOES)
    with pytest.warns(UserWarning, match=f"cposg_parse: .*{CNJ_SEM_INFORMACOES}: nao_encontrado"):
        df = scraper.cposg_parse(str(tmp_path))

    assert df[["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ_SEM_INFORMACOES, "motivo_falha": "nao_encontrado"},
    ]


@responses.activate
def test_cposg_outra_mensagem_do_esaj_nao_vira_processo(tmp_path, mocker, caplog):
    """Mensagem de erro do eSAJ na busca não é gravada como processo: o download falha e diz qual foi."""
    mocker.patch("time.sleep")
    _registrar_busca()
    responses.replace(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=load_sample_bytes("tjsp", "cposg/show.html"),
        status=200,
        content_type="text/html; charset=utf-8",
    )

    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        falhas = jus.scraper("tjsp", download_path=str(tmp_path)).cposg_download(CNJ)

    assert falhas == {CNJ: "resposta_inesperada"}
    assert "Não foi possível executar esta operação" in caplog.text
    assert not list(tmp_path.rglob("*.html"))


def _busca_trocando(antes: str, depois: str) -> None:
    """Busca e movimentações gravadas, com ``antes`` trocado por ``depois`` na página da busca."""
    _registrar_busca()
    _registrar_movimentacoes()
    _trocar_busca(trocar(load_sample("tjsp", "cposg/search_listagem.html"), antes, depois))


def _trocar_busca(corpo: str) -> None:
    """A busca de ``CNJ`` devolve ``corpo`` no lugar do sample."""
    responses.replace(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=corpo,
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher({"dePesquisaNuUnificado": CNJ}, strict_match=False)],
    )


@responses.activate
def test_cposg_pagina_do_processo_sem_cd_processo_nao_e_gravada(tmp_path, mocker, caplog):
    """A busca que abre o processo sem ``cdProcesso`` falha, como no acórdão por processo.

    Antes, a página virava ``<cnj>_cd_processo_simples.html``, sem o código que
    confere o processo.
    """
    mocker.patch("time.sleep")
    _busca_trocando(f'name="cdProcesso" value="{CD_PROCESSO}"', 'name="semCodigo" value=""')

    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        falhas = jus.scraper("tjsp", download_path=str(tmp_path)).cposg_download(CNJ)

    assert falhas == {CNJ: "resposta_inesperada"}
    assert "não traz o cdProcesso" in caplog.text
    assert "carregarMovimentacoesAjax.do" not in rotas_enviadas()
    assert not list(tmp_path.rglob("*.html"))


@responses.activate
def test_cposg_movimentacoes_saem_pelo_cd_processo_conferido(tmp_path, mocker):
    """As movimentações são pedidas com o ``cdProcesso`` conferido na página, não com o do JavaScript.

    Antes, o código vinha de ``cdProcessoMovimentacoes = '...'``, que a
    conferência da página não olha.
    """
    mocker.patch("time.sleep")
    _busca_trocando(f"cdProcessoMovimentacoes = '{CD_PROCESSO}'", "cdProcessoMovimentacoes = 'OUTRO'")

    falhas = jus.scraper("tjsp", download_path=str(tmp_path)).cposg_download(CNJ)

    assert falhas == {}
    pedidos = {params_enviados(req)["cdProcesso"] for req in chamadas_para("carregarMovimentacoesAjax.do")}
    assert pedidos == {CD_PROCESSO}
    assert len(list(tmp_path.rglob(f"*_cd_processo_{CD_PROCESSO}.html"))) == 1


@responses.activate
def test_todo_pedido_do_cposg_tem_timeout(tmp_path, mocker):
    """Busca, show.do (listagem e incidentes) e movimentações saem com prazo (#484)."""
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_movimentacoes()
    cnj_listagem, cnj_incidentes = "0000001-00.2024.8.26.0001", "0000002-00.2024.8.26.0001"
    respostas_da_busca = {
        cnj_listagem: (
            '<div id="listagemDeProcessos"><a class="linkProcesso" href="/cposg/show.do?processo.codigo=L1">x</a></div>'
        ),
        cnj_incidentes: '<div id="modalIncidentes"><input id="processoSelecionado" value="I1"></div>',
    }
    for cnj, corpo in respostas_da_busca.items():
        responses.add(
            responses.GET,
            f"{ESAJ}/cposg/search.do",
            body=corpo,
            content_type="text/html; charset=utf-8",
            match=[query_param_matcher({"dePesquisaNuUnificado": cnj}, strict_match=False)],
        )
    for codigo in ("L1", "I1"):
        responses.add(
            responses.GET,
            f"{ESAJ}/cposg/show.do",
            body=f'<html><div class="unj-entity-header"></div><input name="cdProcesso" value="{codigo}"></html>',
            content_type="text/html",
            match=[query_param_matcher({"processo.codigo": codigo})],
        )

    jus.scraper("tjsp", download_path=str(tmp_path)).cposg_download([CNJ, cnj_listagem, cnj_incidentes])

    rotas = rotas_enviadas()
    assert set(rotas) == {"search.do", "show.do", "carregarMovimentacoesAjax.do"}
    assert rotas.count("show.do") == 2
    sem_timeout = [url_enviada(c.request) for c in responses.calls if timeout_enviado(c.request) is None]
    assert sem_timeout == []


@responses.activate
def test_cposg_processo_que_falha_fica_no_dataframe_com_motivo_falha(tmp_path, mocker):
    """O CNJ cuja busca falha não some do DataFrame (#460): sai numa linha com o motivo, ao lado do lido.

    Antes, ele saía só no log, e o DataFrame trazia um processo de dois
    pedidos como se fosse o resultado inteiro.
    """
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_movimentacoes()
    sem_conexao = "1000000-00.2024.8.26.0001"
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=requests.ConnectionError("recusada"),
        match=[query_param_matcher({"dePesquisaNuUnificado": sem_conexao}, strict_match=False)],
    )

    aviso = rf"TJSPScraper\.cposg: 1 consulta\(s\) de processo falharam\. Falhas: {sem_conexao}: conexao"
    with pytest.warns(UserWarning, match=aviso):
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cposg([CNJ, sem_conexao])

    assert df[["id_cnj", "processo", "motivo_falha"]].to_dict("records") == [
        {"id_cnj": CNJ, "processo": CNJ, "motivo_falha": None},
        {"id_cnj": sem_conexao, "processo": sem_conexao, "motivo_falha": "conexao"},
    ]
    assert df.iloc[1].drop(["id_cnj", "processo", "motivo_falha"]).isna().all()
    assert list(df.columns) == CPOSG_COLUNAS_ORDENADAS


def test_cposg_parse_arquivo_ilegivel_vira_linha_com_motivo_falha(tmp_path):
    """Arquivo baixado que o parser recusa fica no DataFrame com ``resposta_inesperada``, e não só no log."""
    pasta = tmp_path / "cposg" / "10001497120248260346"
    pasta.mkdir(parents=True)
    (pasta / "10001497120248260346_cd_processo_X.html").write_bytes(b"\xff\xfe\xfa invalido em utf-8")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.warns(UserWarning, match=r"cposg_parse: 1 leitura\(s\) de arquivo falharam"):
        df = scraper.cposg_parse(str(tmp_path))

    assert df[["id_cnj", "cd_processo", "processo", "motivo_falha"]].to_dict("records") == [
        {"id_cnj": CNJ, "cd_processo": "X", "processo": CNJ, "motivo_falha": "resposta_inesperada"},
    ]


@responses.activate
def test_cposg_incidente_que_falha_nao_deixa_os_outros_como_processo_completo(tmp_path, mocker):
    """Com o modal de incidentes, a falha de um ``show.do`` não grava os anteriores: o CNJ sai só como falha.

    Antes, o primeiro incidente ficava na pasta e era lido como o processo,
    sem sinal de que faltavam os outros.
    """
    mocker.patch("time.sleep")
    cnj_modal = "1502870-48.2020.8.26.0161"
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=load_sample_bytes("tjsp", "acordao/modal_incidentes/search.html"),
        content_type="text/html;charset=UTF-8",
        match=[query_param_matcher({"dePesquisaNuUnificado": cnj_modal}, strict_match=False)],
    )
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/show.do",
        body='<html><div class="unj-entity-header"></div><input name="cdProcesso" value="RI009HVDD0000"></html>',
        content_type="text/html;charset=UTF-8",
        match=[query_param_matcher({"processo.codigo": "RI009HVDD0000"})],
    )
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/show.do",
        status=500,
        match=[query_param_matcher({"processo.codigo": "RI009HVDD12KW"})],
    )
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.warns(UserWarning, match=f"{cnj_modal}: http_500"):
        falhas = scraper.cposg_download(cnj_modal)

    assert falhas == {cnj_modal: "http_500"}
    assert not list(tmp_path.rglob("*.html"))


@responses.activate
def test_cposg_recursos_do_mesmo_numero_se_distinguem_por_cd_processo(tmp_path, mocker):
    """A apelação e os dois embargos dela saem em três linhas de mesmo número, cada uma com o seu código (#1467)."""
    mocker.patch("time.sleep")
    cnj_modal = "1502870-48.2020.8.26.0161"
    codigos = ["RI009HVDD0000", "RI009HVDD12KW", "RI009HVDD12KX"]
    registrar_busca_do_cposg(cnj_modal, load_sample_bytes("tjsp", "acordao/modal_incidentes/search.html"))
    for codigo in codigos:
        for rota, sample, parametro in (
            ("show.do", f"show_{codigo}", "processo.codigo"),
            ("carregarMovimentacoesAjax.do", f"movimentacoes_{codigo}_0", "cdProcesso"),
        ):
            # Só a primeira página das movimentações: o cursor sai, e a lista acaba nela.
            corpo = load_sample("tjsp", f"acordao/modal_incidentes/{sample}.html")
            cursor = parse_cursor(corpo) if rota != "show.do" else None
            responses.add(
                responses.GET,
                f"{ESAJ}/cposg/{rota}",
                body=corpo.replace(cursor, "") if cursor else corpo,
                content_type="text/html;charset=UTF-8",
                match=[query_param_matcher({parametro: codigo}, strict_match=False)],
            )

    df = jus.scraper("tjsp", download_path=str(tmp_path)).cposg(cnj_modal)

    assert df["id_cnj"].tolist() == [cnj_modal] * 3
    assert df["processo"].tolist() == [cnj_modal] * 3
    assert df["cd_processo"].tolist() == codigos


@responses.activate
def test_cposg_pagina_que_nao_e_de_processo_sai_como_falha(tmp_path, mocker):
    """A busca que volta com o formulário (sem processo nem mensagem) não some do DataFrame em silêncio."""
    mocker.patch("time.sleep")
    _registrar_busca()
    responses.replace(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=load_sample_bytes("tjsp", "cposg/open.html"),
        content_type="text/html; charset=utf-8",
    )

    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cposg(CNJ)

    assert df[["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ, "motivo_falha": "resposta_inesperada"},
    ]


@responses.activate
@pytest.mark.parametrize(("sleep_time", "pausa"), [(0.5, 0.5), (300, 60)])
def test_cposg_pausa_entre_os_pedidos_do_mesmo_processo(tmp_path, pausas, sleep_time, pausa):
    """A busca e cada página de movimentações saem a ``sleep_time`` uma da outra, até 60 s, que a sessão aguenta."""
    _registrar_busca()
    _registrar_movimentacoes()

    assert jus.scraper("tjsp", download_path=str(tmp_path), sleep_time=sleep_time).cposg_download(CNJ) == {}

    pedidos = rotas_enviadas()
    assert pedidos[-5:] == ["carregarMovimentacoesAjax.do"] * 5
    assert pausas == [pausa] * (len(pedidos) - 1)


@responses.activate
def test_cposg_pausa_entre_processos_tambem_depois_de_um_erro(tmp_path, mocker):
    """O processo que falha não encurta o intervalo até a busca seguinte: o eSAJ bloqueia buscas em sequência.

    Cada processo faz as cinco tentativas, com ``sleep_time`` entre elas, e o
    intervalo até o processo seguinte conta também do que falhou.
    """
    pausas = relogio_do_intervalo(mocker)  # o relógio parado; as tentativas também caem em ``pausas``
    sem_conexao = "1000000-00.2024.8.26.0001"
    responses.add(responses.GET, f"{ESAJ}/cposg/search.do", body=requests.ConnectionError("recusada"))

    with pytest.warns(UserWarning, match=f"{sem_conexao}: conexao"):
        jus.scraper("tjsp", download_path=str(tmp_path), sleep_time=0.5).cposg_download([sem_conexao, sem_conexao])

    assert pausas == [0.5] * 9  # 4 entre as tentativas de cada um e 1 entre os dois; nenhuma depois do último


@responses.activate
def test_cposg_falhas_de_download_e_de_leitura_saem_num_unico_aviso(tmp_path, mocker):
    """Lote com falha de download e de leitura avisa uma vez, com as duas; antes, saíam dois avisos."""
    mocker.patch("time.sleep")
    _registrar_busca()
    # A busca do CNJ volta com o cabeçalho de processo e o cdProcesso, e nada
    # mais: o download a grava, e a leitura não acha processo nela.
    _trocar_busca('<html><div class="unj-entity-header"></div><input name="cdProcesso" value="RI0001"/></html>')
    sem_conexao = "1000000-00.2024.8.26.0001"
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=requests.ConnectionError("recusada"),
        match=[query_param_matcher({"dePesquisaNuUnificado": sem_conexao}, strict_match=False)],
    )

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cposg([sem_conexao, CNJ])

    assert len(avisos) == 1
    mensagem = str(avisos[0].message)
    assert mensagem.startswith(
        "TJSPScraper.cposg: 2 consulta(s) de processo ou leitura(s) de arquivo falharam. "
        f"Falhas: {sem_conexao}: conexao; "
    )
    assert "resposta_inesperada (não é a página de um processo)" in mensagem
    assert df[["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ, "motivo_falha": "resposta_inesperada"},
        {"processo": sem_conexao, "motivo_falha": "conexao"},
    ]


@responses.activate
def test_cposg_le_so_os_processos_do_lote(tmp_path, mocker):
    """Processo e falha de um ``cposg_download`` anterior na mesma pasta ficam fora do composto."""
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_movimentacoes()
    sem_conexao = "1000000-00.2024.8.26.0001"
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=requests.ConnectionError("recusada"),
        match=[query_param_matcher({"dePesquisaNuUnificado": sem_conexao}, strict_match=False)],
    )
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    with pytest.warns(UserWarning, match=f"{sem_conexao}: conexao"):
        scraper.cposg_download(sem_conexao)
    anterior = tmp_path / "cposg" / "10093677620178260344"
    anterior.mkdir(parents=True)
    (anterior / "show.html").write_text(load_sample("tjsp", "cposg/show.html"), encoding="utf-8")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = scraper.cposg(CNJ)

    assert df[["processo", "motivo_falha"]].to_dict("records") == [{"processo": CNJ, "motivo_falha": None}]


@responses.activate
def test_cposg_parse_devolve_o_processo_que_o_download_nao_baixou(tmp_path, mocker):
    """No fluxo em duas etapas, o CNJ que o download não baixou sai no DataFrame, como no ``cposg``."""
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_movimentacoes()
    sem_conexao = "1000000-00.2024.8.26.0001"
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=requests.ConnectionError("recusada"),
        match=[query_param_matcher({"dePesquisaNuUnificado": sem_conexao}, strict_match=False)],
    )
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.warns(UserWarning, match=rf"cposg_download: .*{sem_conexao}: conexao.*cposg_parse os devolve"):
        scraper.cposg_download([CNJ, sem_conexao])
    with pytest.warns(UserWarning, match=rf"cposg_parse: 1 consulta\(s\) de processo falharam.*{sem_conexao}"):
        df = scraper.cposg_parse(str(tmp_path))

    assert df[["processo", "motivo_falha"]].to_dict("records") == [
        {"processo": CNJ, "motivo_falha": None},
        {"processo": sem_conexao, "motivo_falha": "conexao"},
    ]


@responses.activate
def test_cposg_processo_baixado_antes_nao_sai_tambem_como_falha(tmp_path, mocker):
    """O CNJ já baixado na pasta que falha num download seguinte sai uma vez, pelo arquivo, sem linha de falha."""
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_movimentacoes()
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    scraper.cposg_download(CNJ)
    responses.replace(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=requests.ConnectionError("recusada"),
    )
    with pytest.warns(UserWarning, match=f"{CNJ}: conexao"):
        scraper.cposg_download(CNJ)

    df = scraper.cposg_parse(str(tmp_path))

    assert df[["processo", "motivo_falha"]].to_dict("records") == [{"processo": CNJ, "motivo_falha": None}]


@responses.activate
def test_cposg_show_do_com_pagina_de_erro_nao_vira_processo(tmp_path, mocker):
    """O ``show.do`` do incidente que responde 200 com a página de erro do eSAJ sai como falha, sem arquivo."""
    mocker.patch("time.sleep")
    _registrar_busca()
    responses.replace(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=load_sample_bytes("tjsp", "acordao/modal_incidentes/search.html"),
        content_type="text/html; charset=utf-8",
    )
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/show.do",
        body=load_sample_bytes("tjsp", "cposg/show.html"),
        content_type="text/html; charset=utf-8",
    )

    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        falhas = jus.scraper("tjsp", download_path=str(tmp_path)).cposg_download(CNJ)

    assert falhas == {CNJ: "resposta_inesperada"}
    assert not list(tmp_path.rglob("*.html"))


@responses.activate
def test_cposg_show_do_de_outro_processo_nao_e_gravado_com_o_codigo_pedido(tmp_path, mocker):
    """O ``show.do`` do incidente que devolve a página de outro incidente sai como falha, sem arquivo."""
    mocker.patch("time.sleep")
    _registrar_busca()
    responses.replace(
        responses.GET,
        f"{ESAJ}/cposg/search.do",
        body=load_sample_bytes("tjsp", "acordao/modal_incidentes/search.html"),
        content_type="text/html; charset=utf-8",
    )
    responses.add(
        responses.GET,
        f"{ESAJ}/cposg/show.do",
        # O modal lista a apelação (RI009HVDD0000) primeiro; o show.do devolve a página dos embargos.
        body=load_sample_bytes("tjsp", "acordao/modal_incidentes/show_RI009HVDD12KW.html"),
        content_type="text/html; charset=utf-8",
    )

    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        falhas = jus.scraper("tjsp", download_path=str(tmp_path)).cposg_download(CNJ)

    assert falhas == {CNJ: "resposta_inesperada"}
    assert not list(tmp_path.rglob("*.html"))


@pytest.mark.parametrize("falha", [False, True], ids=["sucesso", "falha"])
@responses.activate
def test_cposg_preserva_arquivos_que_ja_estavam_em_download_path(tmp_path, mocker, falha):
    """``cposg`` baixa numa pasta própria e apaga só ela; antes, apagava ``download_path`` inteiro."""
    mocker.patch("time.sleep")
    _registrar_busca()
    _registrar_movimentacoes()
    if falha:
        responses.replace(
            responses.GET,
            f"{ESAJ}/cposg/search.do",
            body=load_sample_bytes("tjsp", "cposg/open.html"),
            content_type="text/html; charset=utf-8",
        )
    alheios = arquivos_alheios(tmp_path, "cposg")

    aviso = pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada") if falha else nullcontext()
    with aviso:
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cposg(CNJ)

    esperado: list[str | None] = ["resposta_inesperada"] if falha else [None]
    assert df["motivo_falha"].tolist() == esperado
    assert intactos(alheios)
    assert pastas_da_chamada(tmp_path, "cposg") == []


# ---------- leitura dos samples (cposg_parse) ----------------------------


def test_cposg_parse_data_que_falta_sai_none(tmp_path):
    """A movimentação com a data que o eSAJ grava no lugar da que falta (30/12/1899) sai com ``data`` ``None``."""
    html = trocar(load_sample("tjsp", "cposg/show_com_incidentes.html"), "25/07/2022", "30/12/1899")
    arquivo = tmp_path / "show.html"
    arquivo.write_text(html, encoding="utf-8")

    movimentacoes = cposg_parse_single_html(arquivo)[0]["movimentacoes"]

    assert (movimentacoes[0]["data"], movimentacoes[0]["movimento"]) == (None, "Informação")
    assert movimentacoes[1]["data"] == date(2020, 10, 19)


def test_cposg_parse_complete_sample_contract():
    """Caracteriza cada coleção de uma página real com movimentações, partes, julgamento e 1ª instância.

    Sample real do 0022175-24.2003.8.26.0344, com os nomes das partes e dos
    advogados trocados por fictícios. Processo criminal, a página não traz
    "Valor da ação"; o rótulo "Volume / Apenso" vem no singular. Com incidentes
    na página, ``id_original`` e ``processo`` vêm do cabeçalho, não do link do incidente.
    """
    result = cposg_parse_single_html(caminho_do_sample("tjsp", "cposg/show_com_incidentes.html"))

    assert len(result) == 1
    row = result[0]
    assert list(row) == CPOSG_COLUNAS_ORDENADAS
    cabecalho = {
        "id_original": "0022175-24.2003.8.26.0344",
        "processo": "0022175-24.2003.8.26.0344",
        "status": "Encerrado",
        "classe": "Apelação Criminal",
        "assunto": "DIREITO PENAL-Crimes contra a vida-Homicídio Simples",
        "secao": "Direito Criminal",
        "orgao_julgador": "6ª Câmara de Direito Criminal",
        "area": "Criminal",
        "relator": "MACHADO DE ANDRADE",
        "valor_da_acao": None,
        "origem": "Comarca de Marília / Foro de Marília / 1ª Vara Criminal",
        "volume_apenso": "6 / 1",
    }
    assert {campo: row[campo] for campo in cabecalho} == cabecalho
    movimentacoes = row["movimentacoes"]
    assert len(movimentacoes) == 85
    assert movimentacoes[:2] == [
        {
            "data": date(2022, 7, 25),
            "movimento": "Informação",
            "descricao": "of. comunicando trânsito em julgado para defesa em 29.09.2021",
        },
        {
            "data": date(2020, 10, 19),
            "movimento": "Publicado em",
            "descricao": (
                "Disponibilizado em 16/10/2020\nTipo de publicação: Despacho\n"
                "Número do Diário Eletrônico: 3149"
            ),
        },
    ]
    assert {
        "data": date(2020, 10, 15),
        "movimento": "Processamento de Recursos Especial / Extraordinário Interpostos",
        "descricao": "",
    } in movimentacoes
    assert len(row["partes"]) == 9
    assert row["partes"][:3] == [
        {"id_parte": 1, "nome": "Fulano de Tal Apelante", "parte": "Apte/Apdo", "papel": "Apte/Apdo"},
        {"id_parte": 1, "nome": "Advogado Ficticio Um", "parte": "Apte/Apdo", "papel": "Advogado"},
        {
            "id_parte": 2,
            "nome": "Ministério Público do Estado de São Paulo",
            "parte": "Apdo/Apte",
            "papel": "Apdo/Apte",
        },
    ]
    assert row["historico"] == []
    assert [(decisao["data"], decisao["situacao"]) for decisao in row["decisoes"]] == [(date(2019, 8, 1), "Julgado")]
    assert row["decisoes"][0]["decisao"].startswith("Ante o exposto, negaram provimento ao recurso defensivo")
    assert row["composicao"] == [
        {"participacao": "Relator", "magistrado": "Machado de Andrade\xa0(42162)"},
        {"participacao": "Revisor", "magistrado": "José Raul Gavião de Almeida\xa0(33955)"},
        {"participacao": "3º", "magistrado": "Marco Antonio Marques da Silva"},
    ]
    assert row["primeira_inst"] == [
        {
            "id_1a_inst": "344.01.2003.022175-3",
            "foro": "Foro de Marília",
            "vara": "1ª Vara Criminal",
            "juiz": "José Augusto Franca Junior",
            "obs": "-",
        },
    ]


def test_cposg_parse_pagina_de_incidente():
    """Na página do incidente, o cabeçalho traz "Classe (CNJ)": ``processo`` é o CNJ e ``classe``, o resto.

    Sample real do incidente 50000 do 0022175-24.2003.8.26.0344
    (``show.do?processo.codigo=RI004MGQ412KW``), com os nomes das partes e
    dos advogados trocados por fictícios. É a página que o download grava
    para cada incidente quando a busca abre o modal de incidentes, como no
    1502870-48.2020.8.26.0161.
    """
    result = cposg_parse_single_html(caminho_do_sample("tjsp", "cposg/show_incidente.html"))

    assert len(result) == 1
    row = result[0]
    assert row["id_original"] == "0022175-24.2003.8.26.0344"
    assert row["processo"] == "0022175-24.2003.8.26.0344"
    assert row["classe"] == "Embargos de Declaração Criminal"
    assert row["status"] == "Encerrado"


def test_cposg_parse_pagina_sem_movimentacoes_avisa_e_le_o_resto():
    """Página como o eSAJ a serve, sem as movimentações: os demais campos saem, com aviso.

    As movimentações vêm do ``carregarMovimentacoesAjax.do``; o contrato
    ``test_cposg_html_simple_response`` cobre o arquivo que o download grava.
    """
    with pytest.warns(UserWarning, match="não traz as movimentações"):
        result = cposg_parse_single_html(caminho_do_sample("tjsp", "cposg/search_listagem.html"))

    assert len(result) == 1
    row = result[0]
    assert row["id_original"] == "1000149-71.2024.8.26.0346"
    assert row["classe"] == "Apelação Cível"
    assert row["assunto"] == "DIREITO DO CONSUMIDOR - Contratos de Consumo - Bancários"
    assert row["processo"] == "1000149-71.2024.8.26.0346"
    assert row["valor_da_acao"] == "72.896,87"
    assert row["volume_apenso"] == "1 / 0"
    assert row["movimentacoes"] == []
    assert len(row["partes"]) == 13
    assert row["partes"][:2] == [
        {"id_parte": 1, "nome": "Banco Bradesco S/A", "parte": "Apelante", "papel": "Apelante"},
        {"id_parte": 1, "nome": "Advogado Ficticio 1", "parte": "Apelante", "papel": "Advogado"},
    ]
    assert row["historico"] == []
    assert row["decisoes"] == [
        {"data": date(2025, 5, 24), "situacao": "Julgado", "decisao": "Negaram provimento ao recurso. V. U."},
    ]
    assert len(row["composicao"]) == 3
    assert row["primeira_inst"] == [
        {
            "id_1a_inst": "1000149-71.2024.8.26.0346(Principal)",
            "foro": "Foro de Martinópolis",
            "vara": "2ª Vara Judicial",
            "juiz": "Renata Esser de Souza",
            "obs": "-",
        },
    ]


def test_cposg_lote_vazio_devolve_a_tabela_vazia(tmp_path):
    """``cposg([])`` não pede nada nem cria a pasta, que o parse recusaria sem processo, como no ``cpopg([])``."""
    tabela = jus.scraper("tjsp", download_path=str(tmp_path)).cposg([])

    assert tabela.empty
    assert list(tabela.columns) == CPOSG_COLUNAS_ORDENADAS
    assert not (tmp_path / "cposg_composto").exists()


def test_cposg_parse_manager_ignora_arquivos_do_cpopg(tmp_path):
    """No mesmo ``download_path``, o cpopg grava ``cpopg/<id>/``: o cposg só lê ``cposg/``.

    Na pasta do cpopg vai uma página que o parser do cposg leria, de outro
    processo (1000149-71.2024.8.26.0346): se fosse lida, sairia na lista.
    """
    id_processo = "00221752420038260344"
    conteudos = {
        "cposg": load_sample("tjsp", "cposg/show_com_incidentes.html"),
        "cpopg": load_sample("tjsp", "cposg/search_listagem.html"),
    }
    for pasta, conteudo in conteudos.items():
        destino = tmp_path / pasta / id_processo
        destino.mkdir(parents=True)
        (destino / f"{id_processo}_cd_processo_X.html").write_text(conteudo, encoding="utf-8")

    result = cposg_parse_manager(str(tmp_path))

    assert result["processo"].tolist() == ["0022175-24.2003.8.26.0344"]


def _ler_cposg_com_trocas(tmp_path, sample: str, trocas: dict[str, str]) -> dict:
    """A linha de ``sample`` lida com cada trecho de ``trocas`` substituído em todas as ocorrências.

    Um trecho de marcação (``style``, ``<br/>``) se repete na página, e a troca vale para todas.
    """
    html = load_sample("tjsp", f"cposg/{sample}")
    for antes, depois in trocas.items():
        html = trocar_todas(html, antes, depois)
    arquivo = tmp_path / "processo.html"
    arquivo.write_text(html, encoding="utf-8")
    return cposg_parse_single_html(arquivo)[0]


def test_cposg_parse_formato_antigo(tmp_path):
    """No formato antigo, as movimentações saem iguais e o histórico de classes vem de ``#tdHistoricoDeClasses``.

    A tabela antiga é ``#tabelaTodasMovimentacoes``, sem ``<br>`` antes da
    descrição. Nenhum sample capturado está no formato antigo, e a página atual
    do 2º grau não mostra o histórico (ver
    ``juscraper.courts._esaj.secoes.tabela_do_historico_de_classes``): as trocas
    no sample atual seguem os seletores do parser.
    """
    historico = '<table id="tdHistoricoDeClasses"><tr><td>01/01/2025</td><td>Procedimento Comum Cível</td></tr></table>'
    row = _ler_cposg_com_trocas(tmp_path, "show_com_incidentes.html", {
        'id="tabelaMovimentacoesAjax"': 'id="tabelaTodasMovimentacoes"',
        '<br/>\n<span style="font-style: italic;">': '<span style="font-style: italic;">',
        "</body>": f"{historico}</body>",
    })

    do_sample = cposg_parse_single_html(caminho_do_sample("tjsp", "cposg/show_com_incidentes.html"))
    assert row["movimentacoes"] == do_sample[0]["movimentacoes"]
    assert row["historico"] == [["01/01/2025", "Procedimento Comum Cível"]]


@pytest.mark.parametrize(
    ("sample", "trocas", "esperado"),
    [
        pytest.param(
            "show_incidente.html",
            {"(0022175-24.2003.8.26.0344)": "", 'class="unj-tag"': 'class="outra"'},
            {
                "id_original": "0022175-24.2003.8.26.0344",
                "processo": "Embargos de Declaração Criminal",
                "classe": None,
                "status": None,
            },
            id="cabecalho-sem-cnj-nem-situacao",
        ),
        pytest.param(
            "show_incidente.html",
            {'class="unj-larger"': 'class="outra"', "processo.codigo": "processo.outro"},
            {"id_original": None, "processo": None},
            id="sem-cabecalho-nem-link-de-processo",
        ),
        pytest.param(
            "show_com_incidentes.html",
            {'unj-label">Relator<': 'unj-label">Outro<'},
            {"relator": "Machado de Andrade\xa0(42162)"},
            id="relator-da-composicao",
        ),
        pytest.param(
            "show_com_incidentes.html",
            {'unj-label">Relator<': 'unj-label">Outro<', "Machado de Andrade&nbsp;(42162)": ""},
            {"relator": None},
            id="relator-vazio-na-composicao",
        ),
        pytest.param(
            "show_com_incidentes.html",
            {
                'unj-label">Relator<': 'unj-label">Outro<',
                'style="margin-left:15px; margin-top:1px;"': 'style=""',
                "</body>": "<div>Relator: Nome Solto</div></body>",
            },
            {"relator": None},
            id="relator-so-em-texto-solto",
        ),
        pytest.param(
            "show_com_incidentes.html",
            {'id="tableTodasPartes"': 'id="outra"'},
            {"partes": [
                {"id_parte": 1, "nome": "Fulano de Tal Apelante", "parte": "Apte/Apdo", "papel": "Apte/Apdo"},
                {"id_parte": 1, "nome": "Advogado Ficticio Um", "parte": "Apte/Apdo", "papel": "Advogado"},
                {
                    "id_parte": 2,
                    "nome": "Ministério Público do Estado de São Paulo",
                    "parte": "Apdo/Apte",
                    "papel": "Apdo/Apte",
                },
                {"id_parte": 3, "nome": "Beltrano Assistente", "parte": "Assistente M.P", "papel": "Assistente M.P"},
                {"id_parte": 3, "nome": "Advogado Ficticio Dois", "parte": "Assistente M.P", "papel": "Advogado"},
                {"id_parte": 3, "nome": "Advogada Ficticia Tres", "parte": "Assistente M.P", "papel": "Advogada"},
            ]},
            id="so-as-partes-principais",
        ),
        pytest.param(
            "show_com_incidentes.html",
            {'<table id="tableTodasPartes"': 'Não há Partes<table id="tableTodasPartes"'},
            {"partes": []},
            id="nao-ha-partes",
        ),
        pytest.param(
            "show_com_incidentes.html",
            {'style="margin-left:15px; margin-top:1px;"': 'style=""', "Situação do julgamento": ""},
            {"decisoes": [], "composicao": [], "primeira_inst": [], "relator": "MACHADO DE ANDRADE"},
            id="sem-julgamento-composicao-e-1a-instancia",
        ),
    ],
)
def test_cposg_parse_pagina_sem_um_dos_blocos(tmp_path, sample, trocas, esperado):
    """Sem um bloco da página, o campo dele sai vazio ou vem da alternativa que o parser lê.

    Sem CNJ no cabeçalho, ``id_original`` vem do primeiro link de processo; sem
    o rótulo "Relator", o relator vem da composição; sem a lista completa de
    partes, da tabela principal. Cada caso troca um trecho de um sample real.
    """
    row = _ler_cposg_com_trocas(tmp_path, sample, trocas)

    assert {campo: row[campo] for campo in esperado} == esperado


def test_cposg_parse_parte_mantem_acento_e_ignora_nos_ocultos(tmp_path):
    """O tipo da parte mantém acento e barra; comentário, ``<script>`` e ``<style>`` na célula não entram no nome."""
    row = _ler_cposg_com_trocas(tmp_path, "show_com_incidentes.html", {
        "Apte/Apdo:&nbsp;": "Réu/Apdo:&nbsp;",
        "\t\t\t\t  Fulano de Tal Apelante\n": (
            "Fulano de Tal Apelante<!-- oculto --><script>var oculto = 1;</script><style>.oculto {}</style>"
        ),
    })

    assert row["partes"][:2] == [
        {"id_parte": 1, "nome": "Fulano de Tal Apelante", "parte": "Réu/Apdo", "papel": "Réu/Apdo"},
        {"id_parte": 1, "nome": "Advogado Ficticio Um", "parte": "Réu/Apdo", "papel": "Advogado"},
    ]
