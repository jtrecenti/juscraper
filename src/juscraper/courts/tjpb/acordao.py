"""Inteiro teor das decisões do TJPB, pelo ``id_documento`` da busca, em HTML.

O link de cada resultado abre ``/jurisprudencia/view/<id>``, uma página sem o
texto: o JavaScript dela o pede a ``/api/jurisprudencia/view/<id>``, que
responde o registro inteiro do Elasticsearch, com a decisão em HTML no campo
``inteiro_teor``. A rota não pede o token da busca nem passou pelo desafio do
Cloudflare que protege a home (sondas de 24/12/2026). O id que o portal não
conhece volta HTTP 200, com ``"found": false``.

O registro traz também ``ementa`` e ``dt_ementa``, que são as do acórdão do
processo, e nem sempre as do documento, e ``dt_teor``, a data de juntada do
documento. Em 24/12/2026, na busca "recurso", a ementa não estava no texto de
nenhuma de 18 monocráticas nem no de 7 de 18 acórdãos.
"""
from __future__ import annotations

import logging
import re
from zlib import crc32

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.common.texto import html_para_texto
from juscraper.core.corpo_json import exigir_json
from juscraper.core.download import COLUNA_CAMINHO_ACORDAO
from juscraper.core.exceptions import PaginaInesperadaError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

logger = logging.getLogger("juscraper.tjpb")

BASE_URL = "https://pje-jurisprudencia.tjpb.jus.br"
PERFIL_ACORDAO = "acordao"
"""Perfil HTTP do inteiro teor, declarado em ``TJPBScraper.perfis_http``."""

# O id automático do Elasticsearch: 20 caracteres do base64 de URL.
_ID = re.compile(r"[A-Za-z0-9_-]{20}")
# O portal manda só o miolo do HTML, e o navegador leria os acentos do arquivo em outro encoding.
_CABECALHO = '<!DOCTYPE html>\n<meta charset="utf-8">\n'
# A decisão digitalizada, só com a imagem, também é um documento.
_IMAGEM = re.compile(r"<(?:img|object|embed)\b", re.IGNORECASE)
_SEM_DOCUMENTO = "o portal não tem o inteiro teor do id_documento"


class DocumentoIndisponivelError(_RecriaSemInit, ErroComMotivo):
    """O portal não conhece o id, ou o registro dele vem sem o texto; no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO

    def __init__(self, id_documento: str) -> None:
        """Guarda o ``id_documento`` pedido."""
        self.id_documento = id_documento
        super().__init__(f"TJPB: {_SEM_DOCUMENTO} {id_documento}.")


def id_da_linha(valor: object) -> str:
    """O ``id_documento`` da busca, em texto, sem os espaços das pontas.

    Raises:
        EntradaInvalidaError: Célula vazia ou fora da forma do portal.
    """
    texto = texto_da_celula(valor)
    if texto is None or not _ID.fullmatch(texto):
        raise EntradaInvalidaError(
            f"TJPB: id_documento {valor!r} fora da forma do portal (20 letras, dígitos, '-' ou '_'). "
            "Use a coluna id_documento do cjsg."
        )
    return texto


def url_do_documento(id_documento: str) -> str:
    """O endereço do registro do documento na API do portal."""
    return f"{BASE_URL}/api/jurisprudencia/view/{id_documento}"


def nome_do_arquivo(id_documento: str) -> str:
    """O nome do HTML da decisão: o id e o CRC-32 dele.

    O id distingue maiúsculas de minúsculas, e o disco do macOS e o do Windows
    não: sem o CRC, dois ids que só diferem na caixa dariam no mesmo arquivo, e
    a segunda decisão sairia com o texto da primeira.
    """
    return f"{id_documento}-{crc32(id_documento.encode()):08x}.html"


def campo_do_registro(resposta: requests.Response, id_documento: str, campo: str) -> str | None:
    """O ``campo`` do registro do documento, como o portal o manda.

    Raises:
        DocumentoIndisponivelError: Id que o portal não conhece.
        PaginaInesperadaError: Resposta sem o registro do ``id_documento`` ou sem o ``campo`` nele.
    """
    dados = exigir_json(resposta, dict)
    if dados.get("_id") == id_documento:
        if dados.get("found") is False:
            raise DocumentoIndisponivelError(id_documento)
        registro = dados.get("_source")
        if isinstance(registro, dict) and campo in registro:
            valor: str | None = registro[campo]
            return valor
    raise PaginaInesperadaError(
        f"TJPB: a resposta ao id_documento {id_documento} não traz o registro dele com o campo {campo}.",
        tribunal="TJPB",
        etapa="registro do documento",
        url=resposta.url,
    )


def html_do_documento(resposta: requests.Response, id_documento: str) -> str:
    """O HTML da decisão, como o portal o manda, depois da declaração de UTF-8.

    Raises:
        DocumentoIndisponivelError: Id que o portal não conhece, ou registro sem texto.
        PaginaInesperadaError: Resposta sem o registro do ``id_documento``.
    """
    html = campo_do_registro(resposta, id_documento, "inteiro_teor") or ""
    if not _IMAGEM.search(html) and not html_para_texto(html):
        raise DocumentoIndisponivelError(id_documento)
    return f"{_CABECALHO}{html}"


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("id_documento",),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "id_documento"),
    sinal_nao_encontrado=_SEM_DOCUMENTO,
)
