"""Contratos offline para :meth:`PdpjScraper.download_documents`.

Cobre dois caminhos: (1) ``base_df`` veio de :meth:`documentos` (uma
linha por documento, ja com ``id_documento`` exposto) e (2) ``base_df``
veio de :meth:`cpopg` (uma linha por processo com ``detalhes`` cheio).
"""
from __future__ import annotations

import logging
import re
import warnings
from datetime import date, datetime

import pandas as pd
import pytest
import requests
import responses
from pydantic import ValidationError

from juscraper.aggregators._pdpj_sso.renovacao import SsoPdpjIndisponivelError
from juscraper.aggregators.pdpj.download import BASE_URL
from juscraper.core.exceptions import WafChallengeError
from juscraper.core.failures import notas_do_erro
from tests._helpers import load_sample, load_sample_bytes, urls_enviadas
from tests.pdpj._raspador import PROC, _mk_scraper

COERCED_DOCUMENT_COLUMNS = [
    "processo",
    "numero_processo",
    "id_documento",
    "id_codex",
    "id_origem",
    "sequencia",
    "data_juntada",
    "data_hora_juntada",
    "nome",
    "nivel_sigilo",
    "tipo_codigo",
    "tipo_nome",
    "arquivo_id",
    "arquivo_tipo",
    "arquivo_tamanho",
    "arquivo_tamanho_texto",
    "arquivo_paginas",
    "_raw",
]


def _mock_documentos_endpoint() -> None:
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}/documentos",
        body=load_sample("pdpj", "documentos/lista_normal.json"),
        status=200,
        content_type="application/json",
    )


def _mock_cpopg_endpoint() -> None:
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}",
        body=load_sample("pdpj", "cpopg/processo_encontrado.json"),
        status=200,
        content_type="application/json",
    )


def _mock_text_endpoint(doc_id: str, body: str) -> None:
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}/documentos/{doc_id}/texto",
        body=body,
        status=200,
        content_type="text/plain",
    )


def _mock_text_error(doc_id: str, status: int) -> None:
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}/documentos/{doc_id}/texto",
        body="erro",
        status=status,
        content_type="text/plain",
    )


def _docs_df(*ids: str | float | None) -> pd.DataFrame:
    return pd.DataFrame([
        {"processo": PROC, "numero_processo": PROC, "id_documento": doc_id}
        for doc_id in ids
    ])


def _mock_any_text_endpoint() -> None:
    """Responde ao texto de qualquer documento, de qualquer processo."""
    responses.add(
        responses.GET,
        re.compile(rf"{re.escape(BASE_URL)}/processos/[^/]+/documentos/[^/]+/texto"),
        body="texto qualquer\n",
        status=200,
        content_type="text/plain",
    )


@responses.activate
def test_download_documents_a_partir_de_documentos_df():
    _mock_documentos_endpoint()
    s = _mk_scraper()
    docs_df = s.documentos(PROC)
    assert not docs_df.empty

    # Mocka texto para todos os documentos retornados.
    for doc_id in docs_df["id_documento"]:
        _mock_text_endpoint(doc_id, f"texto do doc {doc_id}\n")

    out = s.download_documents(docs_df, with_text=True, with_binary=False)
    assert isinstance(out, pd.DataFrame)
    assert {"processo", "id_documento", "texto"} <= set(out.columns)
    assert len(out) == len(docs_df)
    assert all(out["texto"].str.startswith("texto do doc"))


@responses.activate
def test_download_documents_le_o_texto_da_api_em_utf8():
    """O ``/texto`` do primeiro documento da lista (o termo de vista) sai decodificado em UTF-8 e limpo."""
    _mock_documentos_endpoint()
    s = _mk_scraper()
    docs_df = s.documentos(PROC).head(1)
    bruto = load_sample_bytes("pdpj", "documentos/texto_normal.txt")
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}/documentos/{docs_df.iloc[0]['id_documento']}/texto",
        body=bruto,
        status=200,
        content_type="text/plain",
    )

    linha = s.download_documents(docs_df, with_text=True).iloc[0]

    assert linha["_raw_texto"] == bruto.decode("utf-8")
    assert linha["texto"].startswith("PODER JUDICIÁRIO")
    assert "Autos n. 1002988-64.2019.4.01.4100" in linha["texto"]
    assert pd.isna(linha["motivo_falha"])


