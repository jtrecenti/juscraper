"""Contratos do resultado sem linha no PDPJ: o DataFrame vazio mantém as colunas.

Quem encadeia os métodos (``download_documents(documentos(cnjs))["texto"]``)
não pode receber ``KeyError`` quando nenhum processo tem documento. A saída
sem linha traz as mesmas colunas da saída com linhas, montada do mesmo sample.
"""
from __future__ import annotations

import json
import re

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.aggregators.pdpj.download import BASE_URL
from tests._helpers import load_sample

FAKE_TOKEN = (
    "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
    "eyJzdWIiOiJ0ZXN0IiwiZXhwIjo5OTk5OTk5OTk5LCJpYXQiOjE3MDAwMDAwMDB9."
)
PROC = "10029886420194014100"
SEM_REGISTROS = json.dumps({"code": 404, "message": "Não foram encontrados registros"})

# Método -> (sufixo do endpoint, sample, chave da lista na resposta).
METODOS_DE_LISTA = {
    "documentos": ("/documentos", "documentos/lista_normal.json", "documentos"),
    "movimentos": ("/movimentos", "movimentos/lista_normal.json", "movimentos"),
    "partes": ("/partes", "partes/lista_normal.json", "partes"),
}
MODOS_DE_DOWNLOAD = [
    {"with_text": True, "with_binary": False},
    {"with_text": False, "with_binary": True},
    {"with_text": True, "with_binary": True},
]


def _mk_scraper():
    s = jus.scraper("pdpj", sleep_time=0)
    s.auth(FAKE_TOKEN)
    return s


def _resposta_de_lista(metodo: str, *, vazia: bool) -> dict:
    _, sample, chave = METODOS_DE_LISTA[metodo]
    resposta: dict = json.loads(load_sample("pdpj", sample))
    if vazia:
        resposta[chave] = []
    return resposta


def _mock_lista(metodo: str, *, vazia: bool) -> None:
    sufixo = METODOS_DE_LISTA[metodo][0]
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}{sufixo}",
        json=_resposta_de_lista(metodo, vazia=vazia),
        status=200,
    )


def _mock_conteudos() -> None:
    """Responde ao texto e ao binário de qualquer documento."""
    for conteudo, body in (("texto", "texto qualquer\n"), ("binario", b"%PDF-1.4")):
        responses.add(
            responses.GET,
            re.compile(rf"{re.escape(BASE_URL)}/processos/[^/]+/documentos/[^/]+/{conteudo}"),
            body=body,
            status=200,
        )


def _colunas(df: pd.DataFrame) -> list[str]:
    return [str(coluna) for coluna in df.columns]


@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_lista_sem_item_mantem_as_colunas(metodo):
    _mock_lista(metodo, vazia=False)
    _mock_lista(metodo, vazia=True)
    s = _mk_scraper()

    cheio = getattr(s, metodo)(PROC)
    vazio = getattr(s, metodo)(PROC)

    assert not cheio.empty
    assert vazio.empty
    assert _colunas(vazio) == _colunas(cheio)


@pytest.mark.parametrize("metodo", ["existe", "cpopg", *METODOS_DE_LISTA])
def test_lista_de_cnjs_vazia_mantem_as_colunas(metodo):
    df = getattr(_mk_scraper(), metodo)([])

    assert df.empty
    assert {"processo", "motivo_falha"} <= set(df.columns)


@responses.activate
def test_cpopg_sem_cnj_tem_as_colunas_do_processo_encontrado():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}",
        body=load_sample("pdpj", "cpopg/processo_encontrado.json"),
        status=200,
        content_type="application/json",
    )
    s = _mk_scraper()

    assert _colunas(s.cpopg([])) == _colunas(s.cpopg(PROC))


@responses.activate
def test_pesquisa_sem_resultado_mantem_as_colunas():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos",
        body=load_sample("pdpj", "pesquisa/single_page.json"),
        status=200,
        content_type="application/json",
    )
    responses.add(responses.GET, f"{BASE_URL}/processos", body=SEM_REGISTROS, status=404)
    s = _mk_scraper()

    cheio = s.pesquisa(numero_processo=PROC, paginas=1)
    vazio = s.pesquisa(numero_processo=PROC)

    assert not cheio.empty
    assert vazio.empty
    assert _colunas(vazio) == _colunas(cheio)


@pytest.mark.parametrize("modo", MODOS_DE_DOWNLOAD)
@responses.activate
def test_download_de_documentos_sem_documento_mantem_as_colunas(modo):
    """O encadeamento do relato: ``download_documents(documentos(cnj))["texto"]``."""
    _mock_lista("documentos", vazia=False)
    _mock_lista("documentos", vazia=True)
    _mock_conteudos()
    s = _mk_scraper()

    cheio = s.download_documents(s.documentos(PROC).head(2), **modo)
    vazio = s.download_documents(s.documentos(PROC), **modo)

    assert vazio.empty
    assert _colunas(vazio) == _colunas(cheio)


@pytest.mark.parametrize("modo", MODOS_DE_DOWNLOAD)
@responses.activate
def test_download_de_base_vazia_tem_as_colunas_do_caminho_do_cpopg(modo):
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}",
        body=load_sample("pdpj", "cpopg/processo_encontrado.json"),
        status=200,
        content_type="application/json",
    )
    _mock_conteudos()
    s = _mk_scraper()

    cheio = s.download_documents(s.cpopg(PROC), max_docs_per_process=1, **modo)
    vazio = s.download_documents(pd.DataFrame(), **modo)

    assert vazio.empty
    assert _colunas(vazio) == _colunas(cheio)
    assert "texto" in vazio.columns if modo["with_text"] else "texto" not in vazio.columns
    assert "binario" in vazio.columns if modo["with_binary"] else "binario" not in vazio.columns


@responses.activate
def test_download_sem_documento_baixado_mantem_as_colunas():
    """Base de ``documentos`` em que todo processo falhou: nenhuma linha tem id."""
    responses.add(responses.GET, f"{BASE_URL}/processos/{PROC}/documentos", status=503)
    s = _mk_scraper()
    with pytest.warns(UserWarning, match="PdpjScraper.documentos"):
        base = s.documentos(PROC)

    out = s.download_documents(base)

    assert out.empty
    assert _colunas(out) == [*base.columns, "texto", "_raw_texto"]


def test_download_com_limite_zero_mantem_as_colunas():
    base = pd.DataFrame([{"processo": PROC, "numero_processo": PROC, "id_documento": "doc-1"}])

    out = _mk_scraper().download_documents(base, max_docs_per_process=0)

    assert out.empty
    assert _colunas(out) == ["processo", "numero_processo", "id_documento", "texto", "_raw_texto", "motivo_falha"]
