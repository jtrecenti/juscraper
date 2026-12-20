"""Capture cjsg samples for TJRN.

Run from repo root::

    python -m tests.fixtures.capture.tjrn

Saves raw JSON responses (Elasticsearch) under
``tests/tjrn/samples/cjsg/``. Truncates long ``inteiro_teor`` blobs
on each hit; the contract parser only reads ementa/metadados and the
full documento stays behind a separate endpoint.
"""
import json
import logging

import requests

from juscraper.courts.tjrn.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjrn.schemas import InputCJSGTJRN

from ._util import dump, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)

# Heavy fields on each hit: truncate to keep samples small while preserving
# structure. The parser in ``courts/tjrn/parse.py`` consumes ``ementa`` (via
# ``inteiro_teor``) but we don't need multi-KB HTML blobs for contract tests.
_HIT_TRUNCATE = {"inteiro_teor": 500}


def _minify(raw: bytes) -> bytes:
    data = json.loads(raw)
    for hit in data.get("hits", {}).get("hits", []) or []:
        src = hit.get("_source", {}) or {}
        truncar_campos(src, _HIT_TRUNCATE)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _capture(
    session: requests.Session, dest, pesquisa: str, pagina: int, filename: str, **filtros,
) -> None:
    payload = build_cjsg_payload(InputCJSGTJRN(pesquisa=pesquisa, **filtros), page=pagina)
    response = session.post(BASE_URL, json=payload, timeout=30)
    response.raise_for_status()
    dump(dest / filename, _minify(response.content))
    logger.info("[tjrn] wrote %s", filename)


def main() -> None:
    """Capture cjsg JSON samples for TJRN."""
    dest = samples_dir_for("tjrn", "cjsg")
    session = sessao_de_captura()

    _capture(session, dest, "dano moral", 1, "results_normal_page_01.json")
    _capture(session, dest, "dano moral", 2, "results_normal_page_02.json")
    _capture(session, dest, "mandado de seguranca", 1, "single_page.json")
    _capture(session, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json")
    # Um sample por valor do filtro ``decisoes``. So os acordaos tem ementa, e
    # ``pesquisa`` busca na ementa: monocraticas e sentencas vem sem termo,
    # recortadas por periodo de julgamento.
    periodo = {"data_julgamento_inicio": "01-11-2026", "data_julgamento_fim": "20-11-2026"}
    _capture(session, dest, "dano moral", 1, "decisoes_acordao.json", decisoes="Acórdão")
    _capture(session, dest, "", 1, "decisoes_decisao.json", decisoes="Decisão", **periodo)
    _capture(session, dest, "", 1, "decisoes_sentenca.json", decisoes="Sentença", **periodo)
    # Um sample por valor do filtro ``jurisdicoes``: "TJ" traz camaras e pleno do
    # Tribunal de Justica; "TR", Turmas Recursais e Turma de Uniformizacao.
    _capture(session, dest, "dano moral", 1, "jurisdicoes_tj.json", jurisdicoes="TJ")
    _capture(session, dest, "dano moral", 1, "jurisdicoes_tr.json", jurisdicoes="TR")
    # ``sistema="SAJ"`` traz so processos do SAJ (a maioria das buscas e do PJe).
    _capture(session, dest, "dano moral", 1, "sistema_saj.json", sistema="SAJ")
    # ``grau="1"`` traz so decisoes de 1o grau, que nao tem ementa: vai sem termo.
    _capture(session, dest, "", 1, "grau_1.json", grau="1", **periodo)
    # ``buscar_em="inteiro_teor"``: o termo vai no campo ``inteiro_teor`` do
    # payload, que monocraticas e sentencas tem (ao contrario da ementa).
    _capture(
        session, dest, "dano moral", 1, "inteiro_teor_sentenca.json",
        buscar_em="inteiro_teor", decisoes="Sentença",
    )
    capturar_dia_sem_data(session, dest)


def capturar_dia_sem_data(session: requests.Session, dest) -> None:
    """Grava ``dia_1899_sem_data.json``: a página 1 do dia 30/12/1899, sem termo.

    É como o índice grava a data que falta nas decisões do SAJ: as três datas
    (``dt_assinatura_teor``, ``dt_assinatura_ementa`` e ``dt_publicacao``) em
    1899-12-30 (388 decisões em 20/12/2026). O filtro vai em ``DD-MM-AAAA``,
    como o raspador o manda.
    """
    dia = {"data_julgamento_inicio": "30-12-1899", "data_julgamento_fim": "30-12-1899"}
    _capture(session, dest, "", 1, "dia_1899_sem_data.json", **dia)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