@responses.activate
def test_download_documents_max_docs_per_process():
    _mock_documentos_endpoint()
    s = _mk_scraper()
    docs_df = s.documentos(PROC)
    # Mocka so o primeiro doc — se a respeito de max_docs_per_process funcionar,
    # so essa requisicao sera feita.
    primeiro = docs_df.iloc[0]["id_documento"]
    _mock_text_endpoint(primeiro, "primeiro\n")

    out = s.download_documents(docs_df, max_docs_per_process=1)
    assert len(out) == 1
    assert out.iloc[0]["id_documento"] == primeiro


@responses.activate
def test_download_documents_limite_zero_nao_faz_requisicao():
    s = _mk_scraper()
    docs_df = pd.DataFrame([
        {"processo": PROC, "numero_processo": PROC, "id_documento": "doc-1"},
        {"processo": PROC, "numero_processo": PROC, "id_documento": "doc-2"},
    ])

    out = s.download_documents(docs_df, max_docs_per_process=0)

    assert isinstance(out, pd.DataFrame)
    assert out.empty
    assert len(responses.calls) == 0


@responses.activate
def test_download_documents_usa_valores_coeridos_pelo_schema():
    _mock_documentos_endpoint()
    s = _mk_scraper()
    docs_df = s.documentos(PROC)
    primeiro = docs_df.iloc[0]["id_documento"]
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}/documentos/{primeiro}/binario",
        body=b"conteudo-binario",
        status=200,
        content_type="application/octet-stream",
    )

    out = s.download_documents(
        docs_df,
        max_docs_per_process="1",
        with_text="false",
        with_binary="true",
    )

    assert out["id_documento"].tolist() == [primeiro]
    assert out.iloc[0]["binario"] == b"conteudo-binario"
    assert "texto" not in out.columns


@responses.activate
def test_download_documents_coage_with_binary_falso_em_string():
    """``with_binary="false"`` e truthy em Python; so o schema o torna ``False``."""
    _mock_documentos_endpoint()
    s = _mk_scraper()
    docs_df = s.documentos(PROC)
    for doc_id in docs_df["id_documento"]:
        _mock_text_endpoint(doc_id, f"texto do doc {doc_id}\n")
    responses.calls.reset()

    out = s.download_documents(docs_df, with_text=True, with_binary="false")

    assert "binario" not in out.columns
    assert "texto" in out.columns
    assert len(responses.calls) == len(docs_df)


@responses.activate
def test_download_documents_a_partir_de_cpopg_df():
    """Documentos aninhados em ``tramitacoes[*].documentos`` saem com as colunas de :meth:`documentos`."""
    _mock_documentos_endpoint()
    _mock_cpopg_endpoint()
    _mock_any_text_endpoint()
    s = _mk_scraper()
    colunas_documentos = [c for c in s.documentos(PROC).columns if c != "motivo_falha"]
    cpopg_df = s.cpopg(PROC)
    detalhes = cpopg_df.iloc[0]["detalhes"]
    docs = list(detalhes.get("documentos") or [])
    for tram in detalhes.get("tramitacoes", []) or []:
        docs.extend(tram.get("documentos") or [])

    out = s.download_documents(cpopg_df)

    assert len(out) == len(docs)
    assert colunas_documentos == COERCED_DOCUMENT_COLUMNS
    assert out.columns.tolist() == [*COERCED_DOCUMENT_COLUMNS, "texto", "_raw_texto", "motivo_falha"]
    # Valores do sample real do cpopg, em ``tramitacoes[0].documentos[0]``.
    primeira = out.iloc[0]
    assert primeira["id_origem"] == "141530864"
    assert primeira["arquivo_tamanho_texto"] == 875
    assert primeira["_raw"]["id"] == primeira["id_documento"]


