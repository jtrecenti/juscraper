"""Capture cjsg samples for TJRS.

Run from repo root::

    python -m tests.fixtures.capture.tjrs

Post-processes each captured sample to drop bulk UI metadata
(``facet_counts``, ``highlighting``, ...) and truncates Base64 document
blobs (``documento_text`` / ``documento_text_aspas``). The parser only
reads ``response.docs``, so the trimmed payload preserves contract
coverage while keeping each sample under ~100 KB. The full text is
covered by ``inteiro_teor_completo_*``, which keep ``documento_text`` whole.

``python -m tests.fixtures.capture.tjrs origens`` grava só ``turmas_recursais.json``
e ``tribunal_de_alcada.json`` (:data:`_ORIGENS`).

As listas de opções do formulário vão para ``lista_*.json``::

    python -m tests.fixtures.capture.tjrs --listas
"""
import json
import logging
import sys
import time
from typing import Any
from urllib.parse import urlencode

import requests

from juscraper.courts.tjrs.download import BASE_URL, LISTAS, build_cjsg_inner_payload
from juscraper.courts.tjrs.parse import TJRSBuscaError, exigir_resultados
from juscraper.courts.tjrs.schemas import InputCJSGTJRS

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

# Top-level keys the parser ignores; safe to drop from saved samples.
_TOPLEVEL_DROP = {"facet_counts", "highlighting", "url", "query", "facets", "pages", "filtro", "hlq"}

# Per-doc fields: truncate heavy Base64 blobs; drop *_aspas duplicates.
_DOC_TRUNCATE = {
    "documento_text": 200,
    "documento_text_aspas": 0,
    "ementa_completa_aspas": 0,
    "ementa_referencia_aspas": 0,
}


def _truncate(val, max_len: int):
    if val is None or max_len == 0:
        return None
    if isinstance(val, list):
        return [_truncate(v, max_len) for v in val]
    if isinstance(val, str) and len(val) > max_len:
        return val[:max_len] + "..."
    return val


def _json(dados: dict) -> bytes:
    return json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _minificar(raw: bytes, *, cortar_texto: bool = True) -> dict:
    data: dict = json.loads(raw)
    for key in _TOPLEVEL_DROP:
        data.pop(key, None)
    for doc in data.get("response", {}).get("docs", []) or []:
        for field, max_len in _DOC_TRUNCATE.items():
            if field not in doc or (max_len and not cortar_texto):
                continue
            if max_len == 0:
                doc.pop(field)
            else:
                doc[field] = _truncate(doc[field], max_len)
    return data


def _fetch(
    session: requests.Session, pesquisa: str, pagina: int, numero_processo: str = "", **filtros: Any
) -> bytes:
    payload = build_cjsg_inner_payload(InputCJSGTJRS(pesquisa=pesquisa, **filtros), pagina)
    # O formulário filtra pelo número do processo; o ``cjsg`` não expõe o filtro.
    payload["filtroNumeroProcesso"] = numero_processo
    data = {
        "action": "consultas_solr_ajax",
        "metodo": "buscar_resultados",
        "parametros": urlencode(payload, doseq=True),
    }
    response = session.post(BASE_URL, data=data, timeout=30)
    response.raise_for_status()
    return response.content


def _capture(
    session: requests.Session, dest, pesquisa: str, pagina: int, filename: str, **filtros: Any
) -> None:
    dump(dest / filename, _json(_minificar(_fetch(session, pesquisa, pagina, **filtros))))
    logger.info("[tjrs] wrote %s", filename)


def capturar_listas(session: requests.Session, dest) -> None:
    """Grava ``lista_<metodo>_<id_tribunal>.json``, as listas do formulário que levam o nome ao código."""
    for metodo, id_tribunal in dict.fromkeys(pedido for pedidos in LISTAS.values() for pedido in pedidos):
        data = {"action": "consultas_solr_ajax", "metodo": metodo, "id_tribunal": id_tribunal}
        response = session.post(BASE_URL, data=data, timeout=30)
        response.raise_for_status()
        dump(dest / f"lista_{metodo}_{id_tribunal}.json", _json(response.json()))
        time.sleep(1)


