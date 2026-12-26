"""O que outros testes usam de ``test_retomada_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from tests._amostras_de_falha import levantar
from tests._helpers import LoteRetomavel, jwt_de_teste, load_sample, params_enviados, processo_sem_mascara

LIST_URL = "https://portaldeservicos.pdpj.jus.br/api/v2/processos/"

TEXT_URL = "https://api-processo.data-lake.pdpj.jus.br/processo-api/api/v1/processos"

CNJ_1 = "00000000000000000000"

CNJ_2 = "11111111111111111111"

AMOSTRAS = {CNJ_1: "cpopg/list_two_first", CNJ_2: "cpopg/list_two_second"}


def raspador_jusbr():
    scraper = jus.scraper("jusbr", sleep_time=0)
    scraper.auth(jwt_de_teste())
    return scraper


def _registrar_processo(cnj: str) -> None:
    """A lista e os detalhes do CNJ, dos samples capturados."""
    lista = load_sample("jusbr", f"{AMOSTRAS[cnj]}.json")
    numero = json.loads(lista)["content"][0]["numeroProcesso"]
    responses.add(
        responses.GET,
        LIST_URL,
        body=lista,
        content_type="application/json",
        match=[query_param_matcher({"numeroProcesso": cnj})],
    )
    responses.add(
        responses.GET,
        f"{LIST_URL}{numero}",
        content_type="application/json",
        body=load_sample("jusbr", f"{AMOSTRAS[cnj]}_details.json"),
    )


def _registrar(cnj: str, falha: BaseException | None = None) -> None:
    """O processo do CNJ; com ``falha``, a lista dele levanta."""
    if falha is None:
        _registrar_processo(cnj)
    else:
        responses.add_callback(
            responses.GET, LIST_URL, callback=levantar(falha), match=[query_param_matcher({"numeroProcesso": cnj})]
        )


def _buscados() -> list[str]:
    """Os CNJs pedidos à lista, na ordem (o pedido dos detalhes não leva ``numeroProcesso``)."""
    consultas = [params_enviados(chamada.request) for chamada in responses.calls]
    return [str(consulta["numeroProcesso"]) for consulta in consultas if "numeroProcesso" in consulta]


def lote_retomavel(_tmp_path: Path, _mocker) -> LoteRetomavel:
    """O ``cpopg`` no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``)."""
    jusbr = raspador_jusbr()
    return LoteRetomavel(
        [CNJ_1, CNJ_2],
        _registrar,
        _buscados,
        consultar=lambda cnjs, pasta: jusbr.cpopg(cnjs, retomada=pasta),
        chave="processo",
        tabela=processo_sem_mascara,
    )


def linha_base(cnj: str, uuid: str) -> dict:
    """Um processo com um documento só de texto."""
    documento = {
        "idDocumento": uuid,
        "sequencia": 1,
        "descricao": "Peticao",
        "tipo": "PETICAO",
        "arquivo": {"id": "a"},
        "hrefTexto": f"/processos/{cnj}/documentos/{uuid}/texto",
    }
    return {
        "processo_pesquisado": cnj,
        "numeroProcesso": cnj,
        "processo": cnj,
        "idCodexTribunal": "TRIB",
        "detalhes": {"dadosBasicos": {"documentos": [documento]}},
    }


def tabela_base() -> pd.DataFrame:
    """Dois processos, cada um com um documento só de texto."""
    return pd.DataFrame([linha_base(CNJ_1, "uuid-1"), linha_base(CNJ_2, "uuid-2")])


def registrar_texto(cnj: str, uuid: str, *, callback=None) -> None:
    url = f"{TEXT_URL}/{cnj}/documentos/{uuid}/texto"
    if callback is not None:
        responses.add_callback(responses.GET, url, callback=callback)
    else:
        responses.add(responses.GET, url, body=load_sample("jusbr", "documents/text_typical.txt"))