@responses.activate
def test_download_documents_with_binary_baixa_bytes():
    _mock_documentos_endpoint()
    s = _mk_scraper()
    docs_df = s.documentos(PROC).head(1)
    doc_id = docs_df.iloc[0]["id_documento"]
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}/documentos/{doc_id}/binario",
        body=b"\x89PNG\r\n",
        status=200,
        content_type="image/png",
    )
    out = s.download_documents(docs_df, with_text=False, with_binary=True)
    assert isinstance(out.iloc[0]["binario"], bytes)
    assert out.iloc[0]["binario"].startswith(b"\x89PNG")


def test_download_documents_exige_pelo_menos_um_modo(mocker):
    s = _mk_scraper()
    df = pd.DataFrame([{
        "processo": PROC,
        "id_documento": "abc",
        "numero_processo": PROC,
    }])
    pedido = mocker.patch.object(s, "_request_with_retry")
    with pytest.raises(ValidationError, match=r"with_text.*with_binary"):
        s.download_documents(df, with_text=False, with_binary=False)
    pedido.assert_not_called()


def test_download_documents_rejeita_df_sem_id_documento_ou_detalhes(mocker):
    s = _mk_scraper()
    df = pd.DataFrame([{"processo": PROC, "outra_coluna": 1}])
    pedido = mocker.patch.object(s, "_request_with_retry")
    with pytest.raises(
        ValidationError,
        match=r"base_df precisa ter coluna 'id_documento'.*ou 'detalhes'",
    ):
        s.download_documents(df)
    pedido.assert_not_called()


def test_download_documents_kwarg_desconhecido_raises_typeerror():
    s = _mk_scraper()
    df = pd.DataFrame([{
        "processo": PROC,
        "id_documento": "abc",
        "numero_processo": PROC,
    }])
    with pytest.raises(TypeError, match="parametro_inventado"):
        s.download_documents(df, parametro_inventado="x")


@pytest.mark.parametrize("base_df", [None, []])
def test_download_documents_rejeita_base_que_nao_e_dataframe(base_df):
    s = _mk_scraper()

    with pytest.raises(ValidationError, match="base_df"):
        s.download_documents(base_df)


def test_download_documents_rejeita_limite_negativo():
    s = _mk_scraper()

    with pytest.raises(ValidationError, match="max_docs_per_process"):
        s.download_documents(
            pd.DataFrame([{"processo": PROC, "id_documento": "doc-1"}]),
            max_docs_per_process=-1,
        )


@responses.activate
def test_download_documents_ignora_detalhes_nao_dict_e_listas_vazias():
    _mock_any_text_endpoint()
    s = _mk_scraper()
    base_df = pd.DataFrame([
        {"processo": "processo-1", "detalhes": None},
        {"processo": "processo-2", "detalhes": "malformado"},
        {"processo": "processo-3", "detalhes": ["malformado"]},
        {
            "processo": "processo-4",
            "detalhes": {"documentos": None, "tramitacoes": []},
        },
        {
            "processo": "processo-5",
            "detalhes": {"documentos": [], "tramitacoes": None},
        },
        {
            "processo": "processo-6",
            "detalhes": {"documentos": "lista-malformada", "tramitacoes": [42]},
        },
    ])

    with pytest.warns(UserWarning, match=r"3 linha\(s\) de base_df.*processo-1: sem 'detalhes'.*processo-3: sem"):
        out = s.download_documents(base_df)

    assert out.empty
    assert len(responses.calls) == 0


