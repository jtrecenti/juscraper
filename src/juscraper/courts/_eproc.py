"""Inteiro teor do documento do eproc, comum ao TJSC e ao TJSP: a rota, a forma do id e a conferência da resposta.

``download_inteiro_teor`` responde com uma página em ISO-8859-1, com um
``<article>`` por documento do julgamento: o relatório com o voto, a ementa com
o acórdão e, quando há, os outros votos e o extrato da ata. O id que o portal
não conhece volta HTTP 200 com a página "Falha no processamento da
solicitação". O endereço, os bloqueios e as outras rotas ficam em cada tribunal.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import EntradaInvalidaError

if TYPE_CHECKING:
    import requests

ACAO_INTEIRO_TEOR = "jurisprudencia@jurisprudencia/download_inteiro_teor"

_ID = re.compile(r"[0-9]{30}")
_DOCUMENTO = re.compile(rb"<title>\s*Documento:")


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
    """O erro da resposta que não é o documento pedido, como a página de erro do portal."""
    return PaginaInesperadaError(
        f"{tribunal}: a resposta ao id_jurisprudencia {id_jurisprudencia} não é o inteiro teor. O portal responde com "
        'a página "Falha no processamento da solicitação" ao id que não conhece.',
        tribunal=tribunal,
        etapa=etapa,
        url=resposta.url,
    )
