"""O que outros testes usam de ``test_acordao_contract.py``, fora dele para não os acoplar."""

from pathlib import Path

from juscraper.core.base import _texto_ausente_como_none
from juscraper.core.download import MARCA_DO_RECAPTCHA, PAGINAS_NO_LUGAR_DO_PDF
from juscraper.courts._esaj.parse import cjsg_parse_single_page
from tests._samples import arquivo_do_sample

GET_ARQUIVO = "https://esaj.tjms.jus.br/cjsg/getArquivo.do"

CD_ACORDAO, CD_FORO = "122903", "0"

RECAPTCHA = ("tjac", "acordao/getarquivo_recaptcha.html")

DIAGNOSTICO_RECAPTCHA = PAGINAS_NO_LUGAR_DO_PDF[MARCA_DO_RECAPTCHA]


def _cjsg():
    """A tabela como ``cjsg()`` a devolve: o embrulho público troca o ausente por ``None``."""
    caminho = arquivo_do_sample(Path(__file__).parent / "samples/cjsg/single_page.html")
    return _texto_ausente_como_none(cjsg_parse_single_page(str(caminho)))
