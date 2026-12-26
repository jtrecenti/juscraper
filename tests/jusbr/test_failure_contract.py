"""Contrato de falha por linha do JusbrScraper.

Uma requisição que falha em ``cpopg`` ou ``download_documents`` vira linha com
conteúdo ``None`` e a coluna ``motivo_falha`` preenchida, e entra num único
``UserWarning`` ao fim da chamada. O 401 interrompe o lote, com as falhas
anteriores numa nota do erro. O 404 só conta como ausência na listagem, com a
mensagem de que o processo não existe. Exceção sem motivo no vocabulário de
``juscraper.core.failures`` vira linha ``resposta_inesperada`` (matriz de
falhas de ``core/failures.py``).
"""
from __future__ import annotations

import json
import re
import warnings
from typing import Any

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.aggregators._pdpj_sso.renovacao import SsoPdpjIndisponivelError
from juscraper.aggregators.jusbr.client import JusbrScraper
from juscraper.common.cnj import format_cnj
from juscraper.core.exceptions import WafChallengeError
from juscraper.core.failures import STATUS_CONSULTA_FALHA, notas_do_erro
from juscraper.core.http import RETRYABLE_STATUSES
from tests._helpers import (
    avisos_de_falha,
    chamadas_para,
    jwt_de_teste,
    load_sample,
    perfis_efetivos,
    relogio_do_intervalo,
)
from tests.jusbr._raspador import (
    API_URL as BASE_BINARY_URL,
)
from tests.jusbr._raspador import (
    CNJ_1,
    CNJ_1_FORMATADO,
    CNJ_2,
    CNJ_2_FORMATADO,
    LIST_URL,
    PROCESSO_INEXISTENTE,
    UUID_BIN_1,
    UUID_TEXT_1,
    UUID_TEXT_2,
    raspador_autenticado,
)
from tests.jusbr._raspador import (
    TEXT_URL as BASE_TEXT_URL,
)

pytestmark = pytest.mark.usefixtures("pausas")


def _scraper() -> JusbrScraper:
    scraper: JusbrScraper = raspador_autenticado()
    return scraper


def _numero_oficial(sample: str) -> str:
    numero: str = json.loads(load_sample("jusbr", sample))["content"][0]["numeroProcesso"]
    return numero


def _add_lista(cnj: str, **kwargs: Any) -> None:
    kwargs.setdefault("content_type", "application/json")
    responses.add(
        responses.GET, LIST_URL, match=[query_param_matcher({"numeroProcesso": cnj})], **kwargs,
    )


def _add_lista_tipica(cnj: str) -> str:
    _add_lista(cnj, body=load_sample("jusbr", "cpopg/typical_single.json"), status=200)
    return _numero_oficial("cpopg/typical_single.json")


def _add_detalhes(numero: str, **kwargs: Any) -> None:
    kwargs.setdefault("content_type", "application/json")
    responses.add(responses.GET, f"{LIST_URL}{numero}", **kwargs)


def _texto_url(uuid: str, cnj: str = CNJ_1) -> str:
    return f"{BASE_TEXT_URL}/{cnj}/documentos/{uuid}/texto"


def _binario_url(uuid: str, cnj: str = CNJ_1) -> str:
    return f"{BASE_BINARY_URL}/{cnj}/documentos/{uuid}/binario"


def _doc(uuid_texto: str | None, uuid_binario: str | None = None, cnj: str = CNJ_1) -> dict[str, Any]:
    # ``arquivo`` presente: a API o omite só na peça sem texto, que não gera requisição.
    meta: dict[str, Any] = {"idDocumento": uuid_texto or uuid_binario, "arquivo": {"id": "arquivo-1"}}
    if uuid_texto:
        meta["hrefTexto"] = f"/processos/{cnj}/documentos/{uuid_texto}/texto"
    if uuid_binario:
        meta["hrefBinario"] = f"/processos/{cnj}/documentos/{uuid_binario}/binario"
    return meta


def _base_df(documentos: list[dict[str, Any]], cnj: str = CNJ_1) -> pd.DataFrame:
    return pd.DataFrame([{
        "numeroProcesso": cnj,
        "processo": cnj,
        "detalhes": {"dadosBasicos": {"documentos": documentos}},
    }])


def _notas(erro: BaseException) -> str:
    return " ".join(notas_do_erro(erro))


def _sso_cai_na_chamada(scraper: JusbrScraper, chamada: int) -> None:
    """A renovacao do token falha na ``chamada``-esima requisicao, como faria o ``AuthPdpj``."""
    contagem = {"n": 0}

    def auth(requisicao):
        contagem["n"] += 1
        if contagem["n"] == chamada:
            raise SsoPdpjIndisponivelError("O SSO do PJe respondeu HTTP 503 ao renovar o token; tente de novo.")
        return requisicao

    scraper.session.auth = auth


# ---------------------------------------------------------------------------
# 401: interrompe o lote, com as falhas anteriores na nota
# ---------------------------------------------------------------------------


@responses.activate(registry=OrderedRegistry)
def test_cpopg_401_propaga_com_falhas_anteriores_na_nota():
    scraper = _scraper()
    _add_lista(CNJ_1, status=500, json={"erro": "x"})
    _add_lista(CNJ_1, status=500, json={"erro": "x"})
    _add_lista(CNJ_1, status=500, json={"erro": "x"})
    _add_lista(CNJ_2, status=401, json={"erro": "token"})

    with pytest.raises(requests.HTTPError) as erro:
        scraper.cpopg([CNJ_1, CNJ_2])

    assert erro.value.response.status_code == 401
    assert "Antes do 401, 1 consulta(s) de processo falharam" in _notas(erro.value)
    assert f"processo {CNJ_1_FORMATADO}, listagem: retry_esgotado_500" in _notas(erro.value)