@responses.activate
def test_download_documents_preserva_precedencia_ordem_duplicatas_e_shape():
    _mock_any_text_endpoint()
    s = _mk_scraper()
    top_document = {
        "id": "doc-top",
        "idCodex": "codex-top",
        "idOrigem": "origem-top",
        "sequencia": 1,
        "dataHoraJuntada": "2026-01-02T03:04:05",
        "nome": "Documento do topo",
        "nivelSigilo": 0,
        "tipo": {"codigo": 10, "nome": "Petição"},
        "arquivo": {
            "id": "arquivo-top",
            "tipo": "application/pdf",
            "tamanho": 123,
            "tamanhoTexto": 45,
            "quantidadePaginas": 2,
        },
    }
    nested_document = {
        "id": "doc-tramitacao",
        "tipo": None,
        "arquivo": None,
    }
    last_document = {"id": "doc-ultima-linha"}
    base_df = pd.DataFrame([
        {
            "processo": "cnj-pesquisado-1",
            "detalhes": {
                "numeroProcesso": "cnj-retornado-1",
                "documentos": [top_document, "documento-malformado", top_document],
                "tramitacoes": [
                    None,
                    {"documentos": []},
                    {"documentos": [nested_document, 42, top_document]},
                    {"documentos": None},
                    {"documentos": "lista-malformada"},
                    "tramitacao-malformada",
                ],
            },
        },
        {
            "processo": "cnj-pesquisado-2",
            "detalhes": {
                "numeroProcesso": "cnj-retornado-2",
                "documentos": [last_document],
            },
        },
    ])

    out = s.download_documents(base_df)

    assert out.columns.tolist() == [*COERCED_DOCUMENT_COLUMNS, "texto", "_raw_texto", "motivo_falha"]
    assert out["id_documento"].tolist() == [
        "doc-top",
        "doc-top",
        "doc-tramitacao",
        "doc-top",
        "doc-ultima-linha",
    ]
    assert out["processo"].tolist() == [
        "cnj-pesquisado-1",
        "cnj-pesquisado-1",
        "cnj-pesquisado-1",
        "cnj-pesquisado-1",
        "cnj-pesquisado-2",
    ]
    # ``doc-tramitacao`` e ``doc-ultima-linha`` não têm ``arquivo``: saem sem requisição.
    assert len(responses.calls) == 3
    assert out["texto"].isna().tolist() == [False, False, True, False, True]
    # As colunas numericas viram float porque outras linhas trazem None;
    # a comparacao por igualdade aceita 1 == 1.0 sem fixar o dtype.
    primeira = out.iloc[0]
    assert {coluna: primeira[coluna] for coluna in COERCED_DOCUMENT_COLUMNS} == {
        "processo": "cnj-pesquisado-1",
        "numero_processo": "cnj-retornado-1",
        "id_documento": "doc-top",
        "id_codex": "codex-top",
        "id_origem": "origem-top",
        "sequencia": 1,
        "data_juntada": date(2026, 1, 2),
        "data_hora_juntada": datetime.fromisoformat("2026-01-02T03:04:05"),
        "nome": "Documento do topo",
        "nivel_sigilo": 0,
        "tipo_codigo": 10,
        "tipo_nome": "Petição",
        "arquivo_id": "arquivo-top",
        "arquivo_tipo": "application/pdf",
        "arquivo_tamanho": 123,
        "arquivo_tamanho_texto": 45,
        "arquivo_paginas": 2,
        "_raw": top_document,
    }


@responses.activate
def test_download_documents_limite_nao_conta_documento_sem_id():
    """Documento sem ``id_documento`` é pulado sem consumir o limite."""
    _mock_text_endpoint("doc-b", "texto b\n")
    _mock_text_endpoint("doc-c", "texto c\n")
    s = _mk_scraper()

    out = s.download_documents(_docs_df(None, "doc-b", "doc-c"), max_docs_per_process=2)

    assert out["id_documento"].tolist() == ["doc-b", "doc-c"]
    assert out["texto"].tolist() == ["texto b", "texto c"]


