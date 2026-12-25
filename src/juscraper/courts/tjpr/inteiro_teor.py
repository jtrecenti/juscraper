"""Inteiro teor das decisões do TJPR: o texto, de uma página da busca por vez, e o arquivo, de uma em uma.

O link de cada linha da busca (``/jurisprudencia/j/<id>/...``) abre a página
da decisão, que traz, escondida em ``div#texto<id>``, a transcrição do inteiro
teor. O botão "Visualizar selecionados" da busca devolve a mesma página com
todas as decisões marcadas: um pedido traz o texto das até 50 decisões de uma
página de resultados (40 decisões, 1 MB e 0,6 s em 24/12/2026).

Sondas de 24/12/2026, na busca "recurso", 40 decisões julgadas de março a
junho em cada um de 9 anos, de 1998 a 2026: das 328 fora de segredo de justiça,
303 vieram com o texto e 25, todas de 1998, com o ``div`` vazio; as 32 em
segredo vêm sem o ``div``. O arquivo, atrás de um link que a página
da decisão gera, é um PDF em 2012 e 2016 e um ZIP com um ou mais PDFs (o
acórdão, os votos vencidos) de 2018 em diante; as de 1998, 2004 e 2008 não têm.
"""
from __future__ import annotations

import html as html_lib
import logging
import re
from collections.abc import Collection
from pathlib import Path
from urllib.parse import urljoin

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.common.texto import html_para_texto
from juscraper.core.download import (
    COLUNA_CAMINHO_ACORDAO,
    RespostaSemPdfError,
    arquivo_ja_baixado,
    mensagem_sem_pdf,
    tem_cabecalho_pdf,
)
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo
from juscraper.core.http import RequestFn
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

logger = logging.getLogger("juscraper.tjpr")

DECISAO_URL = "https://portal.tjpr.jus.br/jurisprudencia/j/"
SELECIONADAS_URL = "https://portal.tjpr.jus.br/jurisprudencia/publico/visualizarDecisao.do?actionType=visualizar"

# O mínimo que o portal pede além dos ids: sem ``page`` a partir de 1, ele devolve a seleção anterior da sessão ou
# nenhuma decisão. O ``criterioPesquisa`` vazio deixa o texto sem o ``<span>`` do destaque.
_CAMPOS_DAS_SELECIONADAS = [("pageSize", "50"), ("pageNumber", "1"), ("page", "1"), ("criterioPesquisa", "")]

_DECISAO_RE = re.compile(r'name="idsSelecionadosImp"[^>]*value="(\d+)"')
# O ``</div>`` do modelo da página fecha também a célula. Sem a célula na expressão, um ``</div>`` dentro do texto,
# que o portal não escapa, o cortaria ali, sem aviso.
_TEXTO_RE = re.compile(r'<div id="texto(\d+)">(.*?)</div>\s*</td>', re.DOTALL)
_SEGREDO_RE = re.compile(r"Segredo de Justiça:</b>\s*Sim\b")
# O portal não escapa o texto: "<http://...>" e o lixo binário de 1998 viram tag. Só o ``<br>`` é marcação (a única
# tag nos 328 textos vistos em 24/12/2026, sem nenhuma entidade completa) e, na ementa, o ``<span>`` do destaque.
_MENOR_SOLTO_RE = re.compile(r"<(?!/?(?:br|span)\b[^<>]*>)", re.IGNORECASE)
# O HTML lê ``&sect`` e ``&copy`` como entidade também sem o ``;``, e estragaria a URL citada na decisão.
_E_COMERCIAL_SOLTO_RE = re.compile(r"&(?!#?\w+;)")
_CONTROLES_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
# O link do arquivo da decisão ("PDF assinado" ou "Carregar documento"). Os documentos vinculados, como o voto
# vencido, têm o endereço direto no ``href`` e já vêm no ZIP.
_ARQUIVO_RE = re.compile(r"document\.location\.replace\('([^']*visualizacao\.do\?[^']+)'\)")
_ID = re.compile(r"[0-9]+")

