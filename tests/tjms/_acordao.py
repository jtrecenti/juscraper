"""Rota ``getArquivo.do`` do TJMS e linhas reais do cjsg, comuns aos contratos de ``baixar_acordao(s)``."""
from pathlib import Path

import responses
from responses.matchers import query_param_matcher

from juscraper.core.base import _texto_ausente_como_none
from juscraper.courts._esaj.parse import cjsg_parse_single_page
from tests._helpers import PDF_FALSO, load_sample_bytes

GET_ARQUIVO = "https://esaj.tjms.jus.br/cjsg/getArquivo.do"
CD_ACORDAO, CD_FORO = "122903", "0"


def linhas_do_cjsg():
    """A tabela de ``samples/cjsg/single_page.html`` como ``cjsg()`` a devolve, com o ausente como ``None``."""
    caminho = Path(__file__).parent / "samples/cjsg/single_page.html"
    return _texto_ausente_como_none(cjsg_parse_single_page(str(caminho)))


def pedido(cd_acordao: str) -> list:
    """O matcher do GET do acórdão ``cd_acordao``."""
    return [query_param_matcher({"cdAcordao": cd_acordao, "cdForo": CD_FORO, "casChecked": "true"})]


def registrar(cd_acordao: str = CD_ACORDAO, body=PDF_FALSO, content_type="application/pdf;charset=UTF-8") -> None:
    responses.add(responses.GET, GET_ARQUIVO, body=body, content_type=content_type, match=pedido(cd_acordao))


def registrar_recaptcha(cd_acordao: str = CD_ACORDAO) -> None:
    """A página real de reCAPTCHA que a mesma rota devolve no TJAC, no lugar do PDF."""
    body = load_sample_bytes("tjac", "acordao/getarquivo_recaptcha.html")
    registrar(cd_acordao, body=body, content_type="text/html;charset=UTF-8")
