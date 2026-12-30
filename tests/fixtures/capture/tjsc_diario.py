"""Captura os samples do Diário da Justiça do TJSC, com cinco pedidos pelo caminho do raspador.

Da raiz do repositório::

    python -m tests.fixtures.capture.tjsc_diario

Grava em ``tests/tjsc/samples/listar_diario/`` as respostas da busca, sem os trechos destacados e sem a contagem por
edição, que o raspador não lê, e com o texto de cada página do diário encurtado.
"""
import json
import logging
import time
from typing import Any

from juscraper.courts.tjsc.diario import BUSCA_URL, build_diario_params
from juscraper.courts.tjsc.schemas import InputListarDiarioTJSC

from ._util import dump, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)

_TURMAS: dict[str, Any] = {
    "edicao": 3074, "caderno": "Caderno Jurisdicional das Turmas de Recursos e de Uniformização",
}
#: Arquivo -> (filtros, página da busca).
BUSCAS: dict[str, tuple[dict[str, Any], int]] = {
    "results_normal_page_01.json": (_TURMAS, 1),
    "results_normal_page_02.json": (_TURMAS, 2),
    # Além do fim, o portal manda o total e a lista vazia.
    "pagina_alem_do_total.json": (_TURMAS, 3),
    # Uma edição antiga, com a data à meia-noite.
    "single_page.json": ({"pesquisa": '"tribunal pleno" expediente', "edicao": 21}, 1),
    "no_results.json": ({"pesquisa": "juscraperxyzqwe"}, 1),
}


def main() -> None:
    """Captura as buscas de :data:`BUSCAS`."""
    destino = samples_dir_for("tjsc", "listar_diario")
    sessao = sessao_de_captura()
    for arquivo, (filtros, pagina) in BUSCAS.items():
        inp = InputListarDiarioTJSC(**filtros)
        resposta = sessao.get(BUSCA_URL, params=build_diario_params(inp, pagina), timeout=60)
        resposta.raise_for_status()
        dados = resposta.json()
        dados.pop("highlights", None)
        dados["facetas"].pop("edicao_facet", None)
        for resultado in dados["resultados"]:
            truncar_campos(resultado["documento"], {"integra": 600})
        dump(destino / arquivo, json.dumps(dados, ensure_ascii=False, indent=1).encode())
        logger.info("[tjsc] %s: %s de %s", arquivo, len(dados["resultados"]), dados["cabecalhoResposta"])
        time.sleep(1)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