_SEM_ARQUIVO = "o portal não oferece o arquivo da decisão"


def conferir_bloqueio(resp: requests.Response) -> None:
    """Levanta :class:`BotChallengeBlockedError` no 403 do CloudFront, que limita os pedidos por IP.

    Vai em ``on_response=``, para valer antes da política de novas tentativas.
    Em 24/12/2026, uns 60 pedidos em poucos minutos, parte em paralelo,
    levaram ao 403 em todo o portal. Ele ainda vinha 2 minutos depois, e
    não vinha mais depois de outros 8 sem pedidos; a mensagem padrão, de
    aguardar alguns minutos, serve. No mesmo dia, um por vez, com 1 s entre
    eles, 601 pedidos em 19 minutos passaram.
    """
    if resp.status_code == 403 and resp.headers.get("Server", "").lower() == "cloudfront":
        raise BotChallengeBlockedError("TJPR", resp.url, bot_manager="CloudFront")


def url_da_decisao(id_documento: str) -> str:
    """A página da decisão no portal, que exige algo depois do id (sem isso, 404) e não confere o quê."""
    return f"{DECISAO_URL}{id_documento}/decisao"


def escapar_soltos(bruto: str) -> str:
    """O texto do portal com o ``<`` e o ``&`` que não são marcação escapados, para o leitor de HTML não os comer."""
    return _MENOR_SOLTO_RE.sub("&lt;", _E_COMERCIAL_SOLTO_RE.sub("&amp;", bruto))


def _texto_da_decisao(bruto: str) -> str:
    return html_para_texto(escapar_soltos(_CONTROLES_RE.sub("", bruto))) or ""


def ler_textos(html: str) -> dict[str, str | None]:
    """O texto de cada decisão da página das selecionadas, pelo id.

    ``""`` é a decisão que o portal publica sem o texto (em segredo de
    justiça ou com o ``div`` vazio, como parte das de 1998); ``None``, a que
    está fora de segredo e vem sem o ``div``, sinal de página mudada.
    """
    textos: dict[str, str | None] = {}
    # ``split`` com um grupo alterna o que há antes do primeiro id, o id e o trecho dele.
    _, *partes = _DECISAO_RE.split(html)
    for id_documento, trecho in zip(partes[::2], partes[1::2], strict=True):
        brutos = dict(_TEXTO_RE.findall(trecho))
        if id_documento in brutos:
            textos[id_documento] = _texto_da_decisao(brutos[id_documento])
        else:
            textos[id_documento] = "" if _SEGREDO_RE.search(trecho) else None
    return textos


def pedir_selecionadas(request_fn: RequestFn, ids: Collection[str], *, exigir_todas: bool) -> str:
    """A página com as decisões ``ids`` (até 50): a ementa completa e o texto de cada uma, num pedido só.

    Args:
        request_fn: Função HTTP com retry e ``raise_for_status``.
        ids: O ``id_documento`` de cada decisão.
        exigir_todas: Recusa a página que não traz exatamente as ``ids``. Sem
            isso, basta que traga uma, ou que só uma tenha sido pedida, para
            quem sabe pedir as que faltam.

    Raises:
        PaginaInesperadaError: O portal devolveu outras decisões. A seleção
            fica na sessão, e o texto sairia na linha errada ou em nenhuma.
    """
    html = request_fn(
        "POST",
        SELECIONADAS_URL,
        data=[*_CAMPOS_DAS_SELECIONADAS, *(("idsSelecionados", i) for i in ids)],
        perfil="inteiro_teor",
    ).text
    trazidas, pedidas = set(_DECISAO_RE.findall(html)), set(ids)
    if trazidas == pedidas or (not exigir_todas and (trazidas & pedidas or len(pedidas) == 1)):
        return html
    raise PaginaInesperadaError(
        f"TJPR: a página das decisões selecionadas trouxe {len(trazidas)} decisão(ões), e não as "
        f"{len(pedidas)} pedidas.",
        tribunal="TJPR",
        etapa="decisões selecionadas",
        url=SELECIONADAS_URL,
    )


