"""Captura os samples do ``cjsg`` e do inteiro teor do TRF2 (26 e 27/12/2026).

Rodar da raiz do repositório::

    python -m tests.fixtures.capture.trf2
"""
import logging

from juscraper.courts.trf2.client import TRF2Scraper
from juscraper.courts.trf2.schemas import InputCJSGTRF2

from ._eproc_trf import Captura

#: Um processo com poucos documentos na busca, e o acórdão dele.
PROCESSO = "5015043-09.2026.4.02.5101"
ID_DO_ACORDAO = "511797603324656444174255333367"


def main() -> None:
    """Grava em ``tests/trf2/samples/cjsg/``."""
    captura = Captura(TRF2Scraper)
    captura.comuns(PROCESSO, ID_DO_ACORDAO)
    # As sentenças que o portal guarda junto das turmas recursais.
    captura.busca("sentencas.html", InputCJSGTRF2(pesquisa="", tipo_documento=["Sentença"]))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
