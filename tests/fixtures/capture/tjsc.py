"""Capture cjsg samples for TJSC.

Run from repo root::

    python -m tests.fixtures.capture.tjsc

Saves raw HTML responses (eproc) under ``tests/tjsc/samples/cjsg/``.
TJSC is dual-URL: page 1 hits ``listar_resultados``; page 2+ hit
``ajax_paginar_resultado``. The script exercises both. The full texts that
``baixar_acordao`` saves go to ``documento_*.html``, one per route plus the two
pages the portal serves instead of a document::

    python -m tests.fixtures.capture.tjsc --documentos
"""
import logging
import re
import sys
import time
from typing import Any

import requests

from juscraper.courts.tjsc.acordao import url_do_documento
from juscraper.courts.tjsc.download import build_cjsg_form_body, cjsg_url_for_page
from juscraper.courts.tjsc.schemas import InputCJSGTJSC

from ._pseudonimizar import hash_do_nome, lote_pseudonimizado
from ._util import dump, samples_dir_for, sessao_de_captura

logger = logging.getLogger(__name__)


def _capture(
    session: requests.Session, dest, pesquisa: str, pagina_1based: int, filename: str, **filtros: Any,
) -> None:
    body = build_cjsg_form_body(InputCJSGTJSC(pesquisa=pesquisa, **filtros), page=pagina_1based)
    url = cjsg_url_for_page(pagina_1based)
    response = session.post(url, data=body, timeout=60, allow_redirects=False)
    response.raise_for_status()
    if 300 <= response.status_code < 400:
        raise RuntimeError(f"[tjsc] busca redirecionada para {response.headers.get('Location')!r}")
    # eproc serves latin-1 pages — persist raw bytes so tests can load via
    # ``load_sample_bytes`` and the parser decodes with its own encoding rule.
    dump(dest / filename, response.content)
    logger.info("[tjsc] wrote %s (page=%s, url=%s)", filename, pagina_1based, url.split('@')[-1])


def main() -> None:
    """Capture cjsg HTML samples for TJSC."""
    dest = samples_dir_for("tjsc", "cjsg")
    session = sessao_de_captura()

    _capture(session, dest, "dano moral", 1, "results_normal_page_01.html")
    _capture(session, dest, "dano moral", 2, "results_normal_page_02.html")
    _capture(session, dest, "plano saude paciente doenca rara", 1, "single_page.html")
    # Página 2 (AJAX) de uma busca de uma página só, 27/11/2026: traz o total da
    # busca, e o download descarta a página pela contagem.
    _capture(session, dest, "plano saude paciente doenca rara", 2, "pagina_alem_do_total.html")
    _capture(session, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.html")
    # Classe com sigla de duas palavras (``HC TR - Habeas Corpus Criminal TR``), 16/11/2026. Na ementa, as visitantes
    # do apenado vêm sem papel, e só uma o extrator acha: a outra vai pelo hash do nome (24/12/2026). "Andreia" e
    # "Garcia" são também de relatoras do filtro da página, que ficam.
    with lote_pseudonimizado(
        ignorar=("Andreia", "Garcia"),
        partes_hash=("ba917df9e9d30491e88e4cc821d6e6ba875b0d51393f8f5e7cbe7a8c2de3eefd",),
    ):
        _capture(session, dest, "habeas corpus", 1, "classe_sigla_com_espaco.html")
    _capture(
        session, dest, "direito", 1, "filtro_data_julgamento.html",
        data_julgamento_inicio="10/03/2025", data_julgamento_fim="13/03/2025",
    )
    # Registro sem link de processo: o número vem só como texto (#495). O
    # único conhecido tem julgamento em 09/07/2027 na fonte; a busca por
    # processo=0000.14.36.787202-3 não o encontra (15/11/2026).
    _capture(
        session, dest, "", 1, "processo_sem_link.html",
        data_julgamento_inicio="09/07/2027", data_julgamento_fim="09/07/2027",
    )
    # Número com o sufixo ``/SC`` no link, em vez de ``/TJSC`` (16/11/2026):
    # a página traz números antigos com os dois sufixos.
    _capture(
        session, dest, "habeas corpus", 1, "processo_sufixo_sc.html",
        data_julgamento_inicio="12/12/2006", data_julgamento_fim="19/12/2006",
    )
    capturar_dia_sem_julgamento(session, dest)
    capturar_documentos(session, dest)


#: Uma monocrática do eproc entre duas empresas, sem ementa: só aparece na busca pelo inteiro teor.
PROCESSO_DA_MONOCRATICA = "5123856-62.2026.8.24.0000"
#: Os inteiros teores gravados: arquivo -> ``id_jurisprudencia`` (24/12/2026).
DOCUMENTOS = {
    # A primeira decisão de ``results_normal_page_01.html``, na rota do eproc.
    "documento_acordao.html": "311794489839833339396464485527",
    # A decisão de ``monocratica.html``.
    "documento_monocratica.html": "321798110580592465240111303526",
    # Uma monocrática de 2010, na rota dos sistemas anteriores.
    "documento_antigo.html": "3594930",
    # A página "Conteúdo Indisponível", de um termo de audiência que a busca lista.
    "documento_indisponivel.html": "311798105457126340845625267833",
    # A página de erro, que é a resposta ao id que o portal não conhece.
    "documento_erro.html": "1",
}

_OAB_ANTIGA = re.compile(rb"\([0-9]{3,6}/SC\)")
_ADVOGADO_ANTIGO = re.compile(rb"Drs?a?s?\.\s+([^(<:]+?)\s*\([0-9]{3,6}/SC\)")


def capturar_documentos(session: requests.Session, dest) -> None:
    """Grava a busca de uma monocrática e os inteiros teores de :data:`DOCUMENTOS`, sem corte."""
    _capture(
        session, dest, "agravo", 1, "monocratica.html", buscar_em="inteiro_teor",
        processo=PROCESSO_DA_MONOCRATICA, tipo_documento="Decisões Monocráticas do Tribunal de Justiça",
    )
    for filename, id_jurisprudencia in DOCUMENTOS.items():
        time.sleep(1)
        response = session.get(url_do_documento(id_jurisprudencia), timeout=60)
        response.raise_for_status()
        # O extrator não lê o advogado do documento antigo ("Dra. Fulana (12345/SC)").
        advogados = [nome.decode("latin-1") for nome in _ADVOGADO_ANTIGO.findall(response.content)]
        with lote_pseudonimizado(representantes_hash=[hash_do_nome(nome) for nome in advogados]):
            dump(dest / filename, _OAB_ANTIGA.sub(b"(00000/SC)", response.content))
        logger.info("[tjsc] wrote %s (bytes=%s)", filename, len(response.content))


def capturar_dia_sem_julgamento(session: requests.Session, dest) -> None:
    """Grava ``dia_1900_sem_julgamento.html``: a página 1 do julgamento em 01/01/1900, sem termo.

    É como o portal grava o julgamento que falta (29 decisões de turmas
    recursais em 20/12/2026, de processos de 2009 a 2013).
    """
    _capture(
        session, dest, "", 1, "dia_1900_sem_julgamento.html",
        data_julgamento_inicio="01/01/1900", data_julgamento_fim="01/01/1900",
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if "--documentos" in sys.argv[1:]:
        capturar_documentos(sessao_de_captura(), samples_dir_for("tjsc", "cjsg"))
    else:
        main()
