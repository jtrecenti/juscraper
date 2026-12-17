"""Contrato da retomada no ``cpopg`` do TRF6: cada CNJ vai para a pasta como a linha do ``cpopg``.

O lote entra no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``).
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs

import pandas as pd
import responses

import juscraper as jus
from juscraper.courts.trf6 import download
from juscraper.utils.cnj import clean_cnj
from tests._helpers import LoteRetomavel, corpo_enviado, levantar
from tests.trf6._mock import FAKE_CAPTCHA, POST_URL, busca, form

CNJ_CUMPRIMENTO = "00000000020994060000"
CNJ_NORMAL = "10052295520234063801"
AMOSTRAS = {CNJ_CUMPRIMENTO: "detail_cumprimento_sentenca.html", CNJ_NORMAL: "detail_normal.html"}


def _registrar(cnj: str, falha: BaseException | None = None) -> None:
    """O formulário e a busca do CNJ, respondidos na ordem do registro; com ``falha``, a busca levanta."""
    form()
    if falha is not None:
        responses.add_callback(responses.POST, POST_URL, callback=levantar(falha))
    else:
        busca(f"cpopg/{AMOSTRAS[cnj]}")


def _buscados() -> list[str]:
    """Os CNJs pedidos à busca, na ordem."""
    corpos = [parse_qs(corpo_enviado(chamada.request)) for chamada in responses.calls]
    return [clean_cnj(corpo["txtNumProcesso"][0]) for corpo in corpos if "txtNumProcesso" in corpo]


def lote_retomavel(_tmp_path: Path, mocker) -> LoteRetomavel:
    """O ``cpopg`` no contrato compartilhado da retomada por item."""
    mocker.patch.object(download, "solve_captcha", return_value=FAKE_CAPTCHA)
    trf6 = jus.scraper("trf6", sleep_time=0)

    def conferir(lida: pd.DataFrame) -> None:
        assert lida["id_cnj"].tolist() == list(AMOSTRAS)
        assert lida["processo"].tolist()[1] == "1005229-55.2023.4.06.3801"

    return LoteRetomavel(
        list(AMOSTRAS), _registrar, _buscados,
        consultar=lambda cnjs, pasta: trf6.cpopg(cnjs, retomada=pasta),
        baixar=lambda cnjs, pasta: trf6.cpopg_download(cnjs, retomada=pasta),
        ler=trf6.cpopg_parse, conferir=conferir,
    )
