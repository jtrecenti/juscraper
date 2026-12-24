"""Capture cjsg samples for TJRS.

Run from repo root::

    python -m tests.fixtures.capture.tjrs

Post-processes each captured sample to drop bulk UI metadata
(``facet_counts``, ``highlighting``, ...) and truncates Base64 document
blobs (``documento_text`` / ``documento_text_aspas``). The parser only
reads ``response.docs``, so the trimmed payload preserves contract
coverage while keeping each sample under ~100 KB. The full text is
covered by ``inteiro_teor_completo_*``, which keep ``documento_text`` whole.
"""
import base64
import json
import logging
from pathlib import Path
from urllib.parse import urlencode

import requests

from juscraper.courts.tjrs.download import BASE_URL, build_cjsg_inner_payload
from juscraper.courts.tjrs.parse import TJRSBuscaError, exigir_resultados
from juscraper.courts.tjrs.schemas import InputCJSGTJRS

from ._pseudonimizar import pseudonimizar_lote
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


def _minify(raw: bytes, *, cortar_texto: bool = True) -> bytes:
    data = json.loads(raw)
    for key in _TOPLEVEL_DROP:
        data.pop(key, None)
    cortes = _DOC_TRUNCATE if cortar_texto else {campo: 0 for campo, corte in _DOC_TRUNCATE.items() if corte == 0}
    for doc in data.get("response", {}).get("docs", []) or []:
        for field, max_len in cortes.items():
            if field not in doc:
                continue
            if max_len == 0:
                doc.pop(field)
            else:
                doc[field] = _truncate(doc[field], max_len)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _fetch(session: requests.Session, pesquisa: str, pagina: int, numero_processo: str = "") -> bytes:
    payload = build_cjsg_inner_payload(InputCJSGTJRS(pesquisa=pesquisa), pagina)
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


def _capture(session: requests.Session, dest, pesquisa: str, pagina: int, filename: str) -> None:
    dump(dest / filename, _minify(_fetch(session, pesquisa, pagina)))
    logger.info("[tjrs] wrote %s", filename)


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
    capture_erro_solr(session)


# ``<fieldSet disabled="disabled">`` em Base64: o começo de ``documento_text`` no eproc.
_BASE64_DO_FIELDSET = "PGZpZWxkU2V0"

# Uma decisão por sistema e tipo, pelo número do processo e pelo ``cod_ementa``. Escolhidas à mão em 24/12/2026, entre
# as decisões sem segredo de justiça em que as partes são empresas ou entes públicos: no eproc, o texto traz também o
# nome dos advogados (no extrato da ata), que o Base64 esconde do ``dump``: ver :func:`pseudonimizar_documento`. Ao
# trocar uma, leia o texto inteiro antes de commitar.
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
        dados = json.loads(_minify(_fetch(session, "", 1, numero_processo=numero), cortar_texto=False))
        docs = [doc for doc in dados["response"]["docs"] if str(doc["cod_ementa"]) == cod_ementa]
        if len(docs) != 1:
            raise RuntimeError(f"[tjrs] {nome}: {len(docs)} decisões com cod_ementa={cod_ementa}; esperava 1")
        dados["response"]["docs"] = docs
        caminho = dest / f"inteiro_teor_completo_{nome}.json"
        dump(caminho, pseudonimizar_documento(caminho, dados))
        logger.info("[tjrs] wrote %s", caminho.name)


def pseudonimizar_documento(caminho: Path, dados: dict) -> bytes:
    """O sample de uma decisão, com o HTML em Base64 de ``documento_text`` pseudonimizado junto com o JSON.

    O ``dump`` não lê o Base64 do eproc: o HTML vai decodificado, no mesmo lote do JSON, para a troca dar aos nomes
    os mesmos fictícios nos dois, e volta ao Base64 em ISO-8859-1, como o portal o manda, com o mesmo fim de linha.
    O texto puro do Themis fica no JSON, que o ``dump`` lê.

    Raises:
        RuntimeError: Como em :func:`~tests.fixtures.capture._pseudonimizar.pseudonimizar_lote`.
    """
    doc = dados["response"]["docs"][0]
    documento = doc["documento_text"]
    texto = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if not documento.startswith(_BASE64_DO_FIELDSET):
        return texto
    html = caminho.with_suffix(".html")  # mesma família do JSON (jurisprudência); não é gravado
    lote = pseudonimizar_lote({caminho: texto, html: base64.b64decode("".join(documento.split()))})
    pronto = json.loads(lote[caminho])
    fim_de_linha = documento[len(documento.rstrip()):]
    pronto["response"]["docs"][0]["documento_text"] = base64.b64encode(lote[html]).decode("ascii") + fim_de_linha
    return json.dumps(pronto, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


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
    main()