@responses.activate
def test_download_documents_erro_http_vira_linha_vazia_com_aviso():
    """Um 500 persistente num documento não derruba a coleta nem descarta o que já foi baixado."""
    _mock_text_endpoint("doc-a", "texto a\n")
    _mock_text_error("doc-b", 500)
    _mock_text_endpoint("doc-c", "texto c\n")
    s = _mk_scraper()

    with pytest.warns(UserWarning, match="falharam") as avisos:
        out = s.download_documents(_docs_df("doc-a", "doc-b", "doc-c"))

    assert out["id_documento"].tolist() == ["doc-a", "doc-b", "doc-c"]
    assert out.iloc[0]["texto"] == "texto a"
    assert out.iloc[1]["texto"] is None
    assert out.iloc[1]["_raw_texto"] is None
    assert out.iloc[2]["texto"] == "texto c"
    assert out["motivo_falha"].tolist() == [None, "retry_esgotado_500", None]
    assert len(avisos) == 1
    mensagem = str(avisos[0].message)
    assert PROC in mensagem
    assert "doc-b" in mensagem
    assert "retry_esgotado_500" in mensagem


@responses.activate
def test_download_documents_falha_consome_limite_e_gera_um_aviso_agregado():
    """A linha que falhou sai no resultado e conta no limite; o aviso agrega as falhas."""
    _mock_text_error("doc-a", 500)
    _mock_text_error("doc-b", 404)
    _mock_text_endpoint("doc-c", "texto c\n")
    s = _mk_scraper()

    with pytest.warns(UserWarning, match="falharam") as avisos:
        out = s.download_documents(_docs_df("doc-a", "doc-b", "doc-c"), max_docs_per_process=2)

    assert out["id_documento"].tolist() == ["doc-a", "doc-b"]
    assert out["texto"].isna().all()
    assert out["motivo_falha"].tolist() == ["retry_esgotado_500", "http_404"]
    # O 500 é retentado até o fim das tentativas; o 404 não.
    documentos_pedidos = [url.rsplit("/", 2)[-2] for url in urls_enviadas()]
    assert list(dict.fromkeys(documentos_pedidos)) == ["doc-a", "doc-b"]
    assert documentos_pedidos.count("doc-b") == 1
    assert len(avisos) == 1
    mensagem = str(avisos[0].message)
    assert "2 download(s)" in mensagem
    assert "retry_esgotado_500" in mensagem
    assert "http_404" in mensagem


@responses.activate
def test_download_documents_aviso_cita_alguns_exemplos_e_conta_o_resto():
    ids = [f"doc-{indice}" for indice in range(5)]
    for doc_id in ids:
        _mock_text_error(doc_id, 500)
    s = _mk_scraper()

    with pytest.warns(UserWarning, match="falharam") as avisos:
        out = s.download_documents(_docs_df(*ids))

    assert len(out) == 5
    assert len(avisos) == 1
    mensagem = str(avisos[0].message)
    assert "5 download(s)" in mensagem
    assert "doc-0" in mensagem
    assert "doc-4" not in mensagem
    assert re.search(r"; e mais 2\.", mensagem)


@responses.activate
def test_download_documents_retry_esgotado_entra_no_aviso():
    """429 persistente vira linha vazia com o motivo, e aparece no aviso."""
    _mock_text_error("doc-a", 429)
    s = _mk_scraper()

    with pytest.warns(UserWarning, match=r"doc-a, texto: retry_esgotado_429"):
        out = s.download_documents(_docs_df("doc-a"))

    assert out.iloc[0]["texto"] is None
    assert out.iloc[0]["motivo_falha"] == "retry_esgotado_429"


@responses.activate
def test_download_documents_erro_de_autenticacao_propaga():
    """401 (token inválido) atinge o lote inteiro: propaga em vez de virar linha vazia."""
    _mock_text_endpoint("doc-a", "texto a\n")
    _mock_text_error("doc-b", 401)
    s = _mk_scraper()

    with pytest.raises(requests.HTTPError) as erro:
        s.download_documents(_docs_df("doc-a", "doc-b"))

    assert erro.value.response.status_code == 401


