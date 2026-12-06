"""Captura os samples do cjsg e da busca de processos do STM.

Da raiz do repositório, de um IP que o WAF do portal aceite (em 16/11/2026
ele recusou um IP de datacenter fora do Brasil e aceitou um IP residencial
brasileiro)::

    python -m tests.fixtures.capture.stm                      # todos os cenários
    python -m tests.fixtures.capture.stm avancada_datas.html  # só os arquivos pedidos

Grava as respostas cruas em ``tests/stm/samples/cjsg/`` e
``tests/stm/samples/processos/``. ``waf_rejected.html`` não sai daqui: é a
página que o WAF devolve a um IP recusado.
"""
import logging
import sys
import time
from typing import Any

import juscraper as jus
from juscraper.courts.stm.download import BASE_URL, build_cjsg_params, conferir_bloqueio
from juscraper.courts.stm.listar_processos_download import build_processos_params

from ._util import dump, samples_dir_for

# Cada cenário: arquivo de destino, termo pesquisado, página e os demais
# argumentos de ``build_cjsg_params``.
CENARIOS: list[tuple[str, str, int, dict[str, Any]]] = [
    ("results_normal_page_01.html", '"corrupção ativa"', 1, {}),
    ("results_normal_page_02.html", '"corrupção ativa"', 2, {}),
    ("results_normal_page_03.html", '"corrupção ativa"', 3, {}),
    ("single_page.html", "0000088-44.2014.7.07.0007", 1, {"buscar_em": "numero"}),
    ("no_results.html", "juscraper_probe_zero_hits_xyzqwe", 1, {}),
    # Ementa com os códigos do windows-1252 como controles C1 (U+0093, U+0094, U+0096).
    ("controles_c1.html", "7000481-16.2021.7.00.0000", 1, {"buscar_em": "numero"}),
    # Pesquisa avançada: intervalo de data de julgamento, sem termo.
    (
        "avancada_datas.html",
        "",
        1,
        {
            "datas": {"data_julgamento_inicio": "2010-01-01", "data_julgamento_fim": "2022-06-08"},
            "relator": "CLAUDIO PORTUGAL DE VIVEIROS",
        },
    ),
]

# Busca de processos: arquivo em ``processos/``, número pesquisado, página e
# os filtros de ``build_processos_params``. O órgão e o meio dos dois
# primeiros somavam 214 processos em 05/12/2026: duas páginas, a primeira cheia.
_AER_FISICO = {"orgao": "1ª AUDITORIA(AER) DA 1ª CJM", "meio": "FÍSICO"}
CENARIOS_PROCESSOS: list[tuple[str, str, int, dict[str, Any]]] = [
    ("processos/results_normal_page_01.html", "", 1, _AER_FISICO),
    ("processos/results_normal_page_02.html", "", 2, _AER_FISICO),
    # Eletrônicos de uma Auditoria (8 processos): assuntos, representantes e o link do eproc.
    ("processos/single_page.html", "", 1, {"orgao": "CARTÓRIO DO JUÍZO DAS GARANTIAS NA AUDITORIA DA 4ª CJM"}),
    # O mesmo número em três classes.
    ("processos/por_numero.html", "0000002-80.2014.7.10.0010", 1, {}),
    # Processo do STM, com relator e revisor.
    ("processos/stm_relator.html", "7000374-06.2020.7.00.0000", 1, {}),
    ("processos/no_results.html", "9999999-99.9999.9.99.9999", 1, {}),
]


def main() -> None:
    """Captura os samples do cjsg e da busca de processos do STM com a sessão do raspador."""
    todos = [
        (arquivo, build_cjsg_params(pesquisa, pagina, **filtros)) for arquivo, pesquisa, pagina, filtros in CENARIOS
    ]
    todos += [
        (arquivo, build_processos_params(pesquisa, pagina, **filtros))
        for arquivo, pesquisa, pagina, filtros in CENARIOS_PROCESSOS
    ]
    pedidos = set(sys.argv[1:])
    if desconhecidos := pedidos - {arquivo for arquivo, _ in todos}:
        raise SystemExit(f"Cenário desconhecido: {sorted(desconhecidos)}")
    cenarios = [(arquivo, params) for arquivo, params in todos if not pedidos or arquivo in pedidos]
    dest = samples_dir_for("stm", "cjsg")
    session = jus.scraper("stm").session
    for i, (arquivo, params) in enumerate(cenarios):
        if i:
            time.sleep(3)
        resposta = session.get(BASE_URL, params=params, timeout=90)
        resposta.raise_for_status()
        conferir_bloqueio(resposta)
        # Os de processos vão para ``samples/processos/``, irmã de ``samples/cjsg/``.
        dump(dest.parent / arquivo if "/" in arquivo else dest / arquivo, resposta.content)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
