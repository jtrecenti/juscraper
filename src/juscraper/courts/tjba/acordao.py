"""Inteiro teor do documento do TJBA pelo ``hash`` da busca, no formato em que o portal o serve.

O botão "Inteiro Teor" de cada resultado abre ``/inteiroTeor/<hash>`` no
servidor da API, sem login nem captcha. A resposta é o arquivo que o sistema de
origem (o campo ``source`` da API) guardou. Sondas de 24/12/2026:

- PJe (acórdãos das Câmaras e, em 2026, das Turmas Recursais): HTML, com o
  relatório, o voto, a ementa e o acórdão;
- Projudi (Turmas Recursais): DOC em 2010, PDF ou HTML de 2010 em diante;
- SAJ (Câmaras, de 2012 a 2021): PDF.

As monocráticas do PJe vêm da busca sem ``hash``, e o portal não lhes mostra o
botão. O ``hash`` que o portal não conhece volta HTTP 404 com o corpo vazio.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.core.download import COLUNA_CAMINHO_ACORDAO, arquivo_ja_baixado, tem_cabecalho_pdf
from juscraper.core.exceptions import PaginaInesperadaError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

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
_EXTENSOES = (".html", ".pdf", ".doc")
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
    texto = texto_da_celula(valor)
    if texto is None or not _HASH.fullmatch(texto):
        raise EntradaInvalidaError(
            f"TJBA: hash {valor!r} fora da forma do portal (32 dígitos hexadecimais, com hífens). A coluna vem vazia "
            "quando o portal não oferece o arquivo, como nas monocráticas do PJe, cujo texto já está em inteiro_teor."
        )
    return texto


def arquivo_no_destino(pasta: Path, hash_: str) -> Path | None:
    """O arquivo do ``hash`` já baixado em ``pasta``, em qualquer dos formatos."""
    candidatos = (pasta / f"{hash_}{extensao}" for extensao in _EXTENSOES)
    return next((destino for destino in candidatos if arquivo_ja_baixado(destino)), None)


def conferir_encontrado(resposta: requests.Response) -> None:
    """Levanta :class:`DocumentoNaoEncontradoError` no HTTP 404 de corpo vazio; vai em ``on_response=``.

    O 404 com uma página é de outra origem (proxy, implantação) e segue como ``http_404``, que a retomada pede de novo.
    """
    if resposta.status_code == 404 and not resposta.content.strip():
        raise DocumentoNaoEncontradoError(resposta.url.rsplit("/", 1)[-1])


def _e_o_documento(html: bytes) -> bool:
    return _TITULO.search(html) is None and _JULGAMENTO.search(_TAG.sub(b" ", html)) is not None


def extensao_do_arquivo(resposta: requests.Response, hash_: str) -> str:
    """``.pdf``, ``.doc`` ou ``.html``, pelo conteúdo da resposta.

    Raises:
        PaginaInesperadaError: Corpo vazio, de outro tipo ou com um HTML que não é o documento.
    """
    conteudo = resposta.content
    if tem_cabecalho_pdf(conteudo):
        return ".pdf"
    if conteudo.startswith(_INICIO_DO_DOC):
        return ".doc"
    e_html = resposta.headers.get("Content-Type", "").lower().startswith("text/html")
    if e_html and _e_o_documento(conteudo):
        return ".html"
    raise PaginaInesperadaError(
        f"TJBA: a resposta ao hash {hash_} não é o inteiro teor (HTML, PDF ou DOC); nada foi gravado.",
        tribunal="TJBA",
        etapa="baixar_acordao",
        url=resposta.url,
    )


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("hash",),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "hash"),
    sinal_nao_encontrado=_SEM_DOCUMENTO,
)
