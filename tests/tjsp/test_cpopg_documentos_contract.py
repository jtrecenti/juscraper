"""Contratos offline de ``cpopg(..., download_pecas=True)`` no TJSP.

O processo é o incidente de ``test_cpopg_contract.py``: as movimentações
saem em três páginas do ``carregarMovimentacoesAjax.do``, com um documento
sob senha na página 1 (190277046) e dois públicos (186579563 na página 1,
175634201 na página 3). Cada documento público passa por
``abrirDocumentoVinculadoMovimentacao.do``, que redireciona (302) para a pasta
digital gravada em ``samples/documentos/``, e por ``getPDF.do`` com os
``parametros`` daquela pasta.
"""

import errno
import json
import re
import warnings
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pandas as pd
import pytest
import requests
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts._esaj.pasta import parse_parametros_pasta
from juscraper.courts.tjsp.client import _mover_documentos
from tests._helpers import (
    PDF_FALSO,
    chamadas_para,
    load_sample,
    load_sample_bytes,
    params_enviados,
    rotas_enviadas,
    timeout_enviado,
    url_enviada,
)
from tests.tjsp._pasta_do_composto import pastas_da_chamada
from tests.tjsp.test_cpopg_contract import (
    CNJ,
    CNJ_INCIDENTE,
    CURSOR_PAGINA_2,
    CURSOR_PAGINA_3,
    ESAJ,
    _registrar_busca_incidente,
    _registrar_pagina_movimentacoes,
)

PUBLICOS = ("186579563", "175634201")
SOB_SENHA = "190277046"
ROTA_DOCUMENTO = "abrirDocumentoVinculadoMovimentacao.do"
_REDIRECIONAMENTOS = json.loads(load_sample("tjsp", "documentos/redirecionamentos.json"))
_HTML = "text/html;charset=UTF-8"


def _registrar_processo():
    _registrar_busca_incidente()
    _registrar_pagina_movimentacoes(1)
    _registrar_pagina_movimentacoes(2, CURSOR_PAGINA_2)
    _registrar_pagina_movimentacoes(3, CURSOR_PAGINA_3)


def _registrar_documento(cd_documento, pasta=None, pdf=PDF_FALSO):
    """302 do eSAJ para a pasta gravada, a pasta (ou ``pasta``) e o ``getPDF.do`` dela."""
    destino = _REDIRECIONAMENTOS[f"movimentacao_{cd_documento}"]
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/{ROTA_DOCUMENTO}",
        status=302,
        headers={"Location": destino},
        match=[query_param_matcher({"cdDocumento": cd_documento}, strict_match=False)],
    )
    corpo = pasta if pasta is not None else load_sample_bytes("tjsp", f"documentos/pasta_{cd_documento}.html")
    responses.add(
        responses.GET,
        destino.split("?")[0],
        body=corpo,
        content_type=_HTML,
        match=[query_param_matcher(dict(parse_qsl(urlsplit(destino).query, keep_blank_values=True)))],
    )
    parametros = parse_parametros_pasta(load_sample("tjsp", f"documentos/pasta_{cd_documento}.html"))
    responses.add(
        responses.GET,
        f"{ESAJ}/pastadigital/getPDF.do",
        body=pdf,
        match=[query_param_matcher(dict(parse_qsl(parametros, keep_blank_values=True)))],
    )


def _documentos_pedidos():
    return [params_enviados(r)["cdDocumento"] for r in chamadas_para(ROTA_DOCUMENTO)]


def _indices(rota):
    return [i for i, enviada in enumerate(rotas_enviadas()) if enviada == rota]


