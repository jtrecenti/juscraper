"""Capture cjsg/cjpg samples for TJES.

Run from repo root::

    python -m tests.fixtures.capture.tjes              # todos os cenários
    python -m tests.fixtures.capture.tjes monocratica  # só o do core pje2g_mono
    python -m tests.fixtures.capture.tjes turma_recursal  # só o de números curtos do core turma_recursal_legado
    python -m tests.fixtures.capture.tjes nomes        # só os de nomes com espaço nas pontas
"""
import json
import logging
import sys

import requests

from juscraper.courts.tjes.download import BASE_URL, _build_params
from juscraper.courts.tjes.parse import CJPG_CORE
from juscraper.courts.tjes.schemas import InputCJPGTJES, InputCJSGTJES

from ._pseudonimizar import lote_pseudonimizado
from ._util import dump, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)


# Os samples de nomes só leem as colunas de nome: os textos longos vão cortados.
_TRUNCAR = dict.fromkeys(
    (
        "ementa",
        "ementa_html",
        "acordao",
        "acordao_html",
        "conteudo_decisao_html",
        "conteudo_decisao_rtf",
        "conteudo_decisao_completa_html",
        "conteudo_dispositivo_decisao_html",
        "conteudo_dispositivo_decisao_rtf",
    ),
    300,
)


def _baixar(session: requests.Session, inp: InputCJSGTJES | InputCJPGTJES, pagina: int) -> bytes:
    """O corpo da página ``pagina`` da busca ``inp``."""
    core = inp.core if isinstance(inp, InputCJSGTJES) else CJPG_CORE
    response = session.get(f"{BASE_URL}/search", params=_build_params(inp, pagina, core), timeout=30)
    response.raise_for_status()
    return response.content


def _capture(
    session: requests.Session, dest, inp: InputCJSGTJES | InputCJPGTJES, pagina: int, filename: str
) -> None:
    dump(dest / filename, _baixar(session, inp, pagina))
    logger.info("[tjes] wrote %s/%s", dest.name, filename)


def _capture_com_textos_cortados(session: requests.Session, inp: InputCJSGTJES, filename: str) -> None:
    """Grava a página 1 em ``cjsg/`` com os textos longos cortados (``_TRUNCAR``)."""
    dados = json.loads(_baixar(session, inp, 1))
    for documento in dados["docs"]:
        truncar_campos(documento, _TRUNCAR)
    dump(samples_dir_for("tjes", "cjsg") / filename, json.dumps(dados, ensure_ascii=False).encode("utf-8"))
    logger.info("[tjes] wrote cjsg/%s", filename)


def _capture_monocratica(session: requests.Session) -> None:
    inp = InputCJSGTJES(pesquisa="dano moral", core="pje2g_mono")
    _capture(session, samples_dir_for("tjes", "cjsg"), inp, 1, "results_pje2g_mono_page_01.json")


def _capture_nomes_com_espaco(session: requests.Session) -> None:
    """Nomes guardados com espaço nas pontas no índice (20/12/2026).

    No ``legado``, a "TERCEIRA CÂMARA CÍVEL " tem o espaço no fim em toda
    decisão. No ``pje2g``, a classe "INCIDENTE DE SUSPEIÇÃO CÍVEL" tem 28
    decisões, 12 com um espaço no começo: as 30 da página trazem as duas grafias.
    """
    legado = InputCJSGTJES(
        pesquisa="dano moral", core="legado", orgao_julgador="TERCEIRA CÂMARA CÍVEL", tamanho_pagina=5
    )
    # "VITÓRIA" é a comarca de origem; o "da Vitoria" do nome da parte sai trocado.
    with lote_pseudonimizado(ignorar=("VITORIA",)):
        _capture_com_textos_cortados(session, legado, "results_legado_orgao_com_espaco.json")
    pje2g = InputCJSGTJES(pesquisa="", classe="INCIDENTE DE SUSPEIÇÃO CÍVEL", tamanho_pagina=30)
    _capture_com_textos_cortados(session, pje2g, "results_pje2g_classe_com_espaco.json")


def _capture_turma_recursal(session: requests.Session) -> None:
    # O portal manda ``num_processo`` sem os zeros à esquerda, e na ordem decrescente
    # os números curtos vêm primeiro. Em 18/12/2026, a página 5 trazia números de 16 e
    # 17 dígitos, um deles com o dígito verificador errado na fonte.
    inp = InputCJSGTJES(pesquisa="recurso", core="turma_recursal_legado", ordenacao="num_processo desc")
    # "Habitacional" é da COHAB (Companhia Habitacional do Espírito Santo) e de um
    # conjunto habitacional, que o extrator toma por nome de pessoa.
    with lote_pseudonimizado(ignorar=("Habitacional",)):
        _capture(session, samples_dir_for("tjes", "cjsg"), inp, 5, "results_turma_recursal_numeros_curtos.json")


def main() -> None:
    """Capture cjsg and cjpg JSON samples for TJES."""
    argumentos = sys.argv[1:]
    cenarios = {
        "monocratica": _capture_monocratica,
        "nomes": _capture_nomes_com_espaco,
        "turma_recursal": _capture_turma_recursal,
    }
    if len(argumentos) > 1 or (argumentos and argumentos[0] not in cenarios):
        sys.exit(f"uso: python -m tests.fixtures.capture.tjes [{'|'.join(cenarios)}], não {' '.join(argumentos)!r}")
    session = sessao_de_captura()
    if argumentos:
        cenarios[argumentos[0]](session)
        return

    cjsg_dest = samples_dir_for("tjes", "cjsg")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="dano moral"), 1, "results_normal_page_01.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="dano moral"), 2, "results_normal_page_02.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="mandado de seguranca"), 1, "single_page.json")
    _capture(session, cjsg_dest, InputCJSGTJES(pesquisa="juscraper_probe_zero_hits_xyzqwe"), 1, "no_results.json")
    _capture_monocratica(session)
    _capture_nomes_com_espaco(session)
    _capture_turma_recursal(session)

    cjpg_dest = samples_dir_for("tjes", "cjpg")
    _capture(session, cjpg_dest, InputCJPGTJES(pesquisa="obrigacao de fazer"), 1, "results_normal_page_01.json")
    _capture(session, cjpg_dest, InputCJPGTJES(pesquisa="juscraper_probe_zero_hits_xyzqwe"), 1, "no_results.json")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