@responses.activate(registry=OrderedRegistry)
def test_cpopg_401_nos_detalhes_propaga():
    scraper = _scraper()
    numero = _add_lista_tipica(CNJ_1)
    _add_detalhes(numero, status=401, json={"erro": "token"})

    with pytest.raises(requests.HTTPError) as erro:
        scraper.cpopg(CNJ_1)

    assert erro.value.response.status_code == 401
    assert _notas(erro.value) == ""


@responses.activate(registry=OrderedRegistry)
def test_download_documents_401_propaga_com_falhas_anteriores_na_nota():
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=404)
    responses.add(responses.GET, _texto_url(UUID_TEXT_2), status=401)

    with pytest.raises(requests.HTTPError) as erro:
        scraper.download_documents(_base_df([_doc(UUID_TEXT_1), _doc(UUID_TEXT_2)]))

    assert erro.value.response.status_code == 401
    assert "Antes do 401, 1 download(s) de documento falharam" in _notas(erro.value)
    assert f"documento {UUID_TEXT_1}, texto: http_404" in _notas(erro.value)


@responses.activate(registry=OrderedRegistry)
def test_download_documents_401_no_binario_propaga():
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), body="texto", status=200)
    responses.add(responses.GET, _binario_url(UUID_BIN_1), status=401)

    with pytest.raises(requests.HTTPError):
        scraper.download_documents(_base_df([_doc(UUID_TEXT_1, UUID_BIN_1)]), with_binary=True)


# ---------------------------------------------------------------------------
# 404: ausência só na listagem
# ---------------------------------------------------------------------------


@responses.activate(registry=OrderedRegistry)
def test_cpopg_404_da_listagem_sai_nao_encontrado_com_aviso():
    """Antes, saía com ``motivo_falha`` ``None``, o da consulta que respondeu, e só no log (#1447)."""
    scraper = _scraper()
    _add_lista(CNJ_1, status=404, json=PROCESSO_INEXISTENTE)
    numero = _add_lista_tipica(CNJ_2)
    _add_detalhes(numero, body=load_sample("jusbr", "cpopg/typical_single_details.json"), status=200)

    with pytest.warns(UserWarning, match="nao_encontrado") as avisos:
        df = scraper.cpopg([CNJ_1, CNJ_2])

    assert [str(aviso.message) for aviso in avisos] == [(
        f"JusbrScraper.cpopg: 1 consulta(s) de processo falharam. Falhas: processo {CNJ_1_FORMATADO}: nao_encontrado. "
        "nao_encontrado: a listagem respondeu 404 com a mensagem de que o processo não existe, ou sem nenhum processo. "
        "As linhas correspondentes saem com o conteúdo None."
    )]
    assert df.loc[0, "status_consulta"] == "Nao encontrado na lista inicial"
    assert df["motivo_falha"].tolist() == ["nao_encontrado", None]


@pytest.mark.parametrize(
    "corpo",
    ["<html>Not Found</html>", json.dumps({"message": "No route matched"}), ""],
    ids=["html", "outra_mensagem", "vazio"],
)
@responses.activate(registry=OrderedRegistry)
def test_404_da_listagem_sem_a_mensagem_e_falha_que_a_retomada_pede_de_novo(tmp_path, corpo):
    """Um 404 de roteamento não diz que o processo não existe; antes, saía ``nao_encontrado``, definitivo."""
    scraper = _scraper()
    _add_lista(CNJ_1, status=404, body=corpo)
    numero = _add_lista_tipica(CNJ_1)
    _add_detalhes(numero, body=load_sample("jusbr", "cpopg/typical_single_details.json"), status=200)
    pasta = tmp_path / "cpopg"

    with pytest.warns(UserWarning, match=f"processo {CNJ_1_FORMATADO}, listagem: http_404|{CNJ_1_FORMATADO}: http_404"):
        falha = scraper.cpopg([CNJ_1], retomada=pasta)
    assert falha["motivo_falha"].tolist() == ["http_404"]
    assert falha["status_consulta"].tolist() == [STATUS_CONSULTA_FALHA]

    retomado = scraper.cpopg([CNJ_1], retomada=pasta)

    assert retomado["motivo_falha"].tolist() == [None]
    assert retomado["numeroProcesso"].tolist() == [numero]


@responses.activate(registry=OrderedRegistry)
def test_cnj_repetido_e_consultado_de_novo_depois_de_falha_passageira():
    """A segunda linha não copia a falha passageira da primeira, como em ``consultar_em_lote``."""
    scraper = _scraper()
    _add_lista(CNJ_1, status=403)
    numero = _add_lista_tipica(CNJ_1)
    _add_detalhes(numero, body=load_sample("jusbr", "cpopg/typical_single_details.json"), status=200)

    with pytest.warns(UserWarning, match="http_403"):
        df = scraper.cpopg([CNJ_1, CNJ_1, CNJ_1])

    assert df["motivo_falha"].tolist() == ["http_403", None, None]
    # A 3ª copia a 2ª, que deu certo: uma listagem que falhou, outra e os detalhes.
    assert len(responses.calls) == 3


