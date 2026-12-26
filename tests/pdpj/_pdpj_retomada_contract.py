"""O que outros testes usam de ``test_pdpj_retomada_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import responses

import juscraper as jus
from juscraper.aggregators.pdpj.download import BASE_URL
from juscraper.common.cnj import format_cnj
from tests._amostras_de_falha import levantar
from tests._helpers import LoteRetomavel, load_sample, processo_sem_mascara
from tests.pdpj._raspador import FAKE_TOKEN, PROCESSO_INEXISTENTE

PROCESSOS = ["10029886420194014100", "00000011120248260100", "00000022220248260100"]


def raspador_pdpj():
    scraper = jus.scraper("pdpj", sleep_time=0)
    scraper.auth(FAKE_TOKEN)
    return scraper


def lote_retomavel(_tmp_path: Path, _mocker) -> LoteRetomavel:
    """O ``documentos`` no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``)."""
    pdpj = raspador_pdpj()

    def conferir(lida: pd.DataFrame) -> None:
        motivos = {p: m for p, m in zip(lida["processo"], lida["motivo_falha"], strict=True) if isinstance(m, str)}
        assert motivos == {format_cnj(PROCESSOS[1]): "nao_encontrado"}

    return LoteRetomavel(
        PROCESSOS,
        _documentos,
        _pedidos,
        consultar=lambda processos, pasta: pdpj.documentos(processos, retomada=pasta),
        aviso="nao_encontrado",
        conferir=conferir,
        chave="processo",
        tabela=processo_sem_mascara,
        interrupcao=ImportError("cannot import name 'x'"),  # a falha que propaga derruba o lote
    )


def _documentos(processo: str, falha: BaseException | None = None) -> None:
    """A lista de documentos do processo (o 2º não existe, 404); com ``falha``, o pedido a levanta."""
    url = f"{BASE_URL}/processos/{processo}/documentos"
    if falha is not None:
        responses.add_callback(responses.GET, url, callback=levantar(falha))
    elif processo == PROCESSOS[1]:
        responses.add(responses.GET, url, body=PROCESSO_INEXISTENTE, status=404, content_type="application/json")
    else:
        body = load_sample("pdpj", "documentos/lista_normal.json")
        responses.add(responses.GET, url, body=body, content_type="application/json")


def _pedidos() -> list[str]:
    return [str(chamada.request.url).split("/processos/")[1].split("/")[0] for chamada in responses.calls]


def registrar_texto(processo: str, documento: str, body: str | Exception = "conteudo") -> None:
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos/{processo}/documentos/{documento}/texto",
        body=body,
        content_type="text/plain",
    )
