"""Inteiro teor do documento do eproc, comum ao TJSC, ao TJSP, ao TRF2 e ao TRF4.

``download_inteiro_teor`` responde com uma página em ISO-8859-1, com um
``<article>`` por documento do julgamento: o relatório com o voto, a ementa com
o acórdão e, quando há, os outros votos e o extrato da ata. O id que o portal
não conhece volta HTTP 200 com uma página de erro ("Falha no processamento da
solicitação"; no TRF4, "Erro processando operação"). O endereço, os bloqueios e as outras rotas ficam em cada tribunal.
"""
from __future__ import annotations

import html
import re

import requests

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import EntradaInvalidaError

from .busca import endereco

_ID = re.compile(r"[0-9]{30}")
# A página de erro, que vem com HTTP 200.
_ERRO = re.compile(rb'<span class="infraExcecao">([^<]+)')
_DOCUMENTO = re.compile(rb"<title>\s*Documento:")


def url_do_inteiro_teor(controlador: str, id_jurisprudencia: str) -> str:
    """O endereço do documento no ``externo_controlador.php`` do portal."""
    return f"{endereco(controlador, 'download_inteiro_teor')}&id_jurisprudencia={id_jurisprudencia}"


def e_id_do_eproc(id_jurisprudencia: str) -> bool:
    """Se o ``id_jurisprudencia`` tem a forma do eproc, 30 dígitos."""
    return _ID.fullmatch(id_jurisprudencia) is not None


def e_documento_do_eproc(conteudo: bytes) -> bool:
    """Se a resposta é o documento, pelo título no começo da página."""
    return _DOCUMENTO.search(conteudo[:2000]) is not None


def erro_de_id(tribunal: str, valor: object, forma: str) -> EntradaInvalidaError:
    """O erro do ``id_jurisprudencia`` que não tem a ``forma`` do portal, com a saída para a tabela lida de um CSV."""
    return EntradaInvalidaError(
        f"{tribunal}: id_jurisprudencia {valor!r} fora da forma do portal ({forma}). Ao ler a tabela de um CSV, use "
        "dtype={'id_jurisprudencia': str}: como número, o id perde dígitos."
    )


def erro_sem_documento(
    tribunal: str, etapa: str, resposta: requests.Response, id_jurisprudencia: str
) -> PaginaInesperadaError:
    """O erro da resposta que não é o documento pedido, com o texto da página de erro do portal, se for ela."""
    erro = _ERRO.search(resposta.content)
    lido = f'O portal respondeu "{html.unescape(erro[1].decode("latin-1")).strip()}".' if erro else (
        "A resposta não é a página de erro do portal."
    )
    return PaginaInesperadaError(
        f"{tribunal}: a resposta ao id_jurisprudencia {id_jurisprudencia} não é o inteiro teor. {lido}",
        tribunal=tribunal,
        etapa=etapa,
        url=resposta.url,
    )
