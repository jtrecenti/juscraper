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

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.common.texto import html_para_texto
from juscraper.core.corpo_json import exigir_json
from juscraper.core.download import COLUNA_CAMINHO_ACORDAO
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

from .download import BASE_URL

logger = logging.getLogger("juscraper.tjpb")

PERFIL_ACORDAO = "acordao"
"""Perfil HTTP do inteiro teor, declarado em ``TJPBScraper.perfis_http``."""

DOCUMENTO_URL = f"{BASE_URL}/api/jurisprudencia/view/"

# O id automático do Elasticsearch: 20 caracteres do base64 de URL.
_ID = re.compile(r"[A-Za-z0-9_-]{20}")
# O portal manda só o miolo do HTML, e o navegador leria os acentos do arquivo em outro encoding.
_CABECALHO = '<!DOCTYPE html>\n<meta charset="utf-8">\n'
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
    return f"{DOCUMENTO_URL}{id_documento}"


def conferir_bloqueio(resposta: requests.Response) -> None:
    """Levanta :class:`BotChallengeBlockedError` no desafio do Cloudflare.

    Vai em ``on_response=``, para valer antes das novas tentativas.
    """
    if resposta.headers.get("cf-mitigated") != "challenge":
        return
    # Em 24/12/2026, o Cloudflare desafiava a home, e não a API, no mesmo IP: a saída para o desafio na API não
    # foi conferida.
    raise BotChallengeBlockedError(
        "TJPB",
        resposta.url,
        reference=resposta.headers.get("cf-ray"),
        bot_manager="Cloudflare",
        mensagem=(
            f"O Cloudflare do TJPB respondeu com um desafio (HTTP {resposta.status_code}) em {resposta.url}. Ele só "
            "se resolve num navegador que executa JavaScript, o que o raspador não faz. Aguarde antes de tentar de "
            "novo, com sleep_time maior, o que pode não bastar enquanto o Cloudflare desafiar essa conexão."
        ),
    )


def html_do_documento(resposta: requests.Response, id_documento: str) -> str:
    """O HTML da decisão, como o portal o manda, depois da declaração de UTF-8.

    Raises:
        DocumentoIndisponivelError: Id que o portal não conhece, ou registro sem texto.
        PaginaInesperadaError: Resposta sem o registro do ``id_documento``.
    """
    dados = exigir_json(resposta, dict)
    if dados.get("_id") == id_documento:
        if dados.get("found") is False:
            raise DocumentoIndisponivelError(id_documento)
        registro = dados.get("_source")
        if isinstance(registro, dict) and "inteiro_teor" in registro:
            html = registro["inteiro_teor"]
            if not html_para_texto(html):
                raise DocumentoIndisponivelError(id_documento)
            return f"{_CABECALHO}{html}"
    raise PaginaInesperadaError(
        f"TJPB: a resposta ao id_documento {id_documento} não traz o registro dele com o campo inteiro_teor.",
        tribunal="TJPB",
        etapa="baixar_acordao",
        url=resposta.url,
    )


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("id_documento",),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "id_documento"),
    sinal_nao_encontrado=_SEM_DOCUMENTO,
)