@responses.activate(registry=OrderedRegistry)
def test_401_leva_o_nao_encontrado_anterior_na_nota():
    scraper = _scraper()
    _add_lista(CNJ_1, status=404, json=PROCESSO_INEXISTENTE)
    _add_lista(CNJ_2, status=401, json={"erro": "x"})

    with pytest.raises(requests.HTTPError) as erro:
        scraper.cpopg([CNJ_1, CNJ_2])

    assert f"processo {CNJ_1_FORMATADO}: nao_encontrado" in _notas(erro.value)


@responses.activate(registry=OrderedRegistry)
def test_cpopg_404_nos_detalhes_e_falha_http_404():
    scraper = _scraper()
    numero = _add_lista_tipica(CNJ_1)
    _add_detalhes(numero, status=404, json={"erro": "x"})

    with pytest.warns(
        UserWarning, match=rf"JusbrScraper.cpopg: 1 consulta\(s\).*{re.escape(format_cnj(numero))}, detalhes: http_404"
    ):
        df = scraper.cpopg(CNJ_1)

    assert df.loc[0, "status_consulta"] == STATUS_CONSULTA_FALHA
    assert df.loc[0, "motivo_falha"] == "http_404"
    assert df.loc[0, "numeroProcessoOficial"] == numero


def _lista_com_dois_processos(primeiro: dict[str, Any]) -> str:
    """A listagem real de ``typical_single.json`` com ``primeiro`` antes do processo do sample."""
    lista = json.loads(load_sample("jusbr", "cpopg/typical_single.json"))
    lista["content"].insert(0, {**lista["content"][0], **primeiro})
    return json.dumps(lista)


@responses.activate(registry=OrderedRegistry)
def test_cpopg_item_da_listagem_sem_numero_sai_na_tabela_e_nao_interrompe_os_seguintes():
    scraper = _scraper()
    numero = _numero_oficial("cpopg/typical_single.json")
    _add_lista(CNJ_1, body=_lista_com_dois_processos({"numeroProcesso": None}), status=200)
    _add_detalhes(numero, body=load_sample("jusbr", "cpopg/typical_single_details.json"), status=200)

    with pytest.warns(UserWarning, match=f"processo {CNJ_1_FORMATADO}: resposta_inesperada"):
        df = scraper.cpopg(CNJ_1)

    assert df["motivo_falha"].tolist() == ["resposta_inesperada", None]
    assert df.loc[1, "numeroProcesso"] == numero


@responses.activate(registry=OrderedRegistry)
def test_cpopg_detalhes_falhos_nao_interrompem_os_processos_seguintes():
    scraper = _scraper()
    numero = _numero_oficial("cpopg/typical_single.json")
    _add_lista(CNJ_1, body=_lista_com_dois_processos({"numeroProcesso": CNJ_2}), status=200)
    _add_detalhes(CNJ_2, status=404, json={"erro": "x"})
    _add_detalhes(numero, body=load_sample("jusbr", "cpopg/typical_single_details.json"), status=200)

    with pytest.warns(UserWarning, match=rf"processo {CNJ_2_FORMATADO}, detalhes: http_404"):
        df = scraper.cpopg(CNJ_1)

    assert df["motivo_falha"].tolist() == ["http_404", None]
    assert df.loc[1, "numeroProcesso"] == numero


@responses.activate(registry=OrderedRegistry)
def test_download_documents_404_e_falha_http_404():
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=404)

    with pytest.warns(UserWarning, match="texto: http_404"):
        df = scraper.download_documents(_base_df([_doc(UUID_TEXT_1)]))

    assert df["texto"].loc[0] is None
    assert df.loc[0, "motivo_falha"] == "http_404"


# As mensagens dos 404 e do 400 medidos em 24/12/2026 (#1030).
SEM_REGISTROS = {"code": 404, "message": "Não foram encontrados registros"}
ID_INVALIDO = {"code": 400, "message": "Filtro Id do Documento inválido"}


@responses.activate(registry=OrderedRegistry)
def test_download_documents_404_com_mensagem_de_ausencia_e_nao_encontrado():
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=404, json=SEM_REGISTROS)
    responses.add(responses.GET, _binario_url(UUID_BIN_1), status=404, json=SEM_REGISTROS)

    with pytest.warns(UserWarning, match="falharam") as avisos:
        df = _scraper().download_documents(_base_df([_doc(UUID_TEXT_1, UUID_BIN_1)]), with_binary=True)

    assert df.loc[0, "motivo_falha"] == "nao_encontrado"
    mensagem = str(avisos[0].message)
    assert "texto: nao_encontrado" in mensagem
    assert "binario: nao_encontrado" in mensagem
    assert "nao_encontrado: a API respondeu 404 com a mensagem de que não há registro do documento." in mensagem


@responses.activate(registry=OrderedRegistry)
def test_download_documents_404_de_processo_inexistente_continua_http_404():
    """O processo veio da listagem: o 404 que o nega é incoerência da API, e a retomada pede de novo."""
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=404, json=PROCESSO_INEXISTENTE)

    with pytest.warns(UserWarning, match="texto: http_404"):
        df = _scraper().download_documents(_base_df([_doc(UUID_TEXT_1)]))

    assert df.loc[0, "motivo_falha"] == "http_404"