# --- arquivo da decisão ---


class IdDocumentoInvalidoError(EntradaInvalidaError):
    """O ``id_documento`` da linha não é um id do portal (só dígitos); nada é pedido."""


class ArquivoIndisponivelError(_RecriaSemInit, ErroComMotivo):
    """O portal não oferece o arquivo da decisão; no lote, ``nao_encontrado``.

    São as decisões em segredo de justiça, as antigas e o id que o portal não conhece.
    """

    motivo = MOTIVO_NAO_ENCONTRADO

    def __init__(self, id_documento: str) -> None:
        """Guarda o ``id_documento`` pedido."""
        self.id_documento = id_documento
        super().__init__(
            f"TJPR: {_SEM_ARQUIVO} {id_documento}: está em segredo de justiça, é antiga ou não existe. O texto das "
            "que não estão em segredo sai em inteiro_teor, com cjsg(..., incluir_inteiro_teor=True)."
        )


class ArquivoInesperadoError(RespostaSemPdfError):
    """O link do arquivo respondeu com algo que não é PDF nem ZIP; nada é gravado."""


def id_da_linha(valor: object) -> str:
    """O ``id_documento`` em texto; levanta :class:`IdDocumentoInvalidoError` quando não é só dígitos."""
    texto = texto_da_celula(valor) or ""
    if not _ID.fullmatch(texto):
        raise IdDocumentoInvalidoError(
            f"TJPR: id_documento {valor!r} não é um id do portal, só com dígitos. Ao ler a tabela de um "
            'CSV, use dtype={"id_documento": str}: como número decimal, o id longo perde os últimos dígitos.'
        )
    return texto


def arquivo_no_destino(pasta: Path, id_documento: str) -> Path | None:
    """O PDF ou ZIP da decisão já baixado em ``pasta``."""
    candidatos = (pasta / f"{id_documento}{extensao}" for extensao in (".pdf", ".zip"))
    return next((destino for destino in candidatos if arquivo_ja_baixado(destino)), None)


def url_do_arquivo(resp: requests.Response, id_documento: str) -> str:
    """O endereço do arquivo na página da decisão, que o portal cifra e gera a cada pedido.

    Raises:
        ArquivoIndisponivelError: A página não traz o link.
        PaginaInesperadaError: A resposta não é a página de decisões do
            portal, ou é a de outra decisão, cujo arquivo ficaria gravado com
            o id pedido.
    """
    html = resp.text
    if set(_DECISAO_RE.findall(html)) - {id_documento} or "registro(s) encontrado(s)" not in html:
        raise PaginaInesperadaError(
            f"TJPR: o portal respondeu ao id_documento {id_documento} com outra página, que não é a da decisão.",
            tribunal="TJPR",
            etapa="baixar_acordao",
            url=resp.url,
        )
    link = _ARQUIVO_RE.search(html)
    if link is None:
        raise ArquivoIndisponivelError(id_documento)
    return urljoin(DECISAO_URL, html_lib.unescape(link.group(1)))


def extensao_do_arquivo(resp: requests.Response) -> str:
    """``.pdf`` ou ``.zip``, pelo começo do conteúdo; levanta :class:`ArquivoInesperadoError` com outro."""
    if tem_cabecalho_pdf(resp.content):
        return ".pdf"
    if resp.content.startswith(b"PK\x03\x04"):
        return ".zip"
    raise ArquivoInesperadoError(mensagem_sem_pdf("O TJPR", resp))


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("id_documento",),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de acórdão",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "id_documento"),
    sinal_nao_encontrado=_SEM_ARQUIVO,
)
