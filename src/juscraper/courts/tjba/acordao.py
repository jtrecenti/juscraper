"""Inteiro teor do documento do TJBA pelo ``hash`` da busca, no formato em que o portal o serve.

O botão "Inteiro Teor" de cada resultado abre ``/inteiroTeor/<hash>`` no
servidor da API, sem login nem captcha. A resposta é o arquivo que o sistema de
origem (o campo ``source`` da API) guardou. Sondas de 24/12/2026:

- PJe (acórdãos das Câmaras e, em 2026, das Turmas Recursais): HTML, com o
  relatório, o voto, a ementa e o acórdão;
- Projudi (Turmas Recursais): DOC em 2010, PDF ou HTML de 2010 em diante;
- SAJ (Câmaras, de 2012 a 2022): PDF.

As monocráticas do PJe vêm da busca sem ``hash``, e o portal não lhes mostra o
botão. O ``hash`` que o portal não conhece volta HTTP 404 com o corpo vazio.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from juscraper.common.sob_demanda import modulo_sob_demanda, requests
from juscraper.core.exceptions import PaginaInesperadaError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo
from juscraper.utils.lote import DownloadEmLote, codigo_da_celula

if TYPE_CHECKING:
    from juscraper.common import celula as _celula
    from juscraper.core import download as _core_download
else:
    _celula = modulo_sob_demanda("juscraper.common.celula")
    _core_download = modulo_sob_demanda("juscraper.core.download")

logger = logging.getLogger("juscraper.tjba")

PERFIL_ACORDAO = "acordao"
"""Perfil HTTP do inteiro teor, declarado em ``TJBAScraper.perfis_http``."""

INTEIRO_TEOR_URL = "https://jurisprudenciaws.tjba.jus.br/inteiroTeor/"

_HASH = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_INICIO_DO_DOC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
# A página de erro ou de bloqueio traz ``<title>`` ou não fala de julgamento. Dos 146 documentos em HTML conferidos em
# 24/12/2026 (100 do Projudi e 46 do PJe, de 2010 a 2026), nenhum tinha ``<title>``, e todos tinham uma das palavras.
_TITULO = re.compile(rb"<title\b", re.IGNORECASE)
_TAG = re.compile(rb"<[^>]*>")
_JULGAMENTO = re.compile(rb"tribunal|turma|recurso|voto|senten", re.IGNORECASE)
EXTENSOES = (".html", ".pdf", ".doc")
_SEM_DOCUMENTO = "o portal não tem inteiro teor para o hash"


class DocumentoNaoEncontradoError(_RecriaSemInit, ErroComMotivo):
    """O portal respondeu HTTP 404 ao ``hash``; no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO

    def __init__(self, hash_: str) -> None:
        """Guarda o ``hash`` pedido."""
        self.hash = hash_
        super().__init__(f"TJBA: {_SEM_DOCUMENTO} {hash_}.")


def hash_da_linha(valor: object) -> str:
    """O ``hash`` da busca, sem os espaços das pontas.

    Raises:
        EntradaInvalidaError: Célula vazia ou fora da forma do portal.
    """
    erro = EntradaInvalidaError(
        f"TJBA: hash {valor!r} fora da forma do portal (32 dígitos hexadecimais, com hífens). A coluna vem vazia "
        "quando o portal não oferece o arquivo, como nas monocráticas do PJe, cujo texto já está em inteiro_teor."
    )
    return codigo_da_celula(valor, _HASH.fullmatch, erro)


def conferir_encontrado(resposta: requests.Response, hash_: str) -> None:
    """Levanta :class:`DocumentoNaoEncontradoError` no HTTP 404 de corpo vazio; vai em ``on_response=``.

    O 404 com uma página é de outra origem (proxy, implantação) e segue como ``http_404``, que a retomada pede de novo.
    """
    if resposta.status_code == 404 and not resposta.content.strip():
        raise DocumentoNaoEncontradoError(hash_)


def _e_o_documento(html: bytes) -> bool:
    return _TITULO.search(html) is None and _JULGAMENTO.search(_TAG.sub(b" ", html)) is not None


def extensao_do_arquivo(resposta: requests.Response, hash_: str) -> str:
    """``.pdf``, ``.doc`` ou ``.html``, pelo conteúdo da resposta.

    Raises:
        PaginaInesperadaError: Corpo vazio, de outro tipo ou com um HTML que não é o documento.
    """
    conteudo = resposta.content
    if _core_download.tem_cabecalho_pdf(conteudo):
        return ".pdf"
    if conteudo.startswith(_INICIO_DO_DOC):
        return ".doc"
    e_html = resposta.headers.get("Content-Type", "").lower().startswith("text/html")
    if e_html and _e_o_documento(conteudo):
        return ".html"
    raise PaginaInesperadaError(
        f"TJBA: a resposta ao hash {hash_} não é o inteiro teor (HTML, PDF ou DOC); nada foi gravado.",
        tribunal="TJBA",
        etapa="baixar_acordaos",
        url=resposta.url,
    )


LOTE_ACORDAOS = DownloadEmLote(colunas=("hash",), logger=logger, sinal_nao_encontrado=_SEM_DOCUMENTO)