@pytest.mark.parametrize(
    ("corpo", "motivo"),
    [
        (ID_INVALIDO, "entrada_invalida"),
        ({"code": 400, "message": "Requisição inválida"}, "http_400"),
        ({}, "http_400"),
    ],
    ids=["id_invalido", "outra_mensagem", "sem_mensagem"],
)
@responses.activate(registry=OrderedRegistry)
def test_download_documents_400_so_e_entrada_invalida_com_a_mensagem_do_id(corpo, motivo):
    responses.add(responses.GET, _texto_url("abc"), status=400, json=corpo)
    responses.add(responses.GET, _binario_url("abc"), status=400, json=corpo)

    with pytest.warns(UserWarning, match=f"texto: {motivo}.*binario: {motivo}"):
        df = _scraper().download_documents(_base_df([_doc("abc", "abc")]), with_binary=True)

    assert df.loc[0, "motivo_falha"] == motivo


@responses.activate(registry=OrderedRegistry)
def test_falha_passageira_do_binario_vence_o_texto_nao_encontrado():
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=404, json=SEM_REGISTROS)
    responses.add(responses.GET, _binario_url(UUID_BIN_1), status=403)

    with pytest.warns(UserWarning, match="texto: nao_encontrado.*binario: http_403"):
        df = _scraper().download_documents(_base_df([_doc(UUID_TEXT_1, UUID_BIN_1)]), with_binary=True)

    assert df.loc[0, "motivo_falha"] == "http_403"


# ---------------------------------------------------------------------------
# 200 com JSON na forma errada, ou sem JSON
# ---------------------------------------------------------------------------


@responses.activate(registry=OrderedRegistry)
def test_cpopg_listagem_forma_errada_e_json_invalido():
    scraper = _scraper()
    _add_lista(CNJ_1, status=200, json={"content": {"numeroProcesso": CNJ_1}})

    with pytest.warns(UserWarning, match="listagem: json_invalido"):
        df = scraper.cpopg(CNJ_1)

    assert df.loc[0, "status_consulta"] == STATUS_CONSULTA_FALHA
    assert df.loc[0, "motivo_falha"] == "json_invalido"


@responses.activate(registry=OrderedRegistry)
def test_cpopg_detalhes_lista_vazia_e_json_invalido():
    scraper = _scraper()
    numero = _add_lista_tipica(CNJ_1)
    _add_detalhes(numero, status=200, json=[])

    with pytest.warns(UserWarning, match="detalhes: json_invalido"):
        df = scraper.cpopg(CNJ_1)

    assert df.loc[0, "status_consulta"] == STATUS_CONSULTA_FALHA
    assert df.loc[0, "motivo_falha"] == "json_invalido"


@responses.activate(registry=OrderedRegistry)
def test_cpopg_listagem_sem_json_e_retentada_e_vira_json_invalido():
    scraper = _scraper()
    for _ in range(3):
        _add_lista(CNJ_1, status=200, body="<html>manutenção</html>", content_type="text/html")

    with pytest.warns(UserWarning, match="listagem: json_invalido"):
        df = scraper.cpopg(CNJ_1)

    assert df.loc[0, "motivo_falha"] == "json_invalido"
    assert len(responses.calls) == 3


# ---------------------------------------------------------------------------
# Texto e binário dividem a coluna de motivo, com o texto primeiro
# ---------------------------------------------------------------------------


@responses.activate(registry=OrderedRegistry)
def test_texto_falho_binario_bom():
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=404)
    responses.add(responses.GET, _binario_url(UUID_BIN_1), body=b"%PDF", status=200)

    with pytest.warns(UserWarning, match=r"1 download\(s\) de documento falharam.*texto: http_404"):
        df = scraper.download_documents(_base_df([_doc(UUID_TEXT_1, UUID_BIN_1)]), with_binary=True)

    assert df["texto"].loc[0] is None
    assert df.loc[0, "_raw_binary_api"] == b"%PDF"
    assert df.loc[0, "motivo_falha"] == "http_404"


@responses.activate(registry=OrderedRegistry)
def test_binario_falho_texto_bom():
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), body="conteúdo", status=200)
    responses.add(responses.GET, _binario_url(UUID_BIN_1), status=403)

    with pytest.warns(UserWarning, match="binario: http_403"):
        df = scraper.download_documents(_base_df([_doc(UUID_TEXT_1, UUID_BIN_1)]), with_binary=True)

    assert df.loc[0, "texto"] == "conteúdo"
    assert df["_raw_binary_api"].loc[0] is None
    assert df.loc[0, "motivo_falha"] == "http_403"


@responses.activate(registry=OrderedRegistry)
def test_texto_e_binario_falhos_motivo_do_texto_e_aviso_com_os_dois():
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=404)
    responses.add(responses.GET, _binario_url(UUID_BIN_1), status=403)

    with pytest.warns(UserWarning, match="falharam") as avisos:
        df = scraper.download_documents(_base_df([_doc(UUID_TEXT_1, UUID_BIN_1)]), with_binary=True)

    mensagem = str(avisos[0].message)
    assert mensagem.startswith("JusbrScraper.download_documents: 2 download(s) de documento falharam")
    # Cada falha diz o processo, a peça e o que dela faltou.
    assert f"processo {CNJ_1_FORMATADO}, documento {UUID_TEXT_1}, texto: http_404" in mensagem
    assert f"processo {CNJ_1_FORMATADO}, documento {UUID_BIN_1}, binario: http_403" in mensagem
    assert df.loc[0, "motivo_falha"] == "http_404"


