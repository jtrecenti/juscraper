"""Scraper for the Tribunal de Justiça do Amazonas (TJAM)."""
from dataclasses import replace
from datetime import date

from ...common.lacunas import LacunaDaBusca
from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.base import EsajSearchScraper
from .._esaj.cposg import EsajCposgScraper
from .._esaj.outro_sistema import CONFERIR_A_TROCA, OutroSistema


class TJAMScraper(EsajCposgScraper, EsajAcordaoScraper):
    """Raspador do Tribunal de Justiça do Amazonas, na plataforma eSAJ.

    Oferece o ``cjsg``, o ``cpopg`` (com os documentos públicos das
    movimentações por ``download_pecas``; ver :mod:`juscraper.courts._esaj.cpopg`),
    o ``cposg`` (:mod:`juscraper.courts._esaj.cposg`) e o PDF do acórdão pela movimentação do processo
    (``baixar_acordaos_por_processo``). A consulta de 2º grau fica em
    ``cposgcr/``: ``cposg/open.do`` responde 503 e ``cposg5/open.do`` leva ao
    login do portal. A rota direta do ``cd_acordao`` do cjsg pede reCAPTCHA,
    com ou sem ``casChecked`` (sonda de 2026-12-15); ver
    :mod:`juscraper.courts._esaj.acordao`.

    O tribunal passou ao Projudi, e só o eSAJ é consultado aqui: o processo que
    nasceu no Projudi sai ``nao_encontrado``, e o que foi levado para lá vem
    numa cópia parada no dia da mudança, com
    :class:`~juscraper.courts._esaj.exceptions.ProcessoEmOutroSistemaWarning`.
    """

    BASE_URL = "https://consultasaj.tjam.jus.br/"
    TRIBUNAL_NAME = "TJAM"
    CPOSG_PATH = "cposgcr/"
    OUTRO_SISTEMA = OutroSistema("Projudi", "Processo transferido para o PROJUDI")
    LACUNAS_CJSG = (
        LacunaDaBusca(
            inicio=date(2024, 9, 1),
            fim=None,
            medida_em=date(2026, 12, 29),
            texto="a busca só tinha as decisões do eSAJ, e o tribunal passou ao Projudi: os acórdãos caíam de "
            "11.131 em agosto de 2024 para 4.927 em setembro e 2.669 em outubro; eram 241 em todo o ano de 2025 e "
            "nenhum em 2026",
            conferir=CONFERIR_A_TROCA,
        ),
    )
    # O cjsg do TJAM serve 10 decisões por página, nas abas de acórdãos e de monocráticas (medido em 28/11/2026).
    CJSG_RESULTADOS_POR_PAGINA = 10
    ESCOPO_CJSG = replace(EsajSearchScraper.ESCOPO_CJSG, por_pagina=str(CJSG_RESULTADOS_POR_PAGINA))
