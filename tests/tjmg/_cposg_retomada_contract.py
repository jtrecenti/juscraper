"""O que outros testes usam de ``test_cposg_retomada_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import responses
from responses import matchers

import juscraper as jus
from tests._amostras_de_falha import levantar
from tests._helpers import LoteRetomavel
from tests.tjmg._helpers import MULTI, NAO_ENCONTRADO, RESULTADO_URL, SINGLE, add_cposg_numero

NUMEROS = [SINGLE, NAO_ENCONTRADO, MULTI]


def _registrar(numero: str, falha: BaseException | None = None) -> None:
    if falha is not None:
        responses.add_callback(
            responses.GET,
            RESULTADO_URL,
            callback=levantar(falha),
            match=[matchers.query_param_matcher({"listaProcessos": numero})],
        )
    else:
        add_cposg_numero(numero)


def _consultados() -> list[str]:
    """Os números pedidos à página de resultado, na ordem."""
    urls = [urlparse(str(chamada.request.url)) for chamada in responses.calls]
    return [parse_qs(url.query)["listaProcessos"][0] for url in urls if "resultado" in url.path]


def lote_retomavel(_tmp_path: Path, _mocker) -> LoteRetomavel:
    """O ``cposg`` no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``)."""
    tjmg = jus.scraper("tjmg", sleep_time=0)

    def conferir(lida: pd.DataFrame) -> None:
        assert lida["id_cnj"].tolist() == [SINGLE, NAO_ENCONTRADO, MULTI, MULTI]
        assert lida["processo_interno"].tolist()[2:] == ["1.0000.26.149284-7/001", "1.0000.26.149284-7/002"]
        assert lida["partes"][0][0]["advogados"] == [{"oab": "000000N/MG", "nome": "Advogado Ficticio 12"}]

    return LoteRetomavel(
        NUMEROS,
        _registrar,
        _consultados,
        consultar=lambda numeros, pasta: tjmg.cposg(numeros, retomada=pasta),
        baixar=lambda numeros, pasta: tjmg.cposg_download(numeros, retomada=pasta),
        ler=tjmg.cposg_parse,
        aviso="nao_encontrado",
        conferir=conferir,
    )
