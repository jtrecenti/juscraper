"""Os cenários dos downloads em lote com ``retomada=``, comuns a dois contratos.

``tests/test_retomada_pasta_completa.py`` confere que a pasta completa volta sem requisição, e
``tests/test_retomada_arquivo_apagado_contract.py``, que o arquivo apagado do destino é baixado de novo. Cada
cenário registra o portal simulado e devolve a chamada, que recebe a pasta da ``retomada``.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
import responses

import juscraper as jus
from juscraper.courts.tse.download import INTEIRO_TEOR_URL
from tests._helpers import PDF_FALSO, load_sample_bytes, registrar_rota_acordao
from tests.stf import _pecas as stf_pecas
from tests.stm import _inteiro_teor_contract as stm_inteiro_teor
from tests.tjac._acordao_contract import CNJ as TJAC_PROCESSO
from tests.tjal._acordao_contract import APELACAO as TJAL_PROCESSO
from tests.tjal._acordao_contract import JULGAMENTO as TJAL_JULGAMENTO
from tests.tjam._acordao_contract import APELACAO as TJAM_PROCESSO
from tests.tjam._acordao_contract import JULGAMENTO as TJAM_JULGAMENTO
from tests.tjms import _cjpg_contract as tjms_cjpg
from tests.tjsp import _acordao_contract as tjsp_acordao
from tests.tjsp import _sentenca_contract as tjsp_sentenca

Chamada = Callable[[Path], Any]


def _stm_baixar_inteiros_teores(_mocker) -> Chamada:
    stm_inteiro_teor.registrar_pdf(stm_inteiro_teor.URL_EPROC)
    cjsg = stm_inteiro_teor.tabela_cjsg(stm_inteiro_teor.URL_EPROC)
    # O destino fica fora da pasta: o PDF já gravado não pede nada, e a pasta é que tem de dispensar o pedido.
    return lambda pasta: jus.scraper("stm", sleep_time=0).baixar_inteiros_teores(
        cjsg, pasta.parent / "destino", retomada=pasta
    )


def _acordao_por_processo(sigla: str, cenario: str, cnj: str, julgamento: str) -> Callable[[Any], Chamada]:
    """O acórdão pela movimentação do processo, com as rotas gravadas de ``registrar_rota_acordao``."""

    def registrar(_mocker) -> Chamada:
        raspador = jus.scraper(sigla, sleep_time=0)
        registrar_rota_acordao(sigla, cenario, raspador.BASE_URL, raspador.CPOSG_PATH)
        tabela = pd.DataFrame({"processo": [cnj], "data_julgamento": [julgamento]})
        return lambda pasta: raspador.baixar_acordaos_por_processo(
            tabela, pasta.parent / "baixados", retomada=pasta
        )

    return registrar


def acordao_do_cjsg(sigla: str) -> Callable[[Any], Chamada]:
    """O acórdão pelo ``cd_acordao`` do cjsg (``cjsg/getArquivo.do``): um pedido por linha."""

    def registrar(_mocker) -> Chamada:
        raspador = jus.scraper(sigla, sleep_time=0)
        responses.add(
            responses.GET, f"{raspador.BASE_URL}cjsg/getArquivo.do", body=PDF_FALSO, content_type="application/pdf"
        )
        tabela = pd.DataFrame({"cd_acordao": ["1001", "1002"], "cd_foro": ["0", "0"]})
        return lambda pasta: raspador.baixar_acordaos(tabela, pasta.parent / "baixados", retomada=pasta)

    return registrar


def _sentenca(registrar_portal: Callable[[], None], sigla: str, linha: dict[str, Any]) -> Callable[[Any], Chamada]:
    """A sentença do cjpg (``cjpg/obterArquivo.do``, a pasta e o ``getPDF.do``), de uma linha."""

    def registrar(_mocker) -> Chamada:
        registrar_portal()
        raspador = jus.scraper(sigla, sleep_time=0)
        tabela = pd.DataFrame([linha])
        return lambda pasta: raspador.baixar_sentencas(tabela, pasta.parent / "baixados", retomada=pasta)

    return registrar


def _tse_inteiros_teores(_mocker) -> Chamada:
    pdf = load_sample_bytes("tse", "inteiro_teor/pdf_puro.bin")
    for codigo in ("2972172", "3522031"):
        responses.add(responses.GET, f"{INTEIRO_TEOR_URL}/{codigo}", body=pdf, content_type="application/pdf")
    return lambda pasta: jus.scraper("tse", sleep_time=0).baixar_inteiros_teores(
        [2972172, 3522031], diretorio=pasta / "pdfs", retomada=pasta / "retomada"
    )


def _stf_baixar_pecas(_mocker) -> Chamada:
    stf_pecas.registrar_peca("1")
    pecas = pd.DataFrame({"url_peca": [stf_pecas.url_da_peca("1")]})
    # O destino fica fora da pasta: o PDF já gravado não pede nada, e a pasta é que tem de dispensar o pedido.
    return lambda pasta: jus.scraper("stf", sleep_time=0).baixar_pecas(
        pecas, pasta.parent / "destino", retomada=pasta
    )


#: Os downloads em lote (``juscraper.utils.lote.baixar_em_lote``), pela chave ``(sigla, método)``.
DOWNLOADS_EM_LOTE: dict[tuple[str, str], Callable[[Any], Chamada]] = {
    ("stf", "baixar_pecas"): _stf_baixar_pecas,
    ("stm", "baixar_inteiros_teores"): _stm_baixar_inteiros_teores,
    ("tjac", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjac", "dois_acordaos", TJAC_PROCESSO, "13/04/2026"
    ),
    ("tjal", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjal", "apelacao", TJAL_PROCESSO, TJAL_JULGAMENTO
    ),
    ("tjam", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjam", "apelacao", TJAM_PROCESSO, TJAM_JULGAMENTO
    ),
    ("tjsp", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjsp", "modal_incidentes", tjsp_acordao.CNJ, "21/09/2026"
    ),
    ("tjce", "baixar_acordaos"): acordao_do_cjsg("tjce"),
    ("tjsp", "baixar_acordaos"): acordao_do_cjsg("tjsp"),
    ("tjms", "baixar_sentencas"): _sentenca(
        tjms_cjpg.registrar_sentenca,
        "tjms",
        {
            "cd_processo": tjms_cjpg.CD_PROCESSO, "cd_foro": tjms_cjpg.CD_FORO,
            "nm_alias": tjms_cjpg.NM_ALIAS, "cd_documento": tjms_cjpg.CD_DOCUMENTO,
        },
    ),
    ("tjsp", "baixar_sentencas"): _sentenca(
        tjsp_sentenca.registrar_sentenca,
        "tjsp",
        {
            "cd_processo": tjsp_sentenca.CD_PROCESSO, "cd_foro": tjsp_sentenca.CD_FORO,
            "nm_alias": None, "cd_documento": tjsp_sentenca.CD_DOCUMENTO,
        },
    ),
    ("tse", "baixar_inteiros_teores"): _tse_inteiros_teores,
}
