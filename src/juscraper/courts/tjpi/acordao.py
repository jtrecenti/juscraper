"""Inteiro teor das decisões do TJPI, pelo ``id_documento`` da busca, em HTML.

O link de cada resultado abre ``/jurisprudences/<id>/public``, uma página com
um título (``<h4>``) e um bloco de texto (``div.text-justify``) por parte do
documento: "Ementa" e "Acórdão" nos acórdãos, uma parte só nas decisões
terminativas e nas teses. O bloco "Acórdão" traz o relatório, o voto e a
assinatura. Conferido em 25/12/2026 em 12 acórdãos, de 2018 a 2026, 2 decisões
terminativas e 1 tese.

O id que o portal não conhece volta HTTP 404, com a página de erro do Rails, e
as súmulas, HTTP 500 (3 de 3 no mesmo dia).
"""
from __future__ import annotations

import logging
import re

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.core.download import COLUNA_CAMINHO_ACORDAO
from juscraper.core.exceptions import PaginaInesperadaError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo
from juscraper.core.html import HtmlElement, css_select, element_text, parse_html
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

from .download import PORTAL

logger = logging.getLogger("juscraper.tjpi")

PERFIL_ACORDAO = "acordao"
"""Perfil HTTP do inteiro teor, declarado em ``TJPIScraper.perfis_http``."""

_ID = re.compile(r"[0-9]{1,12}")
_CITACAO_NO_FIM = re.compile(r"\(TJPI -[^()]*\)\s*$")
_PAGINA_404 = b"The page you were looking for doesn't exist"
_SEM_DOCUMENTO = "o portal não tem o inteiro teor do id_documento"


class DocumentoIndisponivelError(_RecriaSemInit, ErroComMotivo):
    """O portal não conhece o id, ou a página dele vem sem o texto da decisão; no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO

    def __init__(self, id_documento: str) -> None:
        """Guarda o ``id_documento`` pedido."""
        self.id_documento = id_documento
        super().__init__(f"TJPI: {_SEM_DOCUMENTO} {id_documento}.")


def id_da_linha(valor: object) -> str:
    """O ``id_documento`` da busca, em texto, sem os espaços das pontas.

    Raises:
        EntradaInvalidaError: Célula vazia ou fora da forma do portal.
    """
    texto = texto_da_celula(valor)
    if texto is None or not _ID.fullmatch(texto):
        raise EntradaInvalidaError(
            f"TJPI: id_documento {valor!r} fora da forma do portal (só dígitos). Use a coluna id_documento do cjsg."
        )
    return texto


def url_do_documento(id_documento: str) -> str:
    """O endereço da página pública da decisão."""
    return f"{PORTAL}/jurisprudences/{id_documento}/public"


def conferir_encontrado(resposta: requests.Response, id_documento: str) -> None:
    """Levanta :class:`DocumentoIndisponivelError` no HTTP 404 do portal; vai em ``on_response=``.

    O 404 com outra página (proxy, implantação) segue como ``http_404``, que a retomada pede de novo.
    """
    if resposta.status_code == 404 and _PAGINA_404 in resposta.content:
        raise DocumentoIndisponivelError(id_documento)


def conteudo_do_documento(resposta: requests.Response, id_documento: str) -> bytes:
    """A página da decisão, como veio; levanta quando ela não traz o texto.

    Raises:
        DocumentoIndisponivelError: Página da decisão sem o texto, ou só com a ementa.
        PaginaInesperadaError: Outra página.
    """
    pagina = parse_html(resposta.content.decode("utf-8", errors="replace"))
    titulos = css_select(pagina, "div.card-body > h4")
    if not titulos:
        raise PaginaInesperadaError(
            f"TJPI: a resposta ao id_documento {id_documento} não é a página da decisão.",
            tribunal="TJPI",
            etapa="baixar_acordao",
            url=resposta.url,
        )
    # O bloco de cada parte vem logo depois do título dela, e o da decisão é o último.
    bloco = titulos[-1].getnext()
    so_a_ementa = element_text(titulos[-1], strip=True) == "Ementa"
    if so_a_ementa or bloco is None or not _tem_a_decisao(bloco):
        raise DocumentoIndisponivelError(id_documento)
    return resposta.content


def _tem_a_decisao(bloco: HtmlElement) -> bool:
    """Se o bloco traz texto, além da citação que o portal põe no fim, ou a decisão digitalizada."""
    return bool(css_select(bloco, "img") or _CITACAO_NO_FIM.sub("", element_text(bloco)).strip())


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("id_documento",),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "id_documento"),
    sinal_nao_encontrado=_SEM_DOCUMENTO,
)
