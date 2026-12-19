"""Contrato da retomada no ``cpopg`` e no ``download_documents`` do JusBR (unidade ``item``).

No ``cpopg`` cada CNJ vai para a pasta como as suas linhas; no
``download_documents``, cada processo da base, com os documentos dele.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import jwt
import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from tests._helpers import LoteRetomavel, levantar, load_sample

LIST_URL = "https://portaldeservicos.pdpj.jus.br/api/v2/processos/"
TEXT_URL = "https://api-processo.data-lake.pdpj.jus.br/processo-api/api/v1/processos"
HMAC_KEY = "0123456789abcdef0123456789abcdef-test"
CNJ_1 = "00000000000000000000"
CNJ_2 = "11111111111111111111"
AMOSTRAS = {CNJ_1: "cpopg/list_two_first", CNJ_2: "cpopg/list_two_second"}


@pytest.fixture(autouse=True)
def _sem_espera(mocker):
    mocker.patch("time.sleep")


def _jusbr():
    scraper = jus.scraper("jusbr", sleep_time=0)
    scraper.auth(jwt.encode({"sub": "tester", "exp": 9999999999}, HMAC_KEY, algorithm="HS256"))
    return scraper


def _registrar_processo(cnj: str) -> None:
    """A lista e os detalhes do CNJ, dos samples capturados."""
    lista = load_sample("jusbr", f"{AMOSTRAS[cnj]}.json")
    numero = json.loads(lista)["content"][0]["numeroProcesso"]
    responses.add(responses.GET, LIST_URL, body=lista, content_type="application/json",
                  match=[query_param_matcher({"numeroProcesso": cnj})])
    responses.add(responses.GET, f"{LIST_URL}{numero}", content_type="application/json",
                  body=load_sample("jusbr", f"{AMOSTRAS[cnj]}_details.json"))


def _registrar(cnj: str, falha: BaseException | None = None) -> None:
    """O processo do CNJ; com ``falha``, a lista dele levanta."""
    if falha is None:
        _registrar_processo(cnj)
    else:
        responses.add_callback(responses.GET, LIST_URL, callback=levantar(falha),
                               match=[query_param_matcher({"numeroProcesso": cnj})])


def _buscados() -> list[str]:
    """Os CNJs pedidos à lista, na ordem (o pedido dos detalhes não leva ``numeroProcesso``)."""
    consultas = [parse_qs(urlparse(str(chamada.request.url)).query) for chamada in responses.calls]
    return [consulta["numeroProcesso"][0] for consulta in consultas if "numeroProcesso" in consulta]


def lote_retomavel(_tmp_path: Path, _mocker) -> LoteRetomavel:
    """O ``cpopg`` no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``)."""
    jusbr = _jusbr()
    return LoteRetomavel(
        [CNJ_1, CNJ_2], _registrar, _buscados,
        consultar=lambda cnjs, pasta: jusbr.cpopg(cnjs, retomada=pasta), chave="processo",
    )


def _base() -> pd.DataFrame:
    """Dois processos, cada um com um documento só de texto."""
    def linha(cnj: str, uuid: str) -> dict:
        documento = {"idDocumento": uuid, "sequencia": 1, "descricao": "Peticao", "tipo": "PETICAO",
                     "arquivo": {"id": "a"}, "hrefTexto": f"/processos/{cnj}/documentos/{uuid}/texto"}
        return {"processo_pesquisado": cnj, "numeroProcesso": cnj, "processo": cnj, "idCodexTribunal": "TRIB",
                "detalhes": {"dadosBasicos": {"documentos": [documento]}}}

    return pd.DataFrame([linha(CNJ_1, "uuid-1"), linha(CNJ_2, "uuid-2")])


def _registrar_texto(cnj: str, uuid: str, *, callback=None) -> None:
    url = f"{TEXT_URL}/{cnj}/documentos/{uuid}/texto"
    if callback is not None:
        responses.add_callback(responses.GET, url, callback=callback)
    else:
        responses.add(responses.GET, url, body=load_sample("jusbr", "documents/text_typical.txt"))


@responses.activate
def test_documentos_interrompidos_retomam_pelo_processo(tmp_path) -> None:
    """A interrupção no 2º processo deixa o 1º na pasta; a retomada pede só o documento do 2º."""
    jusbr = _jusbr()
    _registrar_texto(CNJ_1, "uuid-1")
    _registrar_texto(CNJ_2, "uuid-2", callback=levantar(KeyboardInterrupt()))
    pasta = tmp_path / "docs"
    with pytest.raises(KeyboardInterrupt):
        jusbr.download_documents(_base(), retomada=pasta)

    responses.reset()
    _registrar_texto(CNJ_2, "uuid-2")
    resultado = jusbr.download_documents(_base(), retomada=pasta)
    assert [str(chamada.request.url).split("?")[0] for chamada in responses.calls] == [
        f"{TEXT_URL}/{CNJ_2}/documentos/uuid-2/texto"
    ]

    _registrar_texto(CNJ_1, "uuid-1")
    sem_pasta = jusbr.download_documents(_base())
    pd.testing.assert_frame_equal(resultado, sem_pasta, check_dtype=False)
    assert resultado["numero_processo"].tolist() == [CNJ_1, CNJ_2]


@responses.activate
def test_documentos_de_outra_base_sao_recusados(tmp_path) -> None:
    jusbr = _jusbr()
    _registrar_texto(CNJ_1, "uuid-1")
    _registrar_texto(CNJ_2, "uuid-2")
    pasta = tmp_path / "docs"
    jusbr.download_documents(_base(), retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError):
        jusbr.download_documents(_base().iloc[::-1], retomada=pasta)
    assert not responses.calls
