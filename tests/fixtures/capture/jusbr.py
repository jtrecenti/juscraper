"""Capture cpopg + documents samples for the JusBR aggregator.

Run from repo root::

    JUSBR_JWT=<token-do-pdpj> python -m tests.fixtures.capture.jusbr

Optional env vars (defaults entre parenteses):

- ``JUSBR_CNJ_1`` — CNJ real para o cenario typical (obrigatorio).
- ``JUSBR_CNJ_2`` — segundo CNJ real para o cenario ``list[str]`` (obrigatorio).

Nao ha cenario "sem resultado": a API V2 responde ``HTTP 404`` para CNJ
inexistente, e esse caminho e coberto por testes com ``status=404``.

**Saneamento** pos-captura, antes de gravar os arquivos:

1. Todo CNJ real (com ou sem mascara) e substituido por um CNJ neutro
   coordenado com os contratos (``00000000000000000000`` no cenario typical
   e ``11111111111111111111`` no cenario list[str]). As constantes
   ``NEUTRAL_CNJ_*`` aqui batem com as do contrato em
   ``tests/jusbr/test_cpopg_contract.py``.
2. Campos textuais longos (``ementa``, ``descricao``, ``decisao``, ...) sao
   truncados em 80 chars + ``"..."``, e o texto dos documentos, em 2.000 e
   8.000 chars.
3. Os campos de contato e de documento (``email``, ``telefone``, ``endereco``,
   ``cpf``, ``nomeMae``, o ``numero`` de ``tipo`` CPF/CNPJ...) viram
   ``"REDACTED"`` (o número, ``0``). Os nomes ficam; CPF, OAB e e-mail no texto
   saem no ``dump``.

Os samples gravados sao usados pelos contratos em ``tests/jusbr/`` via
``responses``. O script **nao roda no pytest** — e ferramenta de manutencao.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from juscraper.aggregators.jusbr.client import JusbrScraper
from juscraper.common.cnj import clean_cnj
from juscraper.core.download import tem_cabecalho_pdf

from ._util import dump, gravacao_conjunta, samples_dir_for

logger = logging.getLogger(__name__)

# Coordenado com tests/jusbr/test_cpopg_contract.py — qualquer mudanca aqui
# tem que bater com os contratos (e vice-versa).
NEUTRAL_CNJ_1_DIGITS = "00000000000000000000"
NEUTRAL_CNJ_2_DIGITS = "11111111111111111111"

# Campos textuais a truncar (preserva shape, descarta conteudo do processo).
_TRUNCATE_KEYS = {
    "textocompleto",
    "ementa",
    "decisao",
    "fundamentacao",
    "descricao",
    "texto",
    "html",
    "conteudo",
}
_TRUNCATE_LEN = 80
# Campos de contato e de documento da parte, que saem do sample (em minúsculas).
_CAMPOS_PESSOAIS = frozenset({
    "email", "telefone", "celular", "endereco", "logradouro", "bairro", "cep", "complemento", "rg", "passaporte",
    "login", "cpf", "nomemae", "nomepai", "nomegenitora", "nomegenitor", "filiacao", "datanascimento", "oab",
    "numerooab", "inscricaooab",
})


def _neutralizar(obj: Any, replacements: dict[str, str]) -> Any:
    """Troca os CNJs reais pelos neutros, trunca os campos textuais longos e tira os pessoais, em todo o JSON."""
    if isinstance(obj, dict):
        documento = str(obj.get("tipo", "")).upper() in {"CPF", "CNPJ"}
        return {
            k: _redigir_campo(k.lower(), _truncar(k.lower(), _neutralizar(v, replacements)), documento=documento)
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_neutralizar(item, replacements) for item in obj]
    if isinstance(obj, str):
        return _trocar_cnjs(obj, replacements)
    return obj


def _redigir_campo(chave: str, valor: Any, *, documento: bool) -> Any:
    """``"REDACTED"`` (ou ``0``, no número) no lugar do campo pessoal e do ``numero`` do CPF/CNPJ."""
    if not (chave in _CAMPOS_PESSOAIS or (documento and chave == "numero")) or valor in (None, "") or valor is False:
        return valor
    return 0 if isinstance(valor, (int, float)) and not isinstance(valor, bool) else "REDACTED"


def _truncar(chave: str, valor: Any) -> Any:
    if chave in _TRUNCATE_KEYS and isinstance(valor, str) and len(valor) > _TRUNCATE_LEN:
        return valor[:_TRUNCATE_LEN] + "..."
    return valor


def _trocar_cnjs(texto: str, replacements: dict[str, str]) -> str:
    for real, neutral in replacements.items():
        texto = texto.replace(real, neutral)
    return texto


def _looks_binary(raw: bytes) -> bool:
    """Heuristica: PDF/imagem/zip (nao-sanitizavel como texto) tem assinatura ou NUL."""
    return tem_cabecalho_pdf(raw) or b"\x00" in raw[:2048]


def _build_replacements(real_cnj: str, neutral_digits: str) -> dict[str, str]:
    """CNJ pode aparecer com ou sem pontuacao; cobre ambos."""
    real_digits = clean_cnj(real_cnj)
    return {real_cnj: _format_neutral(neutral_digits), real_digits: neutral_digits}


def _format_neutral(digits: str) -> str:
    """Volta para o formato canonico NNNNNNN-DD.AAAA.J.TR.OOOO."""
    if len(digits) != 20:
        return digits
    return f"{digits[:7]}-{digits[7:9]}.{digits[9:13]}.{digits[13:14]}.{digits[14:16]}.{digits[16:]}"


def _save_json(path: Path, data: Any) -> None:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    dump(path, payload)


def _capture_cpopg_pair(
    scraper: JusbrScraper,
    *,
    real_cnj: str,
) -> tuple[dict, dict | None, str | None]:
    """Hit list+details endpoints raw (bypassa o parser para preservar shape)."""
    cnj_clean = clean_cnj(real_cnj)
    list_url = f"{scraper.BASE_API_URL_V2}?numeroProcesso={cnj_clean}"
    list_resp = scraper.session.get(list_url, timeout=30)
    list_resp.raise_for_status()
    list_data = list_resp.json()

    content = list_data.get("content") or []
    if not content:
        return list_data, None, None

    numero_oficial = content[0]["numeroProcesso"]
    details_url = f"{scraper.BASE_API_URL_V2}{numero_oficial}"
    details_resp = scraper.session.get(details_url, timeout=30)
    details_resp.raise_for_status()
    details_data = details_resp.json()
    return list_data, details_data, numero_oficial


def _replace_numero_processo_in_list(list_data: dict, neutral_digits: str) -> dict:
    """Garante que ``content[*].numeroProcesso`` use o CNJ neutro.

    Necessario porque o contrato extrai ``numero_oficial`` desse campo para
    montar o mock da URL de detalhes.
    """
    content = list_data.get("content") or []
    for item in content:
        if isinstance(item, dict):
            item["numeroProcesso"] = neutral_digits
    return list_data


def _replace_numero_processo_in_details(details_data: Any, neutral_digits: str) -> Any:
    if isinstance(details_data, list):
        return [_replace_numero_processo_in_details(d, neutral_digits) for d in details_data]
    if isinstance(details_data, dict) and "numeroProcesso" in details_data:
        details_data["numeroProcesso"] = neutral_digits
    return details_data


def _capture_document_payloads(
    scraper: JusbrScraper,
    *,
    details_data: Any,
    cnj_clean: str,
) -> tuple[bytes | None, bytes | None]:
    """Pega o primeiro documento com texto+binario nos detalhes."""
    doc_meta = _first_document_with_both_hrefs(details_data)
    if not doc_meta:
        return None, None

    href_texto = doc_meta["hrefTexto"]
    href_binario = doc_meta["hrefBinario"]
    uuid_texto = href_texto.split("/documentos/")[1].split("/")[0]
    uuid_binario = href_binario.split("/documentos/")[1].split("/")[0]

    text_url = (
        f"{scraper.BASE_API_URL_V1_DOCS.rstrip('/')}/{cnj_clean}/documentos/{uuid_texto}/texto"
        f"?numeroProcesso={cnj_clean}&idDocumento={uuid_texto}"
    )
    binary_url = (
        f"{scraper.BASE_API_URL_V2.rstrip('/')}/{cnj_clean}/documentos/{uuid_binario}/binario"
    )

    text_resp = scraper.session.get(text_url, timeout=30)
    text_resp.raise_for_status()

    binary_resp = scraper.session.get(binary_url, timeout=30)
    binary_resp.raise_for_status()
    return text_resp.content, binary_resp.content


def _first_document_with_both_hrefs(details_data: Any) -> dict | None:
    details_dict = details_data[0] if isinstance(details_data, list) and details_data else details_data
    if not isinstance(details_dict, dict):
        return None
    for path in (
        ("dadosBasicos", "documentos"),
        ("documentos",),
        ("tramitacaoAtual", "documentos"),
    ):
        cur: Any = details_dict
        for key in path:
            if not isinstance(cur, dict) or key not in cur:
                cur = None
                break
            cur = cur[key]
        if not isinstance(cur, list):
            continue
        for doc in cur:
            if isinstance(doc, dict) and doc.get("hrefTexto") and doc.get("hrefBinario"):
                return doc
    return None


def _texto_do_documento(raw: bytes, replacements: dict[str, str], *, max_len: int = 2000) -> bytes:
    """Texto/HTML do documento com o CNJ neutro, truncado em ``max_len`` chars."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1", errors="replace")
    text = _trocar_cnjs(text, replacements)
    if len(text) > max_len:
        text = text[:max_len] + "\n[...truncated by capture script...]"
    return text.encode("utf-8")


