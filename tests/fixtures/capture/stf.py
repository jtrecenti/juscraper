"""Capture listar_decisoes/contar_decisoes samples for STF.

Run from repo root::

    python -m tests.fixtures.capture.stf

Desde novembro de 2026 o portal responde sem o desafio do AWS WAF; o extra
``waf`` (Playwright) so e usado se o desafio voltar.
Os samples sao saneados para caber no repositorio: ``decisao_texto``,
``ementa_texto`` e ``partes_lista_texto`` truncados em 300 caracteres e o bloco
``highlight`` de cada hit removido.

``collection/limites.json`` e a resposta a consulta de limites da coleta
integral (``bounds_payload``, sem hits): o servidor falso de
``tests/stf/_collection_helpers.py`` a usa como molde do envelope.

``listar_decisoes/recusa_limite_por_consulta.json`` e o corpo do HTTP 403 com
que a API recusa mais de 250 documentos por pagina (``detail``), gravado como
veio. O pedido vai pela sessao do scraper, e nao por ``_buscar``, porque o erro
da recusa nao guarda a resposta, e o corpo cru e o que se grava.
"""
import json
import logging
import time

from juscraper.core.exceptions import BuscaRecusadaError
from juscraper.courts.stf._coleta import bounds_payload
from juscraper.courts.stf.client import STFScraper, _levantar_limite_da_api
from juscraper.courts.stf.download import BASE_URL
from tests.stf._collection_helpers import payload_esperado

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

_CAMPOS_LONGOS = ("decisao_texto", "ementa_texto", "partes_lista_texto")


def _sanear(resposta: dict) -> dict:
    for hit in resposta["result"]["hits"]["hits"]:
        hit.pop("highlight", None)
        for campo in _CAMPOS_LONGOS:
            valor = hit["_source"].get(campo)
            if isinstance(valor, str):
                hit["_source"][campo] = valor[:300]
    return resposta


def _capture(stf: STFScraper, endpoint: str, filename: str, payload: dict | None = None, **payload_kwargs) -> None:
    time.sleep(stf.sleep_time)
    payload = payload_esperado(**payload_kwargs) if payload is None else payload
    resposta = _sanear(stf._buscar(payload))  # noqa: SLF001 - a resposta crua da API, sem o parser  # pylint: disable=protected-access
    dest = samples_dir_for("stf", endpoint)
    dump(dest / filename, json.dumps(resposta, ensure_ascii=False, indent=1).encode("utf-8"))
    logger.info("[stf] wrote %s/%s", endpoint, filename)


def _capture_recusa(stf: STFScraper, filename: str, **payload_kwargs) -> None:
    """Grava o corpo da recusa da API, conferido como o raspador o confere."""
    time.sleep(stf.sleep_time)
    resp = stf.session.post(BASE_URL, json=payload_esperado(**payload_kwargs), timeout=60)
    try:
        _levantar_limite_da_api(resp)
    except BuscaRecusadaError:
        dump(samples_dir_for("stf", "listar_decisoes") / filename, resp.content)
        logger.info("[stf] wrote listar_decisoes/%s (HTTP %s)", filename, resp.status_code)
        return
    raise SystemExit(f"[stf] a API não recusou a busca (HTTP {resp.status_code}); {filename} não foi gravado")


def main() -> None:
    """Capture JSON samples for STF."""
    stf = STFScraper()
    _capture(stf, "listar_decisoes", "results_normal_page_01.json",
             pesquisa="pejotização", classe="Rcl", pagina=1, tamanho_pagina=5)
    _capture(stf, "listar_decisoes", "results_normal_page_02.json",
             pesquisa="pejotização", classe="Rcl", pagina=2, tamanho_pagina=5)
    _capture(stf, "listar_decisoes", "single_page.json",
             pesquisa="pejotização", pagina=1, tamanho_pagina=250,
             data_julgamento_inicio="01012020", data_julgamento_fim="31122020")
    _capture(stf, "listar_decisoes", "no_results.json",
             pesquisa="juscraper_probe_zero_hits_xyzqwe", pagina=1, tamanho_pagina=250)
    _capture(stf, "contar_decisoes", "results_normal.json",
             pesquisa="pejotização", classe="Rcl", tamanho_pagina=0)
    _capture(stf, "listar_decisoes", "acordaos.json",
             pesquisa="Rcl 53688", base="acordaos", tamanho_pagina=2)
    _capture(stf, "contar_decisoes", "acordaos_filtered.json",
             pesquisa="pejotização", base="acordaos", classe="Rcl", tamanho_pagina=0)
    _capture(stf, "collection", "limites.json",
             bounds_payload(payload_esperado("pejotização", classe="Rcl", tamanho_pagina=0), "julgamento_data"))
    _capture_recusa(stf, "recusa_limite_por_consulta.json", pesquisa="pejotização", pagina=1, tamanho_pagina=251)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
