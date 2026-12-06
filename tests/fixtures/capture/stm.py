"""Captura os samples do cjsg e dos modais do STM.

Da raiz do repositório, de um IP que o WAF do portal aceite (em 16/11/2026
ele recusou um IP de datacenter fora do Brasil e aceitou um IP residencial
brasileiro)::

    python -m tests.fixtures.capture.stm                      # todos os cenários
    python -m tests.fixtures.capture.stm avancada_datas.html  # só os arquivos pedidos

Grava as respostas cruas em ``tests/stm/samples/cjsg/`` e, as de
``modal_jurisprudencia.php``, em ``tests/stm/samples/modais/``.
``waf_rejected.html`` não sai daqui: é a página que o WAF devolve a um IP
recusado.
"""
import logging
import sys
import time
from typing import Any

import juscraper as jus
from juscraper.courts.stm.download import BASE_URL, build_cjsg_params, conferir_bloqueio
from juscraper.courts.stm.modais import MODAL_URL, build_modal_params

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
    # Acórdão cujo painel só tem o botão de indexação (coleta de 05/12/2026).
    ("modais_so_indexacao.html", "0000151-51.2015.7.00.0000", 1, {"buscar_em": "numero"}),
]

# Modais: arquivo de destino, ``id_documento`` e tipo. Os três primeiros são
# do acórdão de ``single_page.html``; os demais vêm da coleta de 05/12/2026.
MODAIS: list[tuple[str, str, str]] = [
    ("referencia_legislativa.html", "fde435a51e657229ddd7f670b2a704e3", "referencia_legislativa"),
    ("notas.html", "fde435a51e657229ddd7f670b2a704e3", "notas"),
    ("thesaurus.html", "fde435a51e657229ddd7f670b2a704e3", "thesaurus"),
    # Botão de notas no painel, modal só com tabulações (7000782-21.2025.7.00.0000).
    ("notas_vazio.html", "00a29c68e4e2bb49470a658c15b12c02", "notas"),
    # Acórdão sem o botão de notas: o portal responde sem corpo.
    ("notas_ausente.html", "0005e6ecf99453537a4916ce814ccadd", "notas"),
    # Aspas do windows-1252 como controles C1 (7000193-34.2022.7.00.0000).
    ("referencia_legislativa_c1.html", "0194b2f138c49034dbff62434598e666", "referencia_legislativa"),
]


def main() -> None:
    """Captura os samples do cjsg do STM com a sessão do raspador."""
    pedidos = set(sys.argv[1:])
    if desconhecidos := pedidos - {cenario[0] for cenario in [*CENARIOS, *MODAIS]}:
        raise SystemExit(f"Cenário desconhecido: {sorted(desconhecidos)}")
    pedidos_http = [
        (samples_dir_for("stm", "cjsg") / arquivo, BASE_URL, build_cjsg_params(pesquisa, pagina, **filtros))
        for arquivo, pesquisa, pagina, filtros in CENARIOS
        if not pedidos or arquivo in pedidos
    ] + [
        (samples_dir_for("stm", "modais") / arquivo, MODAL_URL, build_modal_params(id_documento, tipo))
        for arquivo, id_documento, tipo in MODAIS
        if not pedidos or arquivo in pedidos
    ]
    session = jus.scraper("stm").session
    for i, (destino, url, params) in enumerate(pedidos_http):
        if i:
            time.sleep(3)
        resposta = session.get(url, params=params, timeout=60)
        resposta.raise_for_status()
        conferir_bloqueio(resposta)
        dump(destino, resposta.content)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
