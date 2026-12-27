"""Raspador do Tribunal Regional Federal da 1ª Região (TRF1).

Consulta pública do PJe do TRF1 (1º e 2º grau) pela API JSON, na família
:mod:`juscraper.courts._pje_api`. O 2º grau fica atrás do Cloudflare, que só
responde a TLS de navegador (medido em 02/12/2026).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, ClassVar

from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda

from ...common.avisos import avisar
from ...core.http import RequestPolicy
from .._pje_api.aplicacao import AplicacaoPJe
from .._pje_api.base import PJeAPIScraper
from .exceptions import ProcessosDeMinasNoTRF6Warning

if TYPE_CHECKING:
    from ...common import cnj as _cnj
    from .._pje_api.schemas import CnjInputPJe
else:
    _cnj = modulo_sob_demanda("juscraper.common.cnj")

#: Raiz da API da consulta pública de 1º grau.
API_URL_1G = "https://pje1g-consultapublica.trf1.jus.br/consultapublica/api"
#: Raiz da API da consulta pública de 2º grau.
API_URL_2G = "https://pje2g-consultapublica.trf1.jus.br/consultapublica/api"

APLICACAO_1G = AplicacaoPJe("TRF1", API_URL_1G)
APLICACAO_2G = AplicacaoPJe("TRF1", API_URL_2G, tls_navegador=True)


class TRF1Scraper(PJeAPIScraper):
    """Raspador do TRF1: consulta pública do PJe (1º e 2º grau).

    Só o ``cposg`` exige o extra ``juscraper[tls]``.

    Perfis HTTP ajustáveis com ``politica=``: ``"api"`` (busca e detalhe,
    timeout de leitura de 60 s) e ``"documento"`` (PDF das peças, timeout de
    leitura de 120 s), sem nova tentativa em timeout ou erro de conexão.

    Os processos da Justiça Federal de Minas (``4.01.38xx``) passaram ao TRF6 em 2022: aqui, faltam ou
    aparecem parados naquele ano, e as consultas avisam (:class:`ProcessosDeMinasNoTRF6Warning`).
    """

    TRIBUNAL_NAME: str = APLICACAO_1G.tribunal
    APLICACAO_1G: ClassVar[AplicacaoPJe] = APLICACAO_1G
    APLICACAO_2G: ClassVar[AplicacaoPJe] = APLICACAO_2G
    if TYPE_CHECKING:
        INPUT_CPOPG: type[CnjInputPJe]
        INPUT_CPOSG: type[CnjInputPJe]
    else:
        INPUT_CPOPG = atributo_sob_demanda("juscraper.courts.trf1.schemas:InputCpopgTRF1")
        INPUT_CPOSG = atributo_sob_demanda("juscraper.courts.trf1.schemas:InputCposgTRF1")
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "api": RequestPolicy(timeout=(10.0, 60.0), expect_json=True),
        "documento": RequestPolicy(timeout=(10.0, 120.0)),
    }

    def _avisar_dos_numeros(self, cnjs: Sequence[object], metodo: str) -> None:
        """Avisa dos números da Justiça Federal de Minas, que passaram ao TRF6."""
        de_minas = sum(_cnj.da_justica_federal_de_minas(cnj) for cnj in cnjs)
        if de_minas:
            avisar(
                f"TRF1Scraper.{metodo}: {de_minas} de {len(cnjs)} número(s) são da Justiça Federal de Minas Gerais "
                "(4.01.38xx), que passou ao TRF6 em 2022. No TRF1, eles podem não aparecer ou aparecer sem o "
                'andamento posterior; no 1º grau, consulte antes jus.scraper("trf6"), como fazem jus.cpopg e '
                "jus.vinculos.",
                ProcessosDeMinasNoTRF6Warning,
            )
