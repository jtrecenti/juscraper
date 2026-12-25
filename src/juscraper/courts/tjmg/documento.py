"""Arquivo das decisões das turmas recursais e das sentenças do TJMG, sem sessão nem captcha.

A lista não traz o texto: cada resultado abre um arquivo, um PDF ou um HTML,
conforme o sistema de origem. São duas rotas (sondas de 24 e 25/12/2026):

- ``downloadArquivo.do``, das sentenças e da base antiga das turmas recursais,
  com o sistema de origem, o código e o hash (``1-42749679-6049ce21...``; no
  sistema ``2``, o hash é o texto ``null``);
- ``downloadDocumentoPJe.do``, das turmas recursais do PJe, com um código só.

O portal responde a parte dos arquivos antigos com o texto
``java.lang.NullPointerException`` e HTTP 200, também no navegador: as seis
sentenças de 2009 sorteadas vieram assim.
"""
from __future__ import annotations

import logging
import re

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.core.download import (
    COLUNA_CAMINHO_SENTENCA,
    RespostaSemPdfError,
    mensagem_sem_pdf,
    tem_cabecalho_pdf,
)
from juscraper.core.exceptions import _RecriaSemInit
from juscraper.core.failures import EntradaInvalidaError
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

from .download import BASE

logger = logging.getLogger("juscraper.tjmg")

EXTENSOES = (".pdf", ".html")

_ARQUIVO = re.compile(r"([0-9])-([0-9]+)-([0-9a-f]{32}|null)")
_PJE = re.compile(r"[0-9a-f]{40}")
_ERRO_DO_SERVIDOR = b"java."
# Os scripts do próprio portal, que a página de erro ou de busca dele traz e o documento não.
_PAGINA_DO_PORTAL = b"/jurisprudencia/js/"


class ArquivoIndisponivelError(_RecriaSemInit, RespostaSemPdfError):
    """O portal respondeu, mas não entregou o arquivo do documento; nada é gravado (``nao_pdf``)."""

    def __init__(self, id_documento: str, mensagem: str) -> None:
        """Guarda o ``id_documento`` pedido e prefixa a mensagem com ele."""
        self.id_documento = id_documento
        super().__init__(f"TJMG: documento {id_documento}: {mensagem}")


def pedido_do_documento(id_documento: str) -> tuple[str, dict[str, str]] | None:
    """A rota e os parâmetros do arquivo de ``id_documento``; ``None`` fora das duas formas."""
    if m := _ARQUIVO.fullmatch(id_documento):
        sistema, codigo, resumo = m.groups()
        return f"{BASE}/downloadArquivo.do", {
            "sistemaOrigem": sistema, "codigoArquivo": codigo, "hashArquivo": resumo,
        }
    if _PJE.fullmatch(id_documento):
        return f"{BASE}/downloadDocumentoPJe.do", {"numero": id_documento}
    return None


def id_da_sentenca(valor: object) -> tuple[str, tuple[str, dict[str, str]]]:
    """O ``id_sentenca`` do ``cjpg``, conferido, e o pedido do arquivo dele.

    Raises:
        EntradaInvalidaError: Célula vazia ou fora da forma da coluna.
    """
    texto = texto_da_celula(valor)
    pedido = pedido_do_documento(texto) if texto else None
    if texto is None or pedido is None:
        raise EntradaInvalidaError(
            f"TJMG: id_sentenca {valor!r} fora da forma da coluna id_sentenca do cjpg (como "
            "1-42749679-6049ce21611fe6e0046a50718eca6350). O número do processo não serve."
        )
    return texto, pedido


def extensao_do_documento(resposta: requests.Response, id_documento: str) -> str:
    """``.pdf`` ou ``.html``, conferido que a resposta é um documento.

    Raises:
        ArquivoIndisponivelError: O erro do servidor ou uma página do portal no lugar do documento.
    """
    if tem_cabecalho_pdf(resposta.content):
        return ".pdf"
    tipo = resposta.headers.get("Content-Type") or ""
    if resposta.content.startswith(_ERRO_DO_SERVIDOR):
        raise ArquivoIndisponivelError(
            id_documento,
            f"o portal respondeu com um erro interno ({resposta.text[:80].strip()}) no lugar do arquivo; nada foi "
            "gravado. Parte dos documentos antigos responde sempre assim.",
        )
    if not tipo.startswith("text/html") or not resposta.content.strip() or _PAGINA_DO_PORTAL in resposta.content:
        raise ArquivoIndisponivelError(id_documento, mensagem_sem_pdf("o portal", resposta))
    return ".html"


LOTE_SENTENCAS = DownloadEmLote(
    origem="cjpg",
    colunas=("id_sentenca",),
    coluna_caminho=COLUNA_CAMINHO_SENTENCA,
    descricao="download(s) de sentença",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "id_sentenca", "processo"),
)