@responses.activate(registry=OrderedRegistry)
def test_download_sem_falha_tem_motivo_none_e_nenhum_aviso(recwarn):
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), body="conteúdo", status=200)

    df = scraper.download_documents(_base_df([_doc(UUID_TEXT_1)]))

    assert df["motivo_falha"].loc[0] is None
    assert not [w for w in recwarn if issubclass(w.category, UserWarning)]


# ---------------------------------------------------------------------------
# 403: uma requisição só
# ---------------------------------------------------------------------------


@responses.activate(registry=OrderedRegistry)
def test_cpopg_403_nao_e_retentado():
    scraper = _scraper()
    _add_lista(CNJ_1, status=403, json={"erro": "negado"})

    with pytest.warns(UserWarning, match="listagem: http_403"):
        df = scraper.cpopg(CNJ_1)

    assert len(responses.calls) == 1
    assert df.loc[0, "motivo_falha"] == "http_403"


@responses.activate(registry=OrderedRegistry)
def test_documento_403_nao_e_retentado():
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=403)

    with pytest.warns(UserWarning, match="texto: http_403"):
        scraper.download_documents(_base_df([_doc(UUID_TEXT_1)]))

    assert len(responses.calls) == 1


# ---------------------------------------------------------------------------
# Timeout: retentado, e depois motivo ``timeout``
# ---------------------------------------------------------------------------


@responses.activate(registry=OrderedRegistry)
def test_documento_timeout_retentado_e_depois_motivo_timeout():
    scraper = _scraper()
    for _ in range(3):
        responses.add(responses.GET, _texto_url(UUID_TEXT_1), body=requests.ReadTimeout("lento"))

    with pytest.warns(UserWarning, match="texto: timeout"):
        df = scraper.download_documents(_base_df([_doc(UUID_TEXT_1)]))

    assert len(responses.calls) == 3
    assert df.loc[0, "motivo_falha"] == "timeout"


@responses.activate(registry=OrderedRegistry)
def test_listagem_timeout_retentado_recupera():
    scraper = _scraper()
    responses.add(responses.GET, LIST_URL, body=requests.ReadTimeout("lento"))
    numero = _add_lista_tipica(CNJ_1)
    _add_detalhes(numero, status=200, body=load_sample("jusbr", "cpopg/typical_single_details.json"))

    df = scraper.cpopg(CNJ_1)

    assert df["motivo_falha"].loc[0] is None
    assert df.loc[0, "numeroProcesso"] == numero


@responses.activate(registry=OrderedRegistry)
def test_conexao_nao_e_retentada_e_vira_motivo_conexao():
    scraper = _scraper()
    responses.add(responses.GET, LIST_URL, body=requests.ConnectionError("fora do ar"))

    with pytest.warns(UserWarning, match="listagem: conexao"):
        df = scraper.cpopg(CNJ_1)

    assert len(responses.calls) == 1
    assert df.loc[0, "motivo_falha"] == "conexao"


@responses.activate(registry=OrderedRegistry)
def test_conexao_que_cai_no_meio_do_corpo_vira_linha_conexao():
    """Antes, o ``ChunkedEncodingError`` escapava da linha de falha e interrompia o lote."""
    scraper = _scraper()
    responses.add(responses.GET, LIST_URL, body=requests.exceptions.ChunkedEncodingError("corpo cortado"))
    numero = _add_lista_tipica(CNJ_2)
    _add_detalhes(numero, status=200, body=load_sample("jusbr", "cpopg/typical_single_details.json"))

    with pytest.warns(UserWarning, match="listagem: conexao"):
        df = scraper.cpopg([CNJ_1, CNJ_2])

    assert list(df["motivo_falha"]) == ["conexao", None]


@responses.activate(registry=OrderedRegistry)
def test_corpo_comprimido_corrompido_vira_linha_resposta_inesperada():
    """Antes, o ``ContentDecodingError`` escapava da linha de falha e interrompia o lote."""
    scraper = _scraper()
    responses.add(responses.GET, LIST_URL, body=requests.exceptions.ContentDecodingError("gzip inválido"))
    numero = _add_lista_tipica(CNJ_2)
    _add_detalhes(numero, status=200, body=load_sample("jusbr", "cpopg/typical_single_details.json"))

    with pytest.warns(UserWarning, match="listagem: resposta_inesperada"):
        df = scraper.cpopg([CNJ_1, CNJ_2])

    assert list(df["motivo_falha"]) == ["resposta_inesperada", None]


# ---------------------------------------------------------------------------
# Exceção fora do vocabulário propaga
# ---------------------------------------------------------------------------


@responses.activate(registry=OrderedRegistry)
def test_cpopg_excecao_fora_do_vocabulario_vira_resposta_inesperada():
    scraper = _scraper()
    responses.add(responses.GET, LIST_URL, body=requests.TooManyRedirects("laço"))

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = scraper.cpopg(CNJ_1)

    assert df.loc[0, "status_consulta"] == STATUS_CONSULTA_FALHA
    assert df.loc[0, "motivo_falha"] == "resposta_inesperada"


@responses.activate(registry=OrderedRegistry)
def test_download_excecao_fora_do_vocabulario_vira_resposta_inesperada():
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), body=requests.TooManyRedirects("laço"))

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = scraper.download_documents(_base_df([_doc(UUID_TEXT_1)]))

    assert df.loc[0, "motivo_falha"] == "resposta_inesperada"


# ---------------------------------------------------------------------------
# Perfis HTTP
# ---------------------------------------------------------------------------