@pytest.mark.parametrize("destino", ["destino", "download/destino"], ids=["fora", "dentro_de_download_path"])
@responses.activate
def test_download_pecas_baixa_so_os_publicos_e_move_para_diretorio(tmp_path, mocker, destino):
    """``diretorio`` vale também dentro de ``download_path``: o composto só apaga a pasta da chamada."""
    mocker.patch("time.sleep")
    _registrar_processo()
    for cd in PUBLICOS:
        _registrar_documento(cd)
    download_path, diretorio = tmp_path / "download", tmp_path / destino

    result = jus.scraper("tjsp", download_path=str(download_path)).cpopg(
        CNJ_INCIDENTE, download_pecas=True, diretorio=diretorio
    )

    assert _documentos_pedidos() == list(PUBLICOS)
    # A pasta só libera documento de página que a sessão já carregou: os
    # pedidos de documento vêm depois da última página de movimentações.
    assert min(_indices(ROTA_DOCUMENTO)) > max(_indices("carregarMovimentacoesAjax.do"))
    assert len(chamadas_para("getPDF.do")) == 2
    assert pastas_da_chamada(download_path, "cpopg") == []

    movimentacoes = result["movimentacoes"].set_index("cd_documento", drop=False)
    assert len(result["movimentacoes"]) == 14
    assert movimentacoes.loc[SOB_SENHA, "documento_publico"] is False
    assert movimentacoes.loc[SOB_SENHA, "caminho_documento"] is None
    for cd in PUBLICOS:
        caminho = Path(movimentacoes["caminho_documento"].loc[cd])
        assert movimentacoes.loc[cd, "documento_publico"] is True
        assert caminho.is_relative_to(diretorio)
        assert caminho.parts[-2:] == ("documentos", f"{cd}.pdf")
        assert caminho.read_bytes() == PDF_FALSO
    sem_documento = result["movimentacoes"]["cd_documento"].isna()
    assert sem_documento.sum() == 11
    assert result["movimentacoes"].loc[sem_documento, "caminho_documento"].isna().all()
    assert sorted(p.name for p in diretorio.rglob("*") if p.is_file()) == [f"{cd}.pdf" for cd in sorted(PUBLICOS)]


@responses.activate
def test_cpopg_sem_download_pecas_nao_pede_documento(tmp_path, mocker):
    mocker.patch("time.sleep")
    _registrar_processo()

    result = jus.scraper("tjsp", download_path=str(tmp_path)).cpopg(CNJ_INCIDENTE)

    assert _documentos_pedidos() == []
    movimentacoes = result["movimentacoes"].set_index("cd_documento", drop=False)
    assert movimentacoes.loc[PUBLICOS[0], "documento_publico"] is True
    assert result["movimentacoes"]["caminho_documento"].isna().all()


@responses.activate
def test_reexecucao_pede_so_o_pdf_que_falta(tmp_path, mocker):
    """Sem PDF faltando, o processo não é baixado de novo; com um faltando, só ele é pedido."""
    mocker.patch("time.sleep")
    _registrar_processo()
    for cd in PUBLICOS:
        _registrar_documento(cd)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    scraper.cpopg_download(CNJ_INCIDENTE, download_pecas=True)
    pdfs = {p.stem: p for p in tmp_path.rglob("*.pdf")}
    assert set(pdfs) == set(PUBLICOS)

    responses.calls.reset()
    scraper.cpopg_download(CNJ_INCIDENTE, download_pecas=True)
    assert len(responses.calls) == 0

    pdfs[PUBLICOS[1]].unlink()
    scraper.cpopg_download(CNJ_INCIDENTE, download_pecas=True)
    assert _documentos_pedidos() == [PUBLICOS[1]]
    assert pdfs[PUBLICOS[1]].read_bytes() == PDF_FALSO


@pytest.mark.parametrize("quebrado", [b"", b"<html>erro</html>"], ids=["vazio", "html"])
@responses.activate
def test_reexecucao_pede_de_novo_o_pdf_vazio_ou_html(tmp_path, mocker, quebrado):
    """O arquivo que não começa com ``%PDF-`` conta como PDF faltando: o processo é refeito, e só ele é pedido."""
    mocker.patch("time.sleep")
    _registrar_processo()
    for cd in PUBLICOS:
        _registrar_documento(cd)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    scraper.cpopg_download(CNJ_INCIDENTE, download_pecas=True)
    quebrado_no_destino = next(p for p in tmp_path.rglob("*.pdf") if p.stem == PUBLICOS[1])
    quebrado_no_destino.write_bytes(quebrado)
    responses.calls.reset()

    scraper.cpopg_download(CNJ_INCIDENTE, download_pecas=True)

    assert _documentos_pedidos() == [PUBLICOS[1]]
    assert quebrado_no_destino.read_bytes() == PDF_FALSO


@responses.activate
def test_parse_nao_aponta_para_pdf_vazio(tmp_path, mocker):
    """O parser segue a regra do download: o arquivo que não começa com ``%PDF-`` não é o PDF do documento."""
    mocker.patch("time.sleep")
    _registrar_processo()
    for cd in PUBLICOS:
        _registrar_documento(cd)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    scraper.cpopg_download(CNJ_INCIDENTE, download_pecas=True)
    next(p for p in tmp_path.rglob("*.pdf") if p.stem == PUBLICOS[1]).write_bytes(b"")

    movimentacoes = scraper.cpopg_parse(str(tmp_path))["movimentacoes"].set_index("cd_documento")

    assert movimentacoes.loc[PUBLICOS[0], "caminho_documento"] is not None
    assert movimentacoes.loc[PUBLICOS[1], "caminho_documento"] is None


