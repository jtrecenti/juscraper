"""Contratos offline do ``cpopg`` nos tribunais eSAJ que o ganharam do TJSP (TJAC, TJAL, TJAM e TJCE).

Os samples são de ``tests/fixtures/capture/_esaj_cpopg.py``: a busca pelo
CNJ cai direto na página do processo, que já traz todas as movimentações
(``tabelaTodasMovimentacoes``), e cada documento público passa por
``abrirDocumentoVinculadoMovimentacao.do``, que redireciona (302) para a pasta
digital gravada em ``samples/documentos/``, e por ``getPDF.do`` com os
``parametros`` daquela pasta. O fluxo do TJSP, com as movimentações por AJAX,
está em ``tests/tjsp/``.
"""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts._esaj.base import EsajSearchScraper
from juscraper.courts._esaj.cpopg_parse import cpopg_parse_single
from juscraper.courts._esaj.pasta import documentos_vinculados, parse_parametros_pasta
from tests._helpers import (
    PDF_FALSO,
    chamadas_para,
    classe_da_sigla,
    load_sample,
    load_sample_bytes,
    params_enviados,
    rotas_enviadas,
)
from tests.fixtures.capture import tjac, tjal, tjam, tjce
from tests.fixtures.capture._esaj_cpopg import cnj_ficticio, parametros_da_busca

CNJS = {modulo.__name__.rsplit(".", 1)[1]: modulo.CPOPG_CNJ for modulo in (tjac, tjal, tjam, tjce)}
TRIBUNAIS = pytest.mark.parametrize("sigla", sorted(CNJS))
ROTA_DOCUMENTO = "abrirDocumentoVinculadoMovimentacao.do"
_HTML = "text/html;charset=UTF-8"


def base_url(sigla: str) -> str:
    classe: type[EsajSearchScraper] = classe_da_sigla(sigla)
    return classe.BASE_URL


def registrar_busca(sigla: str, cnj: str, sample: str = "cpopg/search.html") -> None:
    """``search.do`` de ``cnj`` respondendo com ``sample``, com os parâmetros que o raspador manda."""
    responses.add(
        responses.GET,
        f"{base_url(sigla)}cpopg/search.do",
        body=load_sample_bytes(sigla, sample),
        content_type=_HTML,
        match=[query_param_matcher(parametros_da_busca(cnj))],
    )


def publicos(sigla: str) -> list[str]:
    """Os ``cdDocumento`` públicos da página do processo, na ordem dela."""
    return [doc.cd_documento for doc in documentos_vinculados(load_sample(sigla, "cpopg/search.html")) if doc.publico]


def registrar_documento(sigla: str, cd_documento: str) -> None:
    """302 do eSAJ para a pasta gravada, a pasta e o ``getPDF.do`` dela."""
    redirecionamentos = json.loads(load_sample(sigla, "documentos/redirecionamentos.json"))
    destino = redirecionamentos[f"movimentacao_{cd_documento}"]
    responses.add(
        responses.GET,
        f"{base_url(sigla)}cpopg/{ROTA_DOCUMENTO}",
        status=302,
        headers={"Location": destino},
        match=[query_param_matcher({"cdDocumento": cd_documento}, strict_match=False)],
    )
    pasta = load_sample_bytes(sigla, f"documentos/pasta_{cd_documento}.html")
    responses.add(
        responses.GET,
        destino.split("?")[0],
        body=pasta,
        content_type=_HTML,
        match=[query_param_matcher(dict(parse_qsl(urlsplit(destino).query, keep_blank_values=True)))],
    )
    parametros = parse_parametros_pasta(pasta.decode("utf-8"))
    assert parametros is not None
    responses.add(
        responses.GET,
        f"{base_url(sigla)}pastadigital/getPDF.do",
        body=PDF_FALSO,
        content_type="application/pdf",
        match=[query_param_matcher(dict(parse_qsl(parametros, keep_blank_values=True)))],
    )


@TRIBUNAIS
@responses.activate
def test_cpopg_le_o_processo_com_todas_as_movimentacoes_da_pagina(sigla, tmp_path, mocker):
    """A página já traz a lista inteira: nenhum pedido ao ``carregarMovimentacoesAjax.do`` do TJSP."""
    mocker.patch("time.sleep")
    cnj = CNJS[sigla]
    registrar_busca(sigla, cnj)

    tabelas = jus.scraper(sigla, download_path=str(tmp_path)).cpopg(cnj)

    esperado = cpopg_parse_single(str(Path(__file__).parents[1] / sigla / "samples" / "cpopg" / "search.html"))
    basicos = tabelas["basicos"]
    assert basicos["id_processo"].tolist() == [cnj]
    assert basicos["motivo_falha"].tolist() == [None]
    assert basicos["classe"].tolist() == ["Procedimento Comum Cível"]
    assert len(tabelas["movimentacoes"]) == len(esperado["movimentacoes"]) > 20
    assert len(tabelas["partes"]) >= 2
    assert tabelas["movimentacoes"]["caminho_documento"].isna().all()
    assert rotas_enviadas() == ["search.do"]


@TRIBUNAIS
@responses.activate
def test_download_pecas_baixa_os_documentos_publicos(sigla, tmp_path, mocker):
    """Cada documento público sai pela pasta, na sessão que abriu o processo, e vai para ``diretorio``."""
    mocker.patch("time.sleep")
    cnj = CNJS[sigla]
    registrar_busca(sigla, cnj)
    documentos = publicos(sigla)
    for cd_documento in documentos:
        registrar_documento(sigla, cd_documento)
    diretorio = tmp_path / "pecas"

    tabelas = jus.scraper(sigla, download_path=str(tmp_path / "download")).cpopg(
        cnj, download_pecas=True, diretorio=diretorio,
    )

    assert [params_enviados(r)["cdDocumento"] for r in chamadas_para(ROTA_DOCUMENTO)] == documentos
    assert rotas_enviadas()[0] == "search.do"
    assert len(chamadas_para("getPDF.do")) == len(documentos)
    movimentacoes = tabelas["movimentacoes"].drop_duplicates("cd_documento").set_index("cd_documento")
    for cd_documento in documentos:
        caminho = Path(movimentacoes.loc[cd_documento, "caminho_documento"])
        assert caminho.parts[-4:] == ("cpopg", "".join(filter(str.isdigit, cnj)), "documentos", f"{cd_documento}.pdf")
        assert caminho.is_relative_to(diretorio)
        assert caminho.read_bytes() == PDF_FALSO


@TRIBUNAIS
@responses.activate
def test_numero_sem_processo_sai_nao_encontrado(sigla, tmp_path, mocker):
    mocker.patch("time.sleep")
    cnj = cnj_ficticio(9999999, 2024, CNJS[sigla][18:20], "0001")
    registrar_busca(sigla, cnj, "cpopg/search_sem_informacoes.html")

    with pytest.warns(UserWarning, match=rf"{sigla.upper()}Scraper\.cpopg: .*{cnj}: nao_encontrado"):
        tabelas = jus.scraper(sigla, download_path=str(tmp_path)).cpopg(cnj)

    assert tabelas["basicos"][["id_processo", "motivo_falha"]].values.tolist() == [[cnj, "nao_encontrado"]]
    assert tabelas["movimentacoes"].empty