def test_perfis_declarados():
    perfis = JusbrScraper.perfis_http
    assert set(perfis) == {"listagem", "documento"}
    assert perfis["listagem"].timeout == 15
    assert perfis["documento"].timeout == 30
    for perfil in perfis.values():
        assert perfil.retry_on_timeout is True
        assert perfil.retry_on_connection_error is False
        assert perfil.retryable_statuses == RETRYABLE_STATUSES - {403}
        assert perfil.max_retries == 3
        assert perfil.base_backoff == 2.0


def test_politica_mescla_por_campo():
    scraper = jus.scraper("jusbr", politica={"documento": {"timeout": 10}})
    perfis = perfis_efetivos(scraper)
    documento = perfis["documento"]
    assert documento.timeout == 10
    assert documento.retry_on_timeout is True
    assert 403 not in documento.retryable_statuses
    assert perfis["listagem"].timeout == 15


@responses.activate(registry=OrderedRegistry)
def test_politica_chega_ao_documento(mocker):
    scraper = jus.scraper("jusbr", sleep_time=0.0, politica={"documento": {"timeout": 7}})
    scraper.auth(jwt_de_teste())
    espiao = mocker.spy(scraper.session, "request")
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), body="x", status=200)

    scraper.download_documents(_base_df([_doc(UUID_TEXT_1)]))

    assert espiao.call_args.kwargs["timeout"] == 7


# ---------------------------------------------------------------------------
# Aviso aponta para quem chamou; a falha também conta para a pausa
# ---------------------------------------------------------------------------


@responses.activate(registry=OrderedRegistry)
def test_aviso_agregado_aponta_para_quem_chamou():
    scraper = _scraper()
    _add_lista(CNJ_1, status=403, json={"erro": "negado"})

    with pytest.warns(UserWarning, match="falharam") as avisos:
        scraper.cpopg(CNJ_1)

    assert avisos[0].filename == __file__


@responses.activate(registry=OrderedRegistry)
def test_falha_da_listagem_tambem_pausa(mocker):
    scraper = jus.scraper("jusbr", sleep_time=0.25)
    scraper.auth(jwt_de_teste())
    pausas = relogio_do_intervalo(mocker)
    _add_lista(CNJ_1, status=403, json={"erro": "negado"})
    _add_lista(CNJ_2, status=403, json={"erro": "negado"})

    with pytest.warns(UserWarning, match="falharam"):
        scraper.cpopg([CNJ_1, CNJ_2])

    # A listagem que falhou conta como pedido: a seguinte espera sleep_time do fim dela.
    assert pausas == [0.25]


# ---------------------------------------------------------------------------
# Falha do SSO ao renovar o token: interrompe o lote como o 401
# ---------------------------------------------------------------------------


@responses.activate(registry=OrderedRegistry)
def test_cpopg_falha_do_sso_propaga_com_falhas_anteriores_na_nota():
    scraper = _scraper()
    for _ in range(3):
        _add_lista(CNJ_1, status=500, json={"erro": "x"})
    _sso_cai_na_chamada(scraper, 4)

    with pytest.raises(SsoPdpjIndisponivelError) as erro:
        scraper.cpopg([CNJ_1, CNJ_2])

    assert "Antes da falha do SSO, 1 consulta(s) de processo falharam" in _notas(erro.value)
    assert f"processo {CNJ_1_FORMATADO}, listagem: retry_esgotado_500" in _notas(erro.value)


@responses.activate(registry=OrderedRegistry)
def test_download_documents_falha_do_sso_propaga_com_falhas_anteriores_na_nota():
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=404)
    _sso_cai_na_chamada(scraper, 2)

    with pytest.raises(SsoPdpjIndisponivelError) as erro:
        scraper.download_documents(_base_df([_doc(UUID_TEXT_1), _doc(UUID_TEXT_2)]))

    assert "Antes da falha do SSO, 1 download(s) de documento falharam" in _notas(erro.value)
    assert f"documento {UUID_TEXT_1}, texto: http_404" in _notas(erro.value)


@responses.activate(registry=OrderedRegistry)
def test_cpopg_falha_do_sso_sem_falhas_anteriores_sai_sem_nota():
    scraper = _scraper()
    _sso_cai_na_chamada(scraper, 1)

    with pytest.raises(SsoPdpjIndisponivelError) as erro:
        scraper.cpopg(CNJ_1)

    assert _notas(erro.value) == ""


@responses.activate
def test_texto_so_com_espaco_sai_none_sem_motivo():
    """Texto só com espaço não é falha: ``texto`` sai ``None``, como no PDPJ, e o bruto fica."""
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), body=" \n\t\xa0 ", status=200)

    df = _scraper().download_documents(_base_df([_doc(UUID_TEXT_1)]))

    assert df.iloc[0]["texto"] is None
    assert df.iloc[0]["_raw_text_api"] == " \n\t\xa0 "
    assert df.iloc[0]["motivo_falha"] is None


