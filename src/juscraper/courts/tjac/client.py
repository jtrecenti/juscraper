"""Scraper for the Tribunal de Justiça do Acre (TJAC)."""
from datetime import date

from ...common.lacunas import LacunaDaBusca
from .._esaj.acordao import EsajAcordaoScraper
from .._esaj.cposg import EsajCposgScraper
from .._esaj.outro_sistema import CONFERIR_A_TROCA, OutroSistema


class TJACScraper(EsajCposgScraper, EsajAcordaoScraper):
    """Raspador do Tribunal de Justiça do Acre, na plataforma eSAJ.

    Oferece o ``cjsg``, o ``cpopg`` (com os documentos públicos das
    movimentações por ``download_pecas``; ver :mod:`juscraper.courts._esaj.cpopg`),
    o ``cposg`` (:mod:`juscraper.courts._esaj.cposg`) e o PDF do acórdão pela movimentação do processo
    (``baixar_acordaos_por_processo``). A rota direta do ``cd_acordao`` do cjsg
    pede reCAPTCHA no TJAC (sonda de 2026-11-28); ver
    :mod:`juscraper.courts._esaj.acordao`.

    O tribunal está passando ao eproc, e só o eSAJ é consultado aqui: o
    processo do eproc sai ``nao_encontrado``.
    """

    BASE_URL = "https://esaj.tjac.jus.br/"
    TRIBUNAL_NAME = "TJAC"
    CPOSG_PATH = "cposg5/"
    # Sem a frase da mudança: nenhuma cópia parada foi vista na sondagem de 27/12/2026.
    OUTRO_SISTEMA = OutroSistema("eproc")
    LACUNAS_CJSG = (
        LacunaDaBusca(
            inicio=date(2026, 4, 1),
            fim=None,
            medida_em=date(2026, 12, 29),
            texto="a busca só tinha as decisões do eSAJ, e o tribunal passava ao eproc: faltavam 94 de 97 acórdãos da "
            "1ª Turma Recursal de novembro de 2026. O eproc aparece nas turmas recursais em abril de 2026 e nas "
            "câmaras cíveis em junho; em outubro, era metade das publicações de acórdão. O total da busca quase não "
            "mostrava a falta",
            data="publicacao",
            conferir=CONFERIR_A_TROCA,
        ),
    )
    TIPOS_DOCUMENTO_ACORDAO = frozenset({"Acórdão", "Embargos de Declaração"})
