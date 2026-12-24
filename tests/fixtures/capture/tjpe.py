"""Capture cjsg samples for TJPE (+Jurisprudência, API JSON).

Run from repo root::

    python -m tests.fixtures.capture.tjpe              # todos os cenários
    python -m tests.fixtures.capture.tjpe monocraticas # só os cenários citados

Grava em ``tests/tjpe/samples/cjsg/`` cada resposta de
``/api/v1/jurisprudencias`` como ``{"cabecalhos": {"X-Total-Count": ...},
"corpo": [...]}``: a contagem vem no cabeçalho, e o sample guarda os dois. Os
textos longos (``textoAcordao``, ``textoDecisao``, ``textoEmenta``) são
cortados em 1500 caracteres; o parser só os copia. As listas do formulário
(relatores, classes e assuntos) vão inteiras, como a API as dá.

Cenários:

- **normal** — "dano moral", acórdãos e monocráticas, julgados de 01 a
  10/03/2016: 130 acórdãos dos dois meios (18/12/2026), em duas páginas.
  Files: ``results_normal_page_01.json``, ``results_normal_page_02.json``.
- **monocraticas** — "dano moral", monocráticas, julgadas de 01 a 10/03/2025:
  5 decisões (18/12/2026). File: ``monocraticas.json``.
- **no_results** — termo sem resultado. File: ``no_results.json``.
- **catalogos** — as listas do formulário. Files: ``relatores.json``,
  ``classes.json``, ``assuntos.json``.
"""
from __future__ import annotations

import json
import logging
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import requests

from juscraper.courts.tjpe.download import (
    ASSUNTOS_URL,
    CLASSES_URL,
    RELATORES_URL,
    SEARCH_URL,
    build_cjsg_params,
)
from juscraper.courts.tjpe.schemas import InputCJSGTJPE

from ._pseudonimizar import lote_pseudonimizado
from ._util import dump, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)

_TEXTOS = {"textoAcordao": 1500, "textoDecisao": 1500, "textoEmenta": 1500}
_PAUSA = 2.0


def _gravar(dest: Path, nome: str, dados: object) -> None:
    dump(dest / nome, json.dumps(dados, ensure_ascii=False, indent=1).encode("utf-8"))
    logger.info("[tjpe] wrote %s", nome)


def _busca(session: requests.Session, dest: Path, nome: str, filtros: dict[str, Any], pagina: int = 1) -> None:
    """Grava a página ``pagina`` da busca; quem chama abre o :func:`lote_pseudonimizado` em volta."""
    params = build_cjsg_params(InputCJSGTJPE(**filtros), pagina=pagina)
    resposta = session.get(SEARCH_URL, params=params, timeout=60)
    resposta.raise_for_status()
    corpo = resposta.json()
    for item in corpo:
        truncar_campos(item, _TEXTOS)
    _gravar(dest, nome, {"cabecalhos": {"X-Total-Count": resposta.headers["X-Total-Count"]}, "corpo": corpo})
    time.sleep(_PAUSA)


def capture_normal(session: requests.Session, dest: Path) -> None:
    """Duas páginas de "dano moral" (acórdãos e monocráticas), de 01 a 10/03/2016."""
    filtros = {
        "pesquisa": "dano moral",
        "tipo_decisao": "todos",
        "data_julgamento_inicio": "2016-03-01",
        "data_julgamento_fim": "2016-03-10",
    }
    # Na página 1 (18/12/2026): "Augusto" é também do juiz Felippe Augusto
    # Gemir Guimarães, que fica; "MOVEL", "NORMA" e "Técnicos" são da Oi Móvel,
    # de "normas" e de uma escola. A apelada do rótulo com erro ("AGRADO:"), a
    # defensora citada sem rótulo e o apelado citado só pelo prenome na ementa
    # o extrator não acha: vão pelo hash do nome.
    with lote_pseudonimizado(
        ignorar=("Augusto", "MOVEL", "NORMA", "Técnicos"),
        partes_hash=(
            "6e08c5cc8583d2a4edb7ea3447cca7b9e50a6beb9f41e5d793dd97ada6e43410",
            "869baff357e0ef4d8149944500d2bb0bf28a13f14d7c951d1de8715c009c714d",
            "bd5d484427eab2ad005858e44d641d5878fb57daae8b7944549875b830734734",
        ),
    ):
        _busca(session, dest, "results_normal_page_01.json", filtros, 1)
    # Na página 2: "AYMORE" é da Aymoré CFI; "SEGUNDA", de "Segunda Turma". O advogado do rótulo
    # pontilhado ("Advogado......:") o extrator não acha.
    with lote_pseudonimizado(
        ignorar=("AYMORE", "SEGUNDA"),
        representantes_hash=("66cf5160d5991fdb9a34a21dd6e211b5537ec8b9b7ad1504035a4eedb6c83c8e",),
    ):
        _busca(session, dest, "results_normal_page_02.json", filtros, 2)


def capture_monocraticas(session: requests.Session, dest: Path) -> None:
    """As monocráticas de "dano moral" julgadas de 01 a 10/03/2025."""
    # "PERNAMBUCO" é do estado, que fica, e também de uma razão social trocada.
    filtros = {
        "pesquisa": "dano moral",
        "tipo_decisao": "monocraticas",
        "data_julgamento_inicio": "2025-03-01",
        "data_julgamento_fim": "2025-03-10",
    }
    with lote_pseudonimizado(ignorar=("PERNAMBUCO",)):
        _busca(session, dest, "monocraticas.json", filtros)


def capture_no_results(session: requests.Session, dest: Path) -> None:
    """Busca sem resultado."""
    with lote_pseudonimizado():
        _busca(session, dest, "no_results.json", {"pesquisa": "juscraper_probe_zero_hits_xyzqwe"})


def capture_catalogos(session: requests.Session, dest: Path) -> None:
    """As listas de relatores, classes e assuntos do formulário."""
    catalogos = (("relatores.json", RELATORES_URL), ("classes.json", CLASSES_URL), ("assuntos.json", ASSUNTOS_URL))
    for nome, url in catalogos:
        resposta = session.get(url, timeout=60)
        resposta.raise_for_status()
        _gravar(dest, nome, resposta.json())
        time.sleep(_PAUSA)


CENARIOS: dict[str, Callable[[requests.Session, Path], None]] = {
    "normal": capture_normal,
    "monocraticas": capture_monocraticas,
    "no_results": capture_no_results,
    "catalogos": capture_catalogos,
}


def main(argv: list[str] | None = None) -> None:
    """Captura os cenários pedidos (todos sem argumento)."""
    nomes = argv if argv else list(CENARIOS)
    desconhecidos = sorted(set(nomes) - set(CENARIOS))
    if desconhecidos:
        raise SystemExit(f"Cenários desconhecidos: {desconhecidos}. Válidos: {sorted(CENARIOS)}")
    dest = samples_dir_for("tjpe", "cjsg")
    session = sessao_de_captura()
    for nome in nomes:
        CENARIOS[nome](session, dest)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main(sys.argv[1:])
