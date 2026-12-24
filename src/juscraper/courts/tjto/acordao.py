"""Inteiro teor do documento do TJTO pelo ``uuid`` da busca, em HTML.

O botão "Inteiro Teor" da busca abre ``viewFileDoc.php?uuid=<uuid>``, que
redireciona (HTTP 302) para ``documento.php?uuid=<uuid>``. Esta página traz,
em HTML (ISO-8859-1), os documentos do julgamento um depois do outro, cada um
num ``<fieldset>``: no acórdão, o voto, o acórdão com a ementa, o relatório e
o extrato da ata (sonda de 24/12/2026). O pedido vai direto ao
``documento.php``, sem o redirecionamento, que contaria como mais um pedido
para o AWS WAF. O ``uuid`` que o portal não conhece volta HTTP 200 com o corpo
vazio (mesma sonda).
"""

from __future__ import annotations

import logging
import re

import requests

from juscraper.core.exceptions import PaginaInesperadaError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

logger = logging.getLogger("juscraper.tjto")

DOCUMENTO_URL = "https://jurisprudencia.tjto.jus.br/documento.php"

COLUNA_CAMINHO_ACORDAO = "caminho_acordao"
"""Coluna do caminho do HTML em :meth:`TJTOScraper.baixar_acordaos`."""

PAUSA_ENTRE_DOCUMENTOS = 120.0
"""Segundos, no mínimo, entre dois pedidos de inteiro teor.

O AWS WAF do portal conta as buscas e os documentos juntos, por IP. Nas sondas
de 24/12/2026, de IPs de datacenter, o 7º pedido recebeu o desafio com 3 s
entre eles, e o 6º com 120 s. De IP residencial, 120 s entre as buscas deixaram
passar sequências de 14 (``tests/fixtures/capture/tjto.py``, 27/11/2026).
"""

_UUID = re.compile(r"[0-9a-f]{32}")
_INICIO_DO_DOCUMENTO = re.compile(rb"(?:\xef\xbb\xbf)?\s*<fieldset", re.IGNORECASE)
_SEM_DOCUMENTO = "o documento.php respondeu sem documento para o uuid"


class UuidInvalidoError(EntradaInvalidaError):
    """O ``uuid`` da linha não tem a forma do portal (32 dígitos hexadecimais); nada é pedido."""


class DocumentoNaoEncontradoError(_RecriaSemInit, ErroComMotivo):
    """O portal respondeu sem documento para o ``uuid`` (corpo vazio); no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO

    def __init__(self, uuid: str) -> None:
        """Guarda o ``uuid`` pedido."""
        self.uuid = uuid
        super().__init__(f"TJTO: {_SEM_DOCUMENTO} {uuid}.")


def uuid_da_linha(valor: object) -> str:
    """O ``uuid`` da busca, sem os espaços das pontas; levanta :class:`UuidInvalidoError` fora da forma."""
    texto = valor.strip() if isinstance(valor, str) else ""
    if not _UUID.fullmatch(texto):
        raise UuidInvalidoError(f"TJTO: uuid {valor!r} fora da forma do portal (32 dígitos hexadecimais).")
    return texto


def conteudo_do_documento(resposta: requests.Response, uuid: str) -> bytes:
    """O HTML do documento, como veio; levanta quando a resposta não é o documento.

    Raises:
        DocumentoNaoEncontradoError: Corpo vazio, a resposta ao ``uuid`` que o portal não conhece.
        PaginaInesperadaError: Corpo que não começa por um ``<fieldset``, como os documentos.
    """
    conteudo = resposta.content
    if not conteudo.strip():
        raise DocumentoNaoEncontradoError(uuid)
    if not _INICIO_DO_DOCUMENTO.match(conteudo):
        raise PaginaInesperadaError(
            f"TJTO: o documento.php respondeu ao uuid {uuid} com outra página, que não é o inteiro teor.",
            tribunal="TJTO",
            etapa="baixar_acordao",
            url=resposta.url,
        )
    return conteudo


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("uuid",),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "uuid"),
    sinal_nao_encontrado=_SEM_DOCUMENTO,
)
