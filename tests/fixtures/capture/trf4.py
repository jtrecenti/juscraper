"""Captura os samples do ``cjsg``, do ``cjpg`` e do inteiro teor do TRF4 (26 e 27/12/2026).

Rodar da raiz do repositório::

    python -m tests.fixtures.capture.trf4
"""
import logging

from juscraper.courts.trf4.client import TRF4Scraper
from juscraper.courts.trf4.schemas import InputCJPGTRF4, InputCJSGTRF4

from ._eproc_trf import Captura

#: Um processo com poucos documentos na busca, e o acórdão dele.
PROCESSO = "5006143-77.2020.4.04.7110"
ID_DO_ACORDAO = "41772111868840738819577561238"
#: Um acórdão de 2007, no HTML anterior ao eproc, com o quadro do Diário Eletrônico antes.
ID_ANTERIOR = "41731961507598544213425349615"
#: Um acórdão de 1995, que o portal lista sem ter o inteiro teor.
ID_SEM_TEXTO = "41732049549647640378979554570"


def main() -> None:
    """Grava em ``tests/trf4/samples/cjsg/`` e em ``tests/trf4/samples/cjpg/``."""
    captura = Captura(TRF4Scraper)
    captura.comuns(PROCESSO, ID_DO_ACORDAO)
    # Os documentos anteriores ao eproc, com número fora do CNJ e com os rótulos que só eles têm.
    captura.busca("anteriores_ao_eproc.html", InputCJSGTRF4(
        pesquisa="", data_julgamento_inicio="01/03/2001", data_julgamento_fim="31/03/2001",
    ))
    captura.documento("documento_anterior.html", ID_ANTERIOR)
    captura.documento("documento_sem_texto.html", ID_SEM_TEXTO)
    captura.busca("sentencas.html", InputCJPGTRF4(pesquisa="aposentadoria"), endpoint="cjpg")
    captura.busca("no_results.html", InputCJPGTRF4(pesquisa="juscraper_probe_zero_hits_xyzqwe"), endpoint="cjpg")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
