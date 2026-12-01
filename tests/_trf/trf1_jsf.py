"""Instalação de teste da família ``_trf`` com o portal JSF do TRF1, de antes da troca para a API JSON."""
from __future__ import annotations

from juscraper.courts._trf.base import TRFConsultaScraper


class TRF1JSFScraper(TRFConsultaScraper):
    """O portal JSF do TRF1, de onde vêm os samples HTML de ``tests/trf1/samples/cpopg``.

    Em novembro de 2026 o TRF1 trocou esse portal pela API JSON
    (:mod:`juscraper.courts._pje_api`), e o ``TRF1Scraper`` deixou a família.
    Os samples continuam exercitando o código da família que o TRF5 e o TJPE
    usam: o detalhe com 106 movimentações e sem o paginador, por exemplo, só
    existe no TRF1.
    """

    BASE_URL = "https://pje1g-consultapublica.trf1.jus.br/consultapublica/"
    TRIBUNAL_NAME = "TRF1"
