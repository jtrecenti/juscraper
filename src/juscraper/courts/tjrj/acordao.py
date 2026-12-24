"""PDF do inteiro teor do TJRJ pelo ``arq_ged`` da busca, sem login nem captcha.

A página de resultados liga cada decisão a
``gedcacheweb/default.aspx?UZIP=1&GEDID=<ArqGed>`` (``URL_InteiroTeor`` no
JavaScript do portal), que devolve o PDF num pedido só, sem a sessão da busca
(sonda de 24/12/2026, com acórdão e monocrática). O erro volta com HTTP 200, na
página "Erro na obtenção do documento", que diz "20002 - Documento inexistente"
quando o portal não conhece a chave.

O reCAPTCHA da página de resultados vale para outra rota,
``ExportaInteiroTeor.aspx`` (os botões de HTML e RTF), que o raspador não usa.
"""
from __future__ import annotations

import logging
import re

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.core.download import COLUNA_CAMINHO_ACORDAO, RespostaSemPdfError, mensagem_sem_pdf, tem_cabecalho_pdf
from juscraper.core.exceptions import _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

logger = logging.getLogger("juscraper.tjrj")

INTEIRO_TEOR_URL = "https://www3.tjrj.jus.br/gedcacheweb/default.aspx"

_SEM_DOCUMENTO = "o gedcacheweb respondeu Documento inexistente"
_MARCA_SEM_DOCUMENTO = b"Documento inexistente"
_ARQ_GED = re.compile(r"[0-9A-F]{48}")


class ArqGedInvalidoError(EntradaInvalidaError):
    """O ``arq_ged`` da linha não tem a forma do portal (48 dígitos hexadecimais); nada é pedido."""


class InteiroTeorIndisponivelError(_RecriaSemInit, RespostaSemPdfError):
    """O portal respondeu, mas não entregou o PDF do ``arq_ged``; nada é gravado (``nao_pdf``)."""

    def __init__(self, arq_ged: str, mensagem: str) -> None:
        """Guarda o ``arq_ged`` pedido e prefixa a mensagem com ele."""
        self.arq_ged = arq_ged
        super().__init__(f"TJRJ: arq_ged {arq_ged}: {mensagem}")


class DocumentoInexistenteError(InteiroTeorIndisponivelError):
    """O portal respondeu "Documento inexistente" ao ``arq_ged``; no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO


def arq_ged_da_linha(valor: object) -> str:
    """O ``arq_ged`` da busca, conferido; levanta :class:`ArqGedInvalidoError` fora da forma ou vazio."""
    texto = texto_da_celula(valor)
    if texto is None or not _ARQ_GED.fullmatch(texto):
        raise ArqGedInvalidoError(
            f"TJRJ: arq_ged {valor!r} fora da forma do portal (48 dígitos hexadecimais). A coluna vem vazia quando "
            "o processo está em segredo de justiça ou o portal não tem o documento."
        )
    return texto


def conteudo_do_pdf(resposta: requests.Response, arq_ged: str) -> bytes:
    """O PDF da resposta.

    Raises:
        DocumentoInexistenteError: A página de erro diz que o portal não conhece a chave.
        InteiroTeorIndisponivelError: Outra resposta que não é PDF.
    """
    if tem_cabecalho_pdf(resposta.content):
        return resposta.content
    if _MARCA_SEM_DOCUMENTO in resposta.content:
        raise DocumentoInexistenteError(arq_ged, f"{_SEM_DOCUMENTO}; nada foi gravado.")
    raise InteiroTeorIndisponivelError(arq_ged, mensagem_sem_pdf("o gedcacheweb", resposta))


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("arq_ged",),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "cod_documento", "arq_ged"),
    sinal_nao_encontrado=_SEM_DOCUMENTO,
)