def main() -> None:
    """Capture cjsg JSON samples for TJRS."""
    dest = samples_dir_for("tjrs", "cjsg")
    session = requests.Session()

    _capture(session, dest, "dano moral", 1, "results_normal_page_01.json")
    _capture(session, dest, "dano moral", 2, "results_normal_page_02.json")
    _capture(session, dest, "mandado de seguranca", 1, "single_page.json")
    _capture(session, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json")
    # Acórdãos em que o redator não é o relator: ``relator_redator`` vem com os dois nomes.
    _capture(session, dest, "redator para o acórdão vencido o relator", 1, "relator_redator_multi.json")
    capturar_textos_inteiros(session, dest)
    capturar_origens(session, dest)
    capture_erro_solr(session)
    capturar_listas(session, dest)


# Uma decisão por sistema e tipo, pelo número do processo e pelo ``cod_ementa``. Escolhidas à mão em 24/12/2026, entre
# as decisões sem segredo de justiça em que as partes são empresas ou entes públicos.
_TEXTOS_INTEIROS: dict[str, tuple[str, str]] = {
    "acordao_eproc": ("50092940520198210021", "12303456"),
    "monocratica_eproc": ("54074736620268217000", "12342703"),
    "monocratica_themis": ("70068814219", "6712491"),
}


def capturar_textos_inteiros(session: requests.Session, dest) -> None:
    """Grava ``inteiro_teor_completo_<tipo>.json``: uma decisão por arquivo, com ``documento_text`` sem corte.

    ``numFound`` fica como veio, com todas as decisões do processo: pode ser maior que 1.
    """
    for nome, (numero, cod_ementa) in _TEXTOS_INTEIROS.items():
        dados = _minificar(_fetch(session, "", 1, numero_processo=numero), cortar_texto=False)
        docs = [doc for doc in dados["response"]["docs"] if str(doc["cod_ementa"]) == cod_ementa]
        if len(docs) != 1:
            raise RuntimeError(f"[tjrs] {nome}: {len(docs)} decisões com cod_ementa={cod_ementa}; esperava 1")
        dados["response"]["docs"] = docs
        caminho = dest / f"inteiro_teor_completo_{nome}.json"
        dump(caminho, _json(dados))
        logger.info("[tjrs] wrote %s", caminho.name)


#: As origens que "dano moral" não traz na primeira página, e a busca que as traz. Medido em "dano", em 26/12/2026: o
#: Recurso Inominado (``classe=460``) é das Turmas Recursais em 269.416 de 270.265 decisões, mas a página 1 só trazia as
#: da Terceira Vice-Presidência, do Tribunal de Justiça, e por isso a busca é a de 2016; das 1.819 julgadas em 1997,
#: 984 são do Tribunal de Alçada, e a página 1 mistura as dele com as do Tribunal de Justiça.
_ORIGENS: dict[str, dict[str, Any]] = {
    "turmas_recursais": {
        "classe": 460, "data_julgamento_inicio": "01/01/2016", "data_julgamento_fim": "31/12/2016",
    },
    "tribunal_de_alcada": {"data_julgamento_inicio": "01/01/1997", "data_julgamento_fim": "31/12/1997"},
}


def capturar_origens(session: requests.Session, dest) -> None:
    """Grava ``<origem>.json``, a página 1 da busca de cada item de :data:`_ORIGENS`."""
    for nome, filtros in _ORIGENS.items():
        time.sleep(2)
        _capture(session, dest, "dano", 1, f"{nome}.json", **filtros)


def capture_erro_solr(session: requests.Session) -> None:
    """Grava ``erro_solr.json``, a recusa do Solr a aspas sem fechar.

    O portal devolve HTTP 200 com ``{"error": ...}`` no lugar de ``response``;
    o corpo, pequeno, é salvo como veio. Se o Solr aceitar a consulta, avisa e
    o sample gravado fica como está.

    Raises:
        requests.HTTPError: Status de erro (4xx ou 5xx).
        ValueError: O corpo não é JSON; nada é gravado.
    """
    content = _fetch(session, '"dano moral', 1)
    try:
        exigir_resultados(json.loads(content))
    except TJRSBuscaError:
        dump(samples_dir_for("tjrs", "cjsg") / "erro_solr.json", content)
        logger.info("[tjrs] wrote erro_solr.json")
        return
    logger.warning("[tjrs] o Solr aceitou a busca com aspas sem fechar; erro_solr.json fica como está")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if "--listas" in sys.argv[1:]:
        capturar_listas(requests.Session(), samples_dir_for("tjrs", "cjsg"))
    elif sys.argv[1:] == ["origens"]:
        capturar_origens(requests.Session(), samples_dir_for("tjrs", "cjsg"))
    else:
        main()