@responses.activate
def test_download_documents_403_vira_linha_vazia_com_aviso():
    """403 pode negar um documento só (sigiloso, por exemplo), com token válido."""
    _mock_text_error("doc-a", 403)
    _mock_text_endpoint("doc-b", "texto b\n")
    s = _mk_scraper()

    with pytest.warns(UserWarning, match=r"doc-a, texto: http_403"):
        out = s.download_documents(_docs_df("doc-a", "doc-b"))

    assert out["id_documento"].tolist() == ["doc-a", "doc-b"]
    assert out.iloc[0]["texto"] is None
    assert out.iloc[0]["motivo_falha"] == "http_403"
    assert out.iloc[1]["texto"] == "texto b"
    # 403 não é retentado: uma requisição por documento.
    assert len(responses.calls) == 2


@responses.activate
def test_download_documents_401_no_meio_do_lote_anota_falhas_anteriores():
    """As falhas anteriores ao 401 vão numa nota do erro, sem aviso.

    A suíte roda com ``filterwarnings = error``: se o método emitisse o aviso
    durante a propagação, o ``UserWarning`` substituiria o ``HTTPError`` e o
    ``pytest.raises`` abaixo falharia.
    """
    _mock_text_error("doc-a", 500)
    _mock_text_error("doc-b", 401)
    s = _mk_scraper()

    with pytest.raises(requests.HTTPError) as erro:
        s.download_documents(_docs_df("doc-a", "doc-b"))

    assert erro.value.response.status_code == 401
    notas = " ".join(notas_do_erro(erro.value))
    assert "Antes do 401" in notas
    assert "doc-a, texto: retry_esgotado_500" in notas


@responses.activate
def test_download_documents_le_id_e_processo_da_tabela_de_csv(tmp_path):
    """A tabela que voltou de CSV: o id é pedido sem os espaços, e o ``numero_processo`` vazio dá lugar ao processo."""
    _mock_text_endpoint("doc-b", "texto b\n")
    arquivo = tmp_path / "documentos.csv"
    _docs_df(" doc-b ").assign(numero_processo=None).to_csv(arquivo, index=False)

    out = _mk_scraper().download_documents(pd.read_csv(arquivo, dtype={"processo": str}))

    assert out.iloc[0]["texto"] == "texto b"
    assert [url.rsplit("/", 2)[-2] for url in urls_enviadas()] == ["doc-b"]


@responses.activate
@pytest.mark.parametrize("id_ausente", [float("nan"), pd.NA, "  "])
def test_download_documents_id_nan_nao_ocupa_vaga_nem_vira_requisicao(caplog, id_ausente):
    """``NaN`` no id (o que o pandas põe no id ausente), ``pd.NA`` e o id em branco são pulados como ``None``."""
    _mock_text_endpoint("doc-b", "texto b\n")
    s = _mk_scraper()

    with caplog.at_level(logging.WARNING, logger="juscraper.aggregators.pdpj.client"):
        out = s.download_documents(_docs_df(id_ausente, "doc-b"), max_docs_per_process=1)

    # Documento que a API listou sem id, sem falha anterior: o log avisa que foi pulado.
    assert "sem id_documento" in caplog.text

    assert out["id_documento"].tolist() == ["doc-b"]
    assert out.iloc[0]["texto"] == "texto b"
    assert [url.rsplit("/", 2)[-2] for url in urls_enviadas()] == ["doc-b"]


