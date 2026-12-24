"""Capture cjsg samples for TJDFT.

Run from repo root::

    python -m tests.fixtures.capture.tjdft

Corta o ``inteiroTeor`` de cada registro, menos nos ``inteiro_teor_completo_*``,
que :func:`capturar_textos_inteiros` grava com uma decisão cada.
"""
import json
import logging
from pathlib import Path

import requests

from juscraper.courts.tjdft.download import BASE_URL, build_cjsg_payload
from juscraper.courts.tjdft.schemas import InputCJSGTJDFT

from ._util import dump, samples_dir_for, truncar_campos

logger = logging.getLogger(__name__)

# Em 26/11/2026, "direito penal" publicado neste dia trazia 8 acórdãos e 2
# decisões monocráticas na página 1. Já no formato do backend (``%Y-%m-%d``).
DATA_PUBLICACAO_COM_MONOCRATICAS = "2026-11-20"

# O ``inteiroTeor`` de cada registro vai cortado: em 24/12/2026, uma página de 40
# de "dano moral" tinha de 3 mil a 46 mil caracteres por decisão, e uma de
# "contrato administrativo", um acórdão de 717 mil. O texto inteiro fica nos
# ``inteiro_teor_completo_*``.
_CORTE = {"inteiroTeor": 500}

# Uma decisão de cada tipo, pelo número do processo (entre aspas, a busca traz só
# ele) e pelo ``uuid``. Escolhidas à mão em 24/12/2026, entre partes que são entes
# públicos e empresas: o texto só cita magistrados. Ao trocar uma, leia o sample
# inteiro antes de commitar.
_TEXTOS_INTEIROS = {
    "acordao": ("0756598-10.2023.8.07.0016", "8dde9feb-81e2-4d94-bb41-affd65a2ded2"),
    "monocratica": ("0752371-11.2022.8.07.0016", "caea223d-d9bb-43e9-a520-4cbc31e658a5"),
}


def _capture(
    session: requests.Session,
    destino: Path,
    pesquisa: str,
    pagina: int,
    data_publicacao: str | None = None,
) -> None:
    # ``pagina`` é 1-based, como em ``cjsg``; a API conta a partir de 0. As datas
    # vão como o client as entrega, já no formato do backend.
    inp = InputCJSGTJDFT(
        pesquisa=pesquisa, data_publicacao_inicio=data_publicacao, data_publicacao_fim=data_publicacao
    )
    payload = build_cjsg_payload(inp, pagina - 1)
    response = session.post(BASE_URL, json=payload, timeout=30)
    response.raise_for_status()
    dados = response.json()
    for registro in dados.get("registros", []):
        truncar_campos(registro, _CORTE)
    _gravar(destino, dados)


def _gravar(destino: Path, dados: dict) -> None:
    dump(destino, json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    logger.info("[tjdft] wrote %s", destino.name)


def capturar_textos_inteiros(session: requests.Session, dest: Path) -> None:
    """Grava ``inteiro_teor_completo_<tipo>.json``: uma decisão por arquivo, sem cortes.

    ``hits.value`` fica como veio, com todas as decisões que a busca pelo número traz: pode ser maior que 1.
    """
    for nome, (processo, uuid) in _TEXTOS_INTEIROS.items():
        payload = build_cjsg_payload(InputCJSGTJDFT(pesquisa=f'"{processo}"'), 0)
        response = session.post(BASE_URL, json=payload, timeout=30)
        response.raise_for_status()
        dados = response.json()
        registros = [registro for registro in dados["registros"] if registro["uuid"] == uuid]
        if len(registros) != 1:
            raise RuntimeError(f"[tjdft] {nome}: {len(registros)} registros com uuid={uuid}; esperava 1")
        dados["registros"] = registros
        _gravar(dest / f"inteiro_teor_completo_{nome}.json", dados)


def main() -> None:
    """Capture cjsg JSON samples for TJDFT."""
    dest = samples_dir_for("tjdft", "cjsg")
    session = requests.Session()
    session.headers.update({"Content-Type": "application/json"})

    _capture(session, dest / "results_normal_page_01.json", "dano moral", 1)
    _capture(session, dest / "results_normal_page_02.json", "dano moral", 2)
    _capture(session, dest / "single_page.json", "mandado de seguranca", 1)
    _capture(session, dest / "no_results.json", "juscraper_probe_zero_hits_xyzqwe", 1)
    # Busca com 13 acórdãos (2 páginas) para o ``paginas=None``.
    _capture(session, dest / "todas_paginas_page_01.json", "enfiteuse", 1)
    _capture(session, dest / "todas_paginas_page_02.json", "enfiteuse", 2)
    # Página com acórdãos e decisões monocráticas: as monocráticas
    # (``base="decisoes"``) não trazem ``dataJulgamento``.
    _capture(
        session,
        dest / "com_decisoes_monocraticas.json",
        "direito penal",
        1,
        data_publicacao=DATA_PUBLICACAO_COM_MONOCRATICAS,
    )
    capturar_textos_inteiros(session, dest)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