@responses.activate
def test_download_sem_pecas_e_reexecucao_com_pecas_completa_os_pdfs(tmp_path, mocker):
    """Um download anterior sem ``download_pecas`` não impede o pedido dos PDFs depois."""
    mocker.patch("time.sleep")
    _registrar_processo()
    for cd in PUBLICOS:
        _registrar_documento(cd)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    scraper.cpopg_download(CNJ_INCIDENTE)
    assert _documentos_pedidos() == []

    scraper.cpopg_download(CNJ_INCIDENTE, download_pecas=True)
    assert _documentos_pedidos() == list(PUBLICOS)


@responses.activate
def test_falha_de_documento_vira_aviso_e_o_processo_fica(tmp_path, mocker):
    """Recusa da pasta e resposta sem ``%PDF`` não derrubam o processo nem gravam PDF."""
    mocker.patch("time.sleep")
    _registrar_processo()
    _registrar_documento(PUBLICOS[0], pasta=load_sample_bytes("tjsp", "documentos/acesso_nao_validado.html"))
    _registrar_documento(PUBLICOS[1], pdf=b"<html>sessao expirada</html>")

    with pytest.warns(UserWarning, match="documento") as avisos:
        result = jus.scraper("tjsp", download_path=str(tmp_path / "d")).cpopg(
            CNJ_INCIDENTE, download_pecas=True, diretorio=str(tmp_path / "destino")
        )

    mensagens = " ".join(str(a.message) for a in avisos)
    assert f"{PUBLICOS[0]}: resposta_inesperada" in mensagens
    assert f"{PUBLICOS[1]}: nao_pdf" in mensagens
    assert len(result["movimentacoes"]) == 14
    assert result["movimentacoes"]["caminho_documento"].isna().all()
    assert len(result["basicos"]) == 1
    assert not list((tmp_path / "destino").rglob("*.pdf"))
    assert not list(tmp_path.rglob("*.tmp"))


@pytest.mark.parametrize(
    ("resposta", "motivo"),
    [({"status": 500}, "http_500"), ({"body": requests.ReadTimeout("prazo")}, "timeout")],
)
@responses.activate
def test_erro_de_rede_em_documento_vira_aviso(tmp_path, mocker, resposta, motivo):
    mocker.patch("time.sleep")
    _registrar_processo()
    _registrar_documento(PUBLICOS[0])
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/{ROTA_DOCUMENTO}",
        match=[query_param_matcher({"cdDocumento": PUBLICOS[1]}, strict_match=False)],
        **resposta,
    )

    with pytest.warns(UserWarning, match=f"{PUBLICOS[1]}: {motivo}"):
        jus.scraper("tjsp", download_path=str(tmp_path)).cpopg_download(CNJ_INCIDENTE, download_pecas=True)

    assert len(chamadas_para("search.do")) == 1
    assert [p.stem for p in tmp_path.rglob("*.pdf")] == [PUBLICOS[0]]
    assert list(tmp_path.rglob("*.html"))


@pytest.mark.parametrize(
    ("kwargs", "mensagem"),
    [
        ({"baixar_movimentacoes": False, "download_pecas": True, "diretorio": "x"}, "baixar_movimentacoes=True"),
        ({"download_pecas": True}, "exige diretorio"),
        ({"diretorio": "x"}, "exige diretorio"),
    ],
)
@responses.activate
def test_cpopg_recusa_combinacao_invalida_sem_pedido(tmp_path, kwargs, mensagem):
    kwargs = {**kwargs, **({"diretorio": str(tmp_path / "destino")} if "diretorio" in kwargs else {})}
    scraper = jus.scraper("tjsp", download_path=str(tmp_path / "download"))

    with pytest.raises(ValidationError, match=mensagem):
        scraper.cpopg(CNJ_INCIDENTE, **kwargs)

    assert len(responses.calls) == 0


@pytest.mark.parametrize(
    ("kwargs", "mensagem"),
    [
        ({"baixar_movimentacoes": False}, "baixar_movimentacoes=True"),
    ],
)
@responses.activate
def test_cpopg_download_recusa_download_pecas_sem_links(tmp_path, kwargs, mensagem):
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.raises(ValidationError, match=mensagem):
        scraper.cpopg_download(CNJ_INCIDENTE, download_pecas=True, **kwargs)

    assert len(responses.calls) == 0


