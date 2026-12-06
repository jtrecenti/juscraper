"""Captura os samples do cjsg do STM e os das sessões e pautas do eproc de 2º grau.

Da raiz do repositório, de um IP que o WAF do portal aceite (em 16/11/2026
ele recusou um IP de datacenter fora do Brasil e aceitou um IP residencial
brasileiro)::

    python -m tests.fixtures.capture.stm                      # todos os cenários
    python -m tests.fixtures.capture.stm avancada_datas.html  # só os arquivos pedidos

Grava as respostas cruas em ``tests/stm/samples/cjsg/``, ``sessoes/`` e
``pautas/``. ``waf_rejected.html`` não sai daqui: é a página que o WAF
devolve a um IP recusado. O eproc de 2º grau não fica atrás do WAF.
"""
import logging
import sys
import time
from typing import Any

import juscraper as jus
from juscraper.courts.stm.download import BASE_URL, build_cjsg_params, conferir_bloqueio
from juscraper.courts.stm.listar_sessoes_parse import EPROC_URL
from juscraper.courts.stm.sessoes_download import ACAO_PAUTA, ACAO_SESSOES, build_pauta_data, build_sessoes_data

from ._util import dump, samples_dir_for

# Cada cenário: arquivo de destino, termo pesquisado, página e os demais
# argumentos de ``build_cjsg_params``.
CENARIOS: list[tuple[str, str, int, dict[str, Any]]] = [
    ("results_normal_page_01.html", '"corrupção ativa"', 1, {}),
    ("results_normal_page_02.html", '"corrupção ativa"', 2, {}),
    ("results_normal_page_03.html", '"corrupção ativa"', 3, {}),
    ("single_page.html", "0000088-44.2014.7.07.0007", 1, {"buscar_em": "numero"}),
    ("no_results.html", "juscraper_probe_zero_hits_xyzqwe", 1, {}),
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


# Sessão de julgamento com 38 processos pautados, a maior da coleta de 05/12/2026.
_SESSAO_GRANDE = "721758561837668016358601900343"

# Cenários do eproc de 2º grau: pasta e arquivo de destino, ação e formulário.
CENARIOS_EPROC: list[tuple[str, str, str, dict[str, Any]]] = [
    # Sem filtro de data: as 304 sessões de 06/12/2026, em 4 páginas de 100.
    ("sessoes", "todas_pagina_01.json", ACAO_SESSOES, build_sessoes_data(1, None, None)),
    ("sessoes", "todas_pagina_04.json", ACAO_SESSOES, build_sessoes_data(4, None, None)),
    ("sessoes", "primeiro_trimestre_2024.json", ACAO_SESSOES, build_sessoes_data(1, "01/01/2024", "31/03/2024")),
    ("sessoes", "sem_sessoes.json", ACAO_SESSOES, build_sessoes_data(1, "01/01/2010", "31/12/2010")),
    # O erro do eproc: HTTP 200 com XML no lugar do JSON.
    ("sessoes", "erro_data.xml", ACAO_SESSOES, build_sessoes_data(1, "99/99/2024", None)),
    ("pautas", "pauta_38_processos.json", ACAO_PAUTA, build_pauta_data(_SESSAO_GRANDE, 0)),
    ("pautas", "sessao_desconhecida.json", ACAO_PAUTA, build_pauta_data("9" * 30, 0)),
]


def _arquivos() -> set[str]:
    return {cenario[0] for cenario in CENARIOS} | {cenario[1] for cenario in CENARIOS_EPROC}


def main() -> None:
    """Captura os samples do STM com a sessão do raspador."""
    pedidos = set(sys.argv[1:])
    if desconhecidos := pedidos - _arquivos():
        raise SystemExit(f"Cenário desconhecido: {sorted(desconhecidos)}")
    cenarios = [cenario for cenario in CENARIOS if not pedidos or cenario[0] in pedidos]
    dest = samples_dir_for("stm", "cjsg")
    session = jus.scraper("stm").session
    for i, (arquivo, pesquisa, pagina, filtros) in enumerate(cenarios):
        if i:
            time.sleep(3)
        resposta = session.get(BASE_URL, params=build_cjsg_params(pesquisa, pagina, **filtros), timeout=60)
        resposta.raise_for_status()
        conferir_bloqueio(resposta)
        dump(dest / arquivo, resposta.content)
    for pasta, arquivo, acao, dados in CENARIOS_EPROC:
        if pedidos and arquivo not in pedidos:
            continue
        time.sleep(1)
        resposta = session.post(
            EPROC_URL, params={"acao": acao}, data=dados, headers={"X-Requested-With": "XMLHttpRequest"}, timeout=60
        )
        resposta.raise_for_status()
        dump(samples_dir_for("stm", pasta) / arquivo, resposta.content)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
