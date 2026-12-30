"""Scraper for the Tribunal de Justiça do Ceará (TJCE)."""
from __future__ import annotations

from datetime import date
from importlib import import_module
from typing import TYPE_CHECKING

from ...common.lacunas import LacunaDaBusca
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.cposg import EsajCposgScraper
from .._esaj.outro_sistema import CONFERIR_A_TROCA, OutroSistema

if TYPE_CHECKING:
    import requests

    from ._tls import _TJCETLSAdapter
else:
    def __getattr__(nome: str) -> object:
        """Mantém ``_TJCETLSAdapter`` importável daqui sob demanda."""
        if nome == "_TJCETLSAdapter":
            valor = vars(import_module("juscraper.courts.tjce._tls"))[nome]
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")


class TJCEScraper(EsajCposgScraper, EsajAcordaoCjsgScraper):
    """TJCE usa o eSAJ com adaptador TLS (SECLEVEL=1).

    Oferece o ``cjsg``, o inteiro teor do acórdão, o ``cpopg``
    (:mod:`juscraper.courts._esaj.cpopg`) e o ``cposg``
    (:mod:`juscraper.courts._esaj.cposg`), em ``cposg5/``, sem login e sem
    captcha (sonda de 2026-12-26).

    O inteiro teor do acórdão sai direto do ``cd_acordao`` do cjsg
    (``cjsg/getArquivo.do``), sem login e sem captcha (sonda de 2026-11); ver
    :mod:`juscraper.courts._esaj.acordao_cjsg`.

    O tribunal está passando ao PJe, e só o eSAJ é consultado aqui: o processo
    que nasceu no PJe sai ``nao_encontrado``, e o que foi levado para lá vem
    numa cópia parada no dia da mudança, com
    :class:`~juscraper.courts._esaj.exceptions.ProcessoEmOutroSistemaWarning`.
    """

    BASE_URL = "https://esaj.tjce.jus.br/"
    TRIBUNAL_NAME = "TJCE"
    CPOSG_PATH = "cposg5/"
    OUTRO_SISTEMA = OutroSistema("PJe", "Migração SAJ PJe")
    LACUNAS_CJSG = (
        LacunaDaBusca(
            inicio=date(2024, 1, 1),
            fim=None,
            medida_em=date(2026, 12, 27),
            texto="a busca só tinha as decisões do eSAJ, e o tribunal passou ao PJe: os acórdãos de novembro "
            "eram 5.073 em 2024, 1.762 em 2025 e 227 em 2026, estes quase todos criminais. No DataJud, consultado em "
            "29/12/2026, o PJe recebia 20% dos processos novos do 2º grau em janeiro de 2024, o primeiro mês medido, "
            "e mais da metade em outubro",
            conferir=CONFERIR_A_TROCA,
        ),
    )

    def _configure_session(self, session: requests.Session) -> None:
        adaptador: _TJCETLSAdapter = import_module("juscraper.courts.tjce._tls").adaptador_tls_tjce()
        session.mount("https://", adaptador)