@pytest.mark.parametrize(
    ("erro", "motivo"),
    [
        (requests.exceptions.ChunkedEncodingError("corpo cortado"), "conexao"),
        (requests.exceptions.TooManyRedirects("laço"), "resposta_inesperada"),
        (requests.exceptions.ContentDecodingError("gzip cortado"), "resposta_inesperada"),
    ],
)
@responses.activate
def test_erro_de_requests_no_documento_vira_aviso_e_nao_refaz_o_processo(tmp_path, mocker, erro, motivo):
    """Um erro de requests num documento não pode subir ao retry, que refaria o processo e o perderia.

    A conexão que cai no meio do corpo sai ``conexao``; o erro fora do
    vocabulário, ``resposta_inesperada``.
    """
    mocker.patch("time.sleep")
    _registrar_processo()
    _registrar_documento(PUBLICOS[0])
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/{ROTA_DOCUMENTO}",
        body=erro,
        match=[query_param_matcher({"cdDocumento": PUBLICOS[1]}, strict_match=False)],
    )

    with pytest.warns(UserWarning, match=f"{PUBLICOS[1]}: {motivo}"):
        jus.scraper("tjsp", download_path=str(tmp_path)).cpopg_download(CNJ_INCIDENTE, download_pecas=True)

    assert len(chamadas_para("search.do")) == 1
    assert [p.stem for p in tmp_path.rglob("*.pdf")] == [PUBLICOS[0]]
    assert len(list(tmp_path.rglob("*.html"))) == 1


def _show_antigo(codigo, cd_documento):
    """Página de processo no layout com a lista inteira, com uma movimentação e um documento público."""
    return (
        '<html><body><div class="unj-entity-header"></div><table><tbody id="tabelaTodasMovimentacoes">'
        '<tr class="containerMovimentacao"><td>01/01/2025</td><td></td><td>'
        f'<a class="linkMovVincProc" id="linkMovVincProc-{cd_documento}" '
        f'href="/cpopg/{ROTA_DOCUMENTO}?processo.codigo={codigo}&cdDocumento={cd_documento}">Sentença</a>'
        "</td></tr></tbody></table></body></html>"
    )


def _registrar_listagem(incidentes):
    """Busca em lista, com um link de ``show.do`` por incidente."""
    listagem = "".join(f'<a href="/cpopg/show.do?processo.codigo={codigo}">x</a>' for codigo in incidentes)
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/search.do",
        body=f'<div id="listagemDeProcessos">{listagem}</div>',
        content_type=_HTML,
    )


def _url_show(codigo):
    return re.compile(rf"{re.escape(ESAJ)}/+cpopg/show\.do\?processo\.codigo={codigo}$")


@responses.activate
def test_varios_incidentes_baixam_os_pdfs_de_cada_um_antes_do_show_seguinte(tmp_path, mocker):
    """Com a busca em lista, o PDF de cada incidente sai antes de a sessão abrir o incidente seguinte."""
    mocker.patch("time.sleep")
    incidentes = {"1W001AAAA0000": PUBLICOS[0], "1W001BBBB0000": PUBLICOS[1]}
    _registrar_listagem(incidentes)
    for codigo, cd_documento in incidentes.items():
        responses.add(responses.GET, _url_show(codigo), body=_show_antigo(codigo, cd_documento), content_type=_HTML)
        responses.add(
            responses.GET,
            f"{ESAJ}/cpopg/{ROTA_DOCUMENTO}",
            body=load_sample_bytes("tjsp", f"documentos/pasta_{cd_documento}.html"),
            content_type=_HTML,
            match=[query_param_matcher({"cdDocumento": cd_documento}, strict_match=False)],
        )
        parametros = parse_parametros_pasta(load_sample("tjsp", f"documentos/pasta_{cd_documento}.html"))
        responses.add(
            responses.GET,
            f"{ESAJ}/pastadigital/getPDF.do",
            body=PDF_FALSO,
            match=[query_param_matcher(dict(parse_qsl(parametros, keep_blank_values=True)))],
        )

    jus.scraper("tjsp", download_path=str(tmp_path)).cpopg_download(CNJ_INCIDENTE, download_pecas=True)

    rotas = rotas_enviadas()
    assert rotas == [
        "search.do",
        "show.do",
        ROTA_DOCUMENTO,
        "getPDF.do",
        "show.do",
        ROTA_DOCUMENTO,
        "getPDF.do",
    ]
    assert _documentos_pedidos() == list(PUBLICOS)
    assert sorted(p.stem for p in tmp_path.rglob("*.pdf")) == sorted(PUBLICOS)
    assert len(list(tmp_path.rglob("*.html"))) == 2