@responses.activate
def test_download_documents_falhas_em_dois_processos_geram_um_aviso():
    outro = "00000011120248260100"
    _mock_text_error("doc-a", 500)
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{outro}/documentos/doc-z/texto",
        body="erro",
        status=502,
        content_type="text/plain",
    )
    s = _mk_scraper()
    base_df = pd.DataFrame([
        {"processo": PROC, "numero_processo": PROC, "id_documento": "doc-a"},
        {"processo": outro, "numero_processo": outro, "id_documento": "doc-z"},
    ])

    with pytest.warns(UserWarning, match="falharam") as avisos:
        out = s.download_documents(base_df)

    assert out["id_documento"].tolist() == ["doc-a", "doc-z"]
    assert len(avisos) == 1
    mensagem = str(avisos[0].message)
    assert "2 download(s)" in mensagem
    assert f"processo {PROC}, documento doc-a, texto: retry_esgotado_500" in mensagem
    assert f"processo {outro}, documento doc-z, texto: retry_esgotado_502" in mensagem


@responses.activate
def test_download_documents_erro_no_binario_vira_none_com_aviso():
    _mock_text_endpoint("doc-a", "texto a\n")
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}/documentos/doc-a/binario",
        body="erro",
        status=500,
        content_type="text/plain",
    )
    s = _mk_scraper()

    with pytest.warns(UserWarning, match=r"doc-a, binario: retry_esgotado_500"):
        out = s.download_documents(_docs_df("doc-a"), with_binary=True)

    assert out.iloc[0]["texto"] == "texto a"
    assert out.iloc[0]["binario"] is None
    assert out.iloc[0]["motivo_falha"] == "retry_esgotado_500"


@responses.activate
def test_download_documents_erro_de_conexao_entra_no_aviso():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}/documentos/doc-a/texto",
        body=requests.ConnectionError("conexão recusada"),
    )
    s = _mk_scraper()

    with pytest.warns(UserWarning, match=r"doc-a, texto: conexao"):
        out = s.download_documents(_docs_df("doc-a"))

    assert out.iloc[0]["texto"] is None
    assert out.iloc[0]["motivo_falha"] == "conexao"
    # Erro de conexão não é retentado, como no retry anterior à política.
    assert len(responses.calls) == 1


@responses.activate
def test_download_documents_corpo_vazio_nao_e_falha():
    """Um 200 com corpo vazio é documento vazio, não falha: não entra no aviso."""
    _mock_text_endpoint("doc-a", "")
    s = _mk_scraper()

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        out = s.download_documents(_docs_df("doc-a"))

    assert out.iloc[0]["_raw_texto"] == ""
    assert out.iloc[0]["texto"] is None


@responses.activate
def test_download_documents_sso_fora_do_ar_no_meio_do_lote_anota_falhas_anteriores():
    """Falha do SSO ao renovar o token para o lote, como o 401, com as falhas anteriores em nota."""
    # 404 não é retentado: a segunda chamada da auth já é a do doc-b.
    _mock_text_error("doc-a", 404)
    s = _mk_scraper()
    chamadas = []

    def auth(requisicao):
        chamadas.append(requisicao.url)
        if len(chamadas) > 1:
            raise SsoPdpjIndisponivelError("O SSO do PJe respondeu HTTP 503 ao renovar o token; tente de novo.")
        return requisicao

    s.session.auth = auth

    with pytest.raises(SsoPdpjIndisponivelError) as erro:
        s.download_documents(_docs_df("doc-a", "doc-b"))

    notas = " ".join(notas_do_erro(erro.value))
    assert "Antes da falha do SSO, 1 download(s) de documento" in notas
    assert "doc-a, texto: http_404" in notas


@responses.activate
def test_texto_so_com_espaco_sai_none_sem_motivo():
    """Texto só com espaço não é falha: ``texto`` sai ``None``, como no JusBR, e o bruto fica."""
    _mock_text_endpoint("doc-a", " \n\t\xa0 ")

    out = _mk_scraper().download_documents(_docs_df("doc-a"))

    assert out.iloc[0]["texto"] is None
    assert out.iloc[0]["_raw_texto"] == " \n\t\xa0 "
    assert out.iloc[0]["motivo_falha"] is None


