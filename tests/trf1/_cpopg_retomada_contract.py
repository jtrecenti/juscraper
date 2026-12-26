"""O que outros testes usam de ``test_cpopg_retomada_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import responses
from responses import matchers

import juscraper as jus
from juscraper.common.cnj import clean_cnj
from juscraper.courts._pje_api.download import busca_url
from juscraper.courts.trf1.client import API_URL_1G, APLICACAO_1G
from tests import _pje_api
from tests._amostras_de_falha import levantar
from tests._helpers import LoteRetomavel, params_enviados

SAMPLES = Path(__file__).parent / "samples" / "cpopg"

CNJ_SEM_RESULTADO = "00000000020994010000"

CNJ_PAGINADO = "10030632720234013304"

CNJ_NORMAL = "10088283520214013502"

CNJS = [CNJ_SEM_RESULTADO, CNJ_PAGINADO, CNJ_NORMAL]

NUMEROS = {
    CNJ_SEM_RESULTADO: "0000000-00.2099.4.01.0000",
    CNJ_PAGINADO: "1003063-27.2023.4.01.3304",
    CNJ_NORMAL: "1008828-35.2021.4.01.3502",
}


def _registrar(cnj: str, falha: BaseException | None = None) -> None:
    """A busca, ``/dados`` e os recursos do CNJ; com ``falha``, só a busca, que levanta."""
    if falha is not None:
        responses.add_callback(
            responses.GET,
            busca_url(API_URL_1G),
            callback=levantar(falha),
            match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": NUMEROS[cnj]})],
        )
    elif cnj == CNJ_SEM_RESULTADO:
        responses.add(
            responses.GET,
            busca_url(API_URL_1G),
            json=_pje_api.carregar(SAMPLES, "sem_resultado_busca.json"),
            match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": NUMEROS[cnj]})],
        )
    else:
        _pje_api.registrar_processo(APLICACAO_1G, SAMPLES, "paginado" if cnj == CNJ_PAGINADO else "normal")


def _buscados() -> list[str]:
    """Os CNJs pedidos à busca, na ordem."""
    return [
        clean_cnj(str(params_enviados(chamada.request)["numeroProcesso"]))
        for chamada in responses.calls
        if "numeroProcesso" in str(chamada.request.url)
    ]


def lote_retomavel(_tmp_path: Path, _mocker) -> LoteRetomavel:
    """O ``cpopg`` no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``).

    O CNJ que a busca não acha sai ``nao_encontrado``, com aviso, e não é pedido de novo.
    """
    trf1 = jus.scraper("trf1", sleep_time=0)

    def conferir(lida: pd.DataFrame) -> None:
        assert lida["id_cnj"].tolist() == CNJS
        assert lida["motivo_falha"].fillna("").tolist() == ["nao_encontrado", "", ""]
        assert lida["processo"].tolist()[1:] == [NUMEROS[CNJ_PAGINADO], NUMEROS[CNJ_NORMAL]]
        assert len(lida["movimentacoes"][1]) == 55

    return LoteRetomavel(
        CNJS,
        _registrar,
        _buscados,
        consultar=lambda cnjs, pasta: trf1.cpopg(cnjs, retomada=pasta),
        baixar=lambda cnjs, pasta: trf1.cpopg_download(cnjs, retomada=pasta),
        ler=trf1.cpopg_parse,
        conferir=conferir,
        aviso="nao_encontrado",
    )