# ---------------------------------------------------------------------------
# Peça sem ``arquivo`` no metadado: sem requisição, sem falha
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("arquivo", ["ausente", None, {}])
@responses.activate
def test_peca_sem_arquivo_nao_gera_requisicao_nem_falha(arquivo):
    """A API omite ``arquivo`` na peça que não tem texto, e responde 404 ao pedido de texto dela."""
    sem_arquivo = _doc(UUID_TEXT_1, UUID_BIN_1)
    if arquivo == "ausente":
        del sem_arquivo["arquivo"]
    else:
        sem_arquivo["arquivo"] = arquivo

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = _scraper().download_documents(_base_df([sem_arquivo]), with_binary=True)

    assert len(responses.calls) == 0
    assert len(df) == 1
    linha = df.iloc[0]
    assert linha["idDocumento"] == UUID_TEXT_1
    assert linha["processo"] == CNJ_1_FORMATADO
    assert linha["texto"] is None
    assert linha["_raw_text_api"] is None
    assert linha["_raw_binary_api"] is None
    assert linha["motivo_falha"] is None


@responses.activate
def test_peca_com_arquivo_no_mesmo_lote_continua_baixando():
    sem_arquivo = _doc(UUID_TEXT_1)
    del sem_arquivo["arquivo"]
    responses.add(responses.GET, _texto_url(UUID_TEXT_2), body="texto da peca", status=200)

    df = _scraper().download_documents(_base_df([sem_arquivo, _doc(UUID_TEXT_2)]))

    # Só a peça com arquivo chega ao tribunal.
    assert len(responses.calls) == len(chamadas_para(_texto_url(UUID_TEXT_2))) == 1
    assert df["texto"].tolist() == [None, "texto da peca"]
    assert df["motivo_falha"].tolist() == [None, None]


@responses.activate(registry=OrderedRegistry)
def test_bloqueio_no_binario_vence_o_erro_do_texto():
    """O texto que falha não esconde o bloqueio anti-bot do binário: a linha sai ``bloqueio_anti_bot``."""
    scraper = _scraper()
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=404)
    responses.add(
        responses.GET, _binario_url(UUID_BIN_1), body=WafChallengeError("JusBR", _binario_url(UUID_BIN_1)),
    )

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        df = scraper.download_documents(_base_df([_doc(UUID_TEXT_1, UUID_BIN_1)]), with_binary=True)

    assert df.loc[0, "motivo_falha"] == "bloqueio_anti_bot"


@responses.activate
def test_cpopg_sem_pedido_leva_o_cnj_com_mascara_e_o_invalido_como_consultado():
    """Depois do bloqueio, o CNJ sem pedido sai com a máscara em ``processo``, e o inválido, ``entrada_invalida``."""
    scraper = _scraper()
    _add_lista(CNJ_1, body=WafChallengeError("JusBR", LIST_URL))
    formatado = "1111111-11.1111.1.11.1111"

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        df = scraper.cpopg([CNJ_1, "sem número", formatado])

    linhas = df.set_index("processo_pesquisado")
    assert linhas.loc[CNJ_2, "processo"] == formatado
    assert linhas.loc[CNJ_2, "motivo_falha"] == "bloqueio_anti_bot"
    assert linhas.loc["sem número", "status_consulta"] == STATUS_CONSULTA_FALHA
    assert linhas.loc["sem número", "motivo_falha"] == "entrada_invalida"


@responses.activate
def test_aviso_do_cpopg_sem_retomada_tem_o_processo_sem_pedido():
    """O CNJ que o bloqueio deixou sem pedido e a célula vazia entram no aviso da lista, como no da pasta.

    Antes, sem ``retomada``, o aviso saía só da lista montada nos pedidos, e o
    CNJ seguinte ao bloqueio ficava de fora; a linha dele já trazia o motivo.
    """
    _add_lista(CNJ_1, body=WafChallengeError("JusBR", LIST_URL))

    with pytest.warns(UserWarning, match="bloqueio_anti_bot") as avisos:
        _scraper().cpopg([CNJ_1, CNJ_2, None])  # type: ignore[list-item]  # a célula vazia da tabela

    texto = " ".join(avisos_de_falha(avisos))
    assert "3 consulta(s) de processo falharam" in texto
    # O detalhe do pedido que falhou continua.
    assert f"processo {CNJ_1_FORMATADO}, listagem: bloqueio_anti_bot" in texto
    assert f"processo {CNJ_2_FORMATADO}: bloqueio_anti_bot" in texto
    assert "processo (vazio): entrada_invalida" in texto


@responses.activate
def test_aviso_do_download_documents_sem_retomada_tem_o_documento_sem_pedido():
    """Cada documento que o bloqueio deixou sem pedido entra no aviso com o uuid, como o documento consultado.

    Antes, a entrada era só ``processo <n>: <motivo>``, repetida a cada documento do processo.
    """
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), body=WafChallengeError("JusBR", _texto_url(UUID_TEXT_1)))
    documentos_2 = [_doc(UUID_TEXT_2, cnj=CNJ_2), _doc(None, UUID_BIN_1, cnj=CNJ_2)]
    base = pd.concat([_base_df([_doc(UUID_TEXT_1)]), _base_df(documentos_2, cnj=CNJ_2)])

    with pytest.warns(UserWarning, match="bloqueio_anti_bot") as avisos:
        df = _scraper().download_documents(base, with_binary=True)

    assert df["motivo_falha"].tolist() == ["bloqueio_anti_bot"] * 3
    texto = " ".join(avisos_de_falha(avisos))
    assert "3 download(s) de documento falharam" in texto
    assert f"processo {CNJ_1_FORMATADO}, documento {UUID_TEXT_1}, texto: bloqueio_anti_bot" in texto
    assert f"processo {CNJ_2_FORMATADO}, documento {UUID_TEXT_2}: bloqueio_anti_bot" in texto
    assert f"processo {CNJ_2_FORMATADO}, documento {UUID_BIN_1}: bloqueio_anti_bot" in texto  # o uuid do binário