def _docs_df_com_arquivo(*pares: tuple[str, str | None]) -> pd.DataFrame:
    return pd.DataFrame([
        {"processo": PROC, "numero_processo": PROC, "id_documento": doc_id, "arquivo_id": arquivo_id}
        for doc_id, arquivo_id in pares
    ])


@pytest.mark.parametrize("with_binary", [False, True])
@responses.activate
def test_documento_sem_arquivo_nao_gera_requisicao_nem_falha(with_binary):
    """A API omite ``arquivo`` no documento sem conteúdo, e responde 404 ao pedido de texto dele."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        out = _mk_scraper().download_documents(
            _docs_df_com_arquivo(("doc-a", None)), with_binary=with_binary,
        )

    assert len(responses.calls) == 0
    assert out["id_documento"].tolist() == ["doc-a"]
    assert out["texto"].tolist() == [None]
    assert out["_raw_texto"].tolist() == [None]
    assert out["motivo_falha"].tolist() == [None]
    if with_binary:
        assert out["binario"].tolist() == [None]


@responses.activate
def test_documento_com_arquivo_no_mesmo_lote_continua_baixando():
    _mock_text_endpoint("doc-b", "texto b\n")

    out = _mk_scraper().download_documents(_docs_df_com_arquivo(("doc-a", None), ("doc-b", "arquivo-b")))

    assert [call.request.url for call in responses.calls] == [
        f"{BASE_URL}/processos/{PROC}/documentos/doc-b/texto",
    ]
    assert out["texto"].tolist() == [None, "texto b"]
    assert out["motivo_falha"].tolist() == [None, None]


@responses.activate
def test_documento_sem_arquivo_ocupa_vaga_do_limite():
    """A linha sai no resultado, como a do download que falhou; só não gera requisição."""
    _mock_text_endpoint("doc-b", "texto b\n")

    out = _mk_scraper().download_documents(
        _docs_df_com_arquivo(("doc-a", None), ("doc-b", "arquivo-b")), max_docs_per_process=1,
    )

    assert out["id_documento"].tolist() == ["doc-a"]
    assert len(responses.calls) == 0


@responses.activate
def test_download_documents_bloqueio_no_binario_vence_o_erro_do_texto_e_encerra_o_lote():
    """O texto que falha não esconde o bloqueio no binário: a linha sai ``bloqueio_anti_bot`` e o lote para."""
    _mock_text_error("doc-a", 404)
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}/documentos/doc-a/binario",
        body=WafChallengeError("PDPJ", f"{BASE_URL}/processos/{PROC}/documentos/doc-a/binario"),
    )
    s = _mk_scraper()

    outro = "00000000000000000000"
    docs = pd.concat([_docs_df("doc-a"), _docs_df("doc-b").assign(processo=outro, numero_processo=outro)])

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        out = s.download_documents(docs, with_binary=True)

    assert out["motivo_falha"].tolist() == ["bloqueio_anti_bot", "bloqueio_anti_bot"]
    assert not any("doc-b" in url for url in urls_enviadas())


@responses.activate
def test_download_documents_sem_pedido_pula_documento_sem_id_como_o_download():
    """O processo que o bloqueio deixou sem pedido não ganha linha de documento sem id, nem a vaga do limite."""
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{PROC}/documentos/doc-a/texto",
        body=WafChallengeError("PDPJ", f"{BASE_URL}/processos/{PROC}/documentos/doc-a/texto"),
    )
    outro = "00000000000000000000"
    do_outro = _docs_df(None, "doc-c", "doc-d").assign(processo=outro, numero_processo=outro)
    docs = pd.concat([_docs_df("doc-a"), do_outro])

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        out = _mk_scraper().download_documents(docs, max_docs_per_process=1)

    assert out["id_documento"].tolist() == ["doc-a", "doc-c"]
    assert out["motivo_falha"].tolist() == ["bloqueio_anti_bot", "bloqueio_anti_bot"]