def _gravar_documentos(
    docs_dest: Path, text_blob: bytes | None, binary_blob: bytes | None, replacements: dict[str, str]
) -> None:
    """Grava o texto e o binario do documento, se o binario for texto/HTML."""
    if text_blob is None or binary_blob is None:
        logger.warning("[jusbr] nao encontrou documento com ambos hrefs; pulando documents/")
    elif _looks_binary(binary_blob):
        # O CNJ e o CPF so saem de texto/HTML: escolha um documento HTML (ex.: acordao/despacho .html).
        logger.warning(
            "[jusbr] binario do documento parece PDF/opaco — nao da para "
            "tirar o CNJ e o CPF. Pulando documents/. Escolha um CNJ cujo primeiro "
            "documento seja HTML."
        )
    else:
        texto = _texto_do_documento(text_blob, replacements)
        binario = _texto_do_documento(binary_blob, replacements, max_len=8000)
        dump(docs_dest / "text_typical.txt", texto)
        dump(docs_dest / "binary_typical.bin", binario)
        logger.info("[jusbr] wrote documents/text_typical.txt + binary_typical.bin")


def main() -> None:
    jwt_token = os.environ.get("JUSBR_JWT")
    if not jwt_token:
        raise SystemExit(
            "JUSBR_JWT env var e obrigatoria — exporte um JWT valido do PDPJ "
            "(devtools do navegador logado em portaldeservicos.pdpj.jus.br)."
        )

    cnj_1 = os.environ.get("JUSBR_CNJ_1")
    cnj_2 = os.environ.get("JUSBR_CNJ_2")

    if not cnj_1 or not cnj_2:
        raise SystemExit(
            "JUSBR_CNJ_1 e JUSBR_CNJ_2 sao obrigatorios — exporte 2 CNJs reais "
            "que existam no PDPJ. Eles serao sanitizados antes de virar sample."
        )

    scraper = JusbrScraper(sleep_time=0.5)
    scraper.auth(jwt_token)

    cpopg_dest = samples_dir_for("jusbr", "cpopg")
    docs_dest = samples_dir_for("jusbr", "documents")

    # --- Cenario: typical_single (lista + detalhes) ---
    logger.info("[jusbr] capturing typical_single para %r...", cnj_1)
    list_data, details_data, _ = _capture_cpopg_pair(scraper, real_cnj=cnj_1)
    if not details_data:
        raise SystemExit(f"JUSBR_CNJ_1={cnj_1!r} nao retornou processo no PDPJ.")

    # Captura documentos ANTES de sanitizar — usa URLs reais.
    cnj_1_clean = clean_cnj(cnj_1)
    text_blob, binary_blob = _capture_document_payloads(
        scraper, details_data=details_data, cnj_clean=cnj_1_clean
    )
    repl_1 = _build_replacements(cnj_1, NEUTRAL_CNJ_1_DIGITS)
    list_data = _replace_numero_processo_in_list(_neutralizar(list_data, repl_1), NEUTRAL_CNJ_1_DIGITS)
    details_data = _replace_numero_processo_in_details(_neutralizar(details_data, repl_1), NEUTRAL_CNJ_1_DIGITS)
    with gravacao_conjunta():
        _save_json(cpopg_dest / "typical_single.json", list_data)
        _save_json(cpopg_dest / "typical_single_details.json", details_data)
        _gravar_documentos(docs_dest, text_blob, binary_blob, repl_1)
    logger.info("[jusbr] wrote cpopg/typical_single.json + typical_single_details.json")

    # --- Cenario: list_two ---
    logger.info("[jusbr] capturing list_two para %r + %r...", cnj_1, cnj_2)
    list1, det1, _ = _capture_cpopg_pair(scraper, real_cnj=cnj_1)
    list2, det2, _ = _capture_cpopg_pair(scraper, real_cnj=cnj_2)
    if not det1 or not det2:
        raise SystemExit("Algum dos CNJs do list_two nao retornou processo.")

    repl_2 = _build_replacements(cnj_2, NEUTRAL_CNJ_2_DIGITS)
    with gravacao_conjunta():
        for nome, lista, detalhes, repl, neutro in (
            ("first", list1, det1, repl_1, NEUTRAL_CNJ_1_DIGITS),
            ("second", list2, det2, repl_2, NEUTRAL_CNJ_2_DIGITS),
        ):
            _save_json(
                cpopg_dest / f"list_two_{nome}.json",
                _replace_numero_processo_in_list(_neutralizar(lista, repl), neutro),
            )
            _save_json(
                cpopg_dest / f"list_two_{nome}_details.json",
                _replace_numero_processo_in_details(_neutralizar(detalhes, repl), neutro),
            )
    logger.info("[jusbr] wrote cpopg/list_two_*.json (4 arquivos)")

    logger.info("[jusbr] ALL samples written under %s", cpopg_dest.parent)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
    sys.exit(0)
