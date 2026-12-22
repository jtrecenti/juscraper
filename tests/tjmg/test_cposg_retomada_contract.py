"""Contrato da retomada no ``cposg`` do TJMG: cada número vai para a pasta com as linhas dos seus recursos.

O laço próprio de ``tjmg/cposg_download.py`` passou ao laço de itens comum
(``consultar_em_lote``); a parada do captcha continua no ``_Lote``.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import responses
from responses import matchers

import juscraper as jus
from tests._amostras_de_falha import levantar
from tests._helpers import LoteRetomavel, load_sample_bytes

BASE = "https://www4.tjmg.jus.br/juridico/sf"
RESULTADO_URL = f"{BASE}/proc_resultado2.jsp"
PARTES_URL = f"{BASE}/proc_partes_advogados2.jsp"

SINGLE = "00003597920208130205"
MULTI = "50003445720258130461"
NAO_ENCONTRADO = "12345678920208130024"
NUMEROS = [SINGLE, NAO_ENCONTRADO, MULTI]


def _add(url: str, numero: str, sample: str) -> None:
    responses.add(
        responses.GET,
        url,
        body=load_sample_bytes("tjmg", f"cposg/{sample}.html"),
        content_type="text/html; charset=ISO-8859-1",
        match=[matchers.query_param_matcher({"listaProcessos": numero})],
    )


def _registrar(numero: str, falha: BaseException | None = None) -> None:
    if falha is not None:
        responses.add_callback(
            responses.GET, RESULTADO_URL, callback=levantar(falha),
            match=[matchers.query_param_matcher({"listaProcessos": numero})],
        )
    elif numero == SINGLE:
        _add(RESULTADO_URL, SINGLE, "resultado_single")
        _add(PARTES_URL, "10000264083767001", "partes_single")
    elif numero == MULTI:
        _add(RESULTADO_URL, MULTI, "resultado_multi")
        _add(PARTES_URL, "10000261492847001", "partes_multi_1")
        _add(PARTES_URL, "10000261492847002", "partes_multi_2")
    else:
        _add(RESULTADO_URL, numero, "resultado_not_found")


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
        NUMEROS, _registrar, _consultados,
        consultar=lambda numeros, pasta: tjmg.cposg(numeros, retomada=pasta),
        baixar=lambda numeros, pasta: tjmg.cposg_download(numeros, retomada=pasta),
        ler=tjmg.cposg_parse, aviso="nao_encontrado", conferir=conferir,
    )