@responses.activate
def test_documento_sem_uuid_nao_sai_do_processo_sem_pedido_nem_ocupa_o_limite():
    """Como no processo consultado, o documento sem uuid é pulado, e o limite vale para o processo, não para a linha."""
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), body=WafChallengeError("JusBR", _texto_url(UUID_TEXT_1)))
    uuid_3 = "44444444-4444-4444-4444-444444444444"
    documentos_2 = [_doc(None, cnj=CNJ_2), _doc(UUID_TEXT_2, cnj=CNJ_2)]
    base = pd.concat([
        _base_df([_doc(UUID_TEXT_1)]),
        _base_df(documentos_2, cnj=CNJ_2),
        _base_df([_doc(uuid_3, cnj=CNJ_2)], cnj=CNJ_2),
    ])

    with pytest.warns(UserWarning, match="bloqueio_anti_bot") as avisos:
        df = _scraper().download_documents(base, max_docs_per_process=1)

    assert df["idDocumento"].tolist() == [UUID_TEXT_1, UUID_TEXT_2]
    texto = " ".join(avisos_de_falha(avisos))
    assert f"processo {CNJ_2_FORMATADO}, documento {UUID_TEXT_2}: bloqueio_anti_bot" in texto
    assert "(vazio)" not in texto
    assert uuid_3 not in texto


@responses.activate
def test_limite_do_processo_sem_pedido_conta_os_documentos_baixados_antes_na_tabela():
    """O processo que volta depois do bloqueio, em outra linha, não passa do limite que já usou antes dele."""
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), body="texto")
    responses.add(responses.GET, _texto_url(UUID_TEXT_2, cnj=CNJ_2), body=WafChallengeError("JusBR", LIST_URL))
    uuid_3 = "44444444-4444-4444-4444-444444444444"
    base = pd.concat([
        _base_df([_doc(UUID_TEXT_1)]),
        _base_df([_doc(UUID_TEXT_2, cnj=CNJ_2)], cnj=CNJ_2),
        _base_df([_doc(uuid_3)]),
    ])

    with pytest.warns(UserWarning, match="bloqueio_anti_bot") as avisos:
        df = _scraper().download_documents(base, max_docs_per_process=1)

    assert df["idDocumento"].tolist() == [UUID_TEXT_1, UUID_TEXT_2]
    assert uuid_3 not in " ".join(avisos_de_falha(avisos))


@responses.activate
def test_peca_sem_arquivo_deixada_sem_pedido_sai_sem_motivo_e_fora_do_aviso():
    """Como no processo consultado, a peça sem ``arquivo``, que não seria pedida, não leva o motivo do bloqueio."""
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), body=WafChallengeError("JusBR", _texto_url(UUID_TEXT_1)))
    sem_arquivo = _doc(UUID_BIN_1, cnj=CNJ_2)
    del sem_arquivo["arquivo"]
    base = pd.concat([_base_df([_doc(UUID_TEXT_1)]), _base_df([_doc(UUID_TEXT_2, cnj=CNJ_2), sem_arquivo], cnj=CNJ_2)])

    with pytest.warns(UserWarning, match="bloqueio_anti_bot") as avisos:
        df = _scraper().download_documents(base, with_binary=True)

    assert df["motivo_falha"].tolist() == ["bloqueio_anti_bot", "bloqueio_anti_bot", None]
    texto = " ".join(avisos_de_falha(avisos))
    assert f"processo {CNJ_2_FORMATADO}, documento {UUID_TEXT_2}: bloqueio_anti_bot" in texto
    assert UUID_BIN_1 not in texto


@responses.activate
def test_aviso_do_download_documents_com_retomada_tem_o_documento_lido_da_pasta(tmp_path):
    """O documento que falhou, lido da pasta da retomada, entra no aviso com o uuid do pedido que falhou."""
    responses.add(responses.GET, _texto_url(UUID_TEXT_1), status=404)
    responses.add(responses.GET, _binario_url(UUID_BIN_1), status=403)

    with pytest.warns(UserWarning, match="2 download") as avisos:
        df = _scraper().download_documents(
            _base_df([_doc(UUID_TEXT_1), _doc(None, UUID_BIN_1)]), retomada=tmp_path / "docs",
            with_binary=True,
        )

    assert df["motivo_falha"].tolist() == ["http_404", "http_403"]
    texto = " ".join(avisos_de_falha(avisos))
    assert f"processo {CNJ_1_FORMATADO}, documento {UUID_TEXT_1}: http_404" in texto
    assert f"processo {CNJ_1_FORMATADO}, documento {UUID_BIN_1}: http_403" in texto


@responses.activate
def test_401_do_cpopg_leva_na_nota_o_numero_que_o_laco_recusou_antes():
    """O número recusado entra na nota no lugar dele (o laço chama ``sem_consulta`` na ordem); o de depois, não."""
    _add_lista(CNJ_1, status=401, json={"erro": "token"})

    with pytest.raises(requests.HTTPError) as erro:
        _scraper().cpopg([None, "123", CNJ_1, "456"])  # type: ignore[list-item]  # a célula vazia

    notas = _notas(erro.value)
    assert "Antes do 401, 2 consulta(s) de processo falharam" in notas
    assert "processo (vazio): entrada_invalida; processo 123: entrada_invalida" in notas
    assert "456" not in notas