@responses.activate
def test_todo_pedido_do_cpopg_tem_timeout(tmp_path, mocker):
    """Busca, show.do, movimentações, pasta e getPDF saem com prazo: conexão parada não trava o lote (#484)."""
    mocker.patch("time.sleep")
    _registrar_processo()
    for cd in PUBLICOS:
        _registrar_documento(cd)
    codigo_lista = "1W001AAAA0000"
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/search.do",
        body=f'<div id="listagemDeProcessos"><a href="/cpopg/show.do?processo.codigo={codigo_lista}">x</a></div>',
        content_type=_HTML,
        match=[query_param_matcher({"dadosConsulta.valorConsultaNuUnificado": CNJ}, strict_match=False)],
    )
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/show.do",
        body=_show_antigo(codigo_lista, PUBLICOS[0]),
        content_type=_HTML,
    )

    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    scraper.cpopg_download([CNJ_INCIDENTE, CNJ], download_pecas=True)

    rotas = set(rotas_enviadas())
    assert rotas >= {"search.do", "show.do", "carregarMovimentacoesAjax.do", ROTA_DOCUMENTO, "getPDF.do"}
    sem_timeout = [url_enviada(c.request) for c in responses.calls if timeout_enviado(c.request) is None]
    assert sem_timeout == []


@responses.activate
def test_processo_refeito_nao_pede_de_novo_o_documento_do_incidente_ja_baixado(tmp_path, mocker):
    """O incidente já completo não é refeito quando outro erro refaz a busca; a falha do documento sai uma vez.

    A busca lista dois incidentes; o documento do primeiro estoura o prazo, e
    o ``show.do`` do segundo cai uma vez. A nova tentativa refaz a busca e só o
    segundo incidente: o primeiro, com as movimentações e a falha do
    documento, fica como estava. O documento que falhou é pedido de novo no
    próximo download com ``download_pecas`` na mesma pasta.
    """
    mocker.patch("time.sleep")
    incidentes = {"1W001AAAA0000": PUBLICOS[1], "1W001BBBB0000": PUBLICOS[0]}
    _registrar_listagem(incidentes)
    for indice, (codigo, cd_documento) in enumerate(incidentes.items()):
        if indice == 1:
            responses.add(responses.GET, _url_show(codigo), body=requests.ConnectionError("rede"))
        responses.add(responses.GET, _url_show(codigo), body=_show_antigo(codigo, cd_documento), content_type=_HTML)
    _registrar_documento(PUBLICOS[0])
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/{ROTA_DOCUMENTO}",
        body=requests.ReadTimeout("prazo"),
        match=[query_param_matcher({"cdDocumento": PUBLICOS[1]}, strict_match=False)],
    )

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        jus.scraper("tjsp", download_path=str(tmp_path)).cpopg_download(CNJ_INCIDENTE, download_pecas=True)

    assert len(chamadas_para("search.do")) == 2
    assert [dict(parse_qsl(urlsplit(str(c.url)).query))["processo.codigo"] for c in chamadas_para("show.do")] == [
        "1W001AAAA0000", "1W001BBBB0000", "1W001BBBB0000",
    ]
    assert _documentos_pedidos() == [PUBLICOS[1], PUBLICOS[0]]
    mensagens = [str(a.message) for a in avisos if "documento público" in str(a.message)]
    assert len(mensagens) == 1
    assert mensagens[0].count(f"{PUBLICOS[1]}: timeout") == 1
    assert "1 download(s) de documento público falharam" in mensagens[0]


def test_mover_documentos_que_falha_nao_deixa_pdf_cortado_no_diretorio(tmp_path, mocker):
    """Com ``diretorio`` em outro disco, a gravação que cai no meio não deixa o PDF com o nome final.

    O PDF da pasta da chamada fica. Antes, o ``shutil.move`` entre discos
    copiava direto no destino, e o PDF cortado ficava lá, tomado por baixado
    na chamada seguinte.
    """
    origem = tmp_path / "chamada"
    documento = origem / "cpopg" / "1" / "documentos" / "10.pdf"
    documento.parent.mkdir(parents=True)
    documento.write_bytes(PDF_FALSO)
    movimentacoes = pd.DataFrame({"caminho_documento": [str(documento)]})
    # A primeira troca é a do PDF entre discos; a segunda, a do temporário no destino.
    mocker.patch.object(
        Path, "replace", side_effect=[OSError(errno.EXDEV, "outro disco"), OSError(errno.ENOSPC, "disco cheio")]
    )

    with pytest.raises(OSError, match="disco cheio"):
        _mover_documentos(movimentacoes, str(origem), tmp_path / "destino")

    assert not any(p.is_file() for p in (tmp_path / "destino").rglob("*"))
    assert documento.read_bytes() == PDF_FALSO
