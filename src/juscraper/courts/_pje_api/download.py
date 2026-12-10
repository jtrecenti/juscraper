"""Camada HTTP da consulta pública do PJe que consome a API JSON ``/v1``.

A consulta pública nova do PJe é uma aplicação Angular que consome uma API
JSON. O TRF1 e o TRF3, nos dois graus, usam a mesma API; muda a raiz de cada
instalação, descrita por :class:`AplicacaoPJe`. Todas as rotas são
``GET`` e respondem no envelope
``{"status", "code", "messages", "result", "pageInfo"}``.

Uma consulta por CNJ faz estas requisições:

1. ``/v1/processos?page=0&numeroProcesso=<CNJ formatado>`` devolve a lista de
   processos com o ``idProcesso``, um token opaco que identifica o processo
   nas rotas seguintes.
2. ``/v1/processos/<id>/dados`` traz os metadados (classe, assunto, órgão).
3. ``poloAtivo``, ``poloPassivo``, ``outrosInteressados``, ``movimentacoes`` e
   ``documentos`` são paginados. O parâmetro ``page`` é 0-based, enquanto
   ``pageInfo.current`` e ``pageInfo.last`` são 1-based: ``page=0`` devolve
   ``current=1``, e a última página é ``page=last-1``.

O token muda a cada busca, mas continua válido em outra sessão, então o
download das peças não precisa repetir a busca.

A aplicação do TRF3 envia em toda chamada o cabeçalho ``x-pagina-origem`` com
a URL da tela que fez a chamada; :func:`build_pagina_origem_headers` o
reproduz quando a instalação declara ``origem_url``. A do TRF1 não envia.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, TypeGuard

import requests

from ...core.anti_bot import BROWSER_HEADERS, guarda_akamai
from ...core.download import RespostaSemPdfError, tem_cabecalho_pdf
from ...core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from ...core.failures import falha_vira_linha, motivo_falha_ou_inesperada
from ...core.http import RequestFn
from ...core.intervalo import IntervaloEntrePedidos
from ...core.parse_utils import exigir_json
from ...utils.pagination import ConferenciaDePaginas, RespostaJson, contagem_json


@dataclass(frozen=True)
class AplicacaoPJe:
    """Uma instalação da consulta pública: sigla do tribunal e raízes da API e da tela."""

    #: Sigla usada nas mensagens de erro e no logger (``juscraper.<sigla>``).
    tribunal: str
    #: Raiz sob a qual ficam as rotas ``/v1/...``, sem barra no fim.
    api_url: str
    #: Raiz da tela que vai no cabeçalho ``x-pagina-origem``; ``None`` quando a
    #: aplicação não manda esse cabeçalho.
    origem_url: str | None = None
    #: Se a API só responde a TLS de navegador. O raspador monta para ela o
    #: transporte de :mod:`juscraper.core.tls_navegador` (extra ``juscraper[tls]``).
    tls_navegador: bool = False

    @property
    def logger(self) -> logging.Logger:
        """Logger do tribunal, ``juscraper.<sigla em minúsculas>``."""
        return logging.getLogger(f"juscraper.{self.tribunal.lower()}")


PROCESSOS_PATH = "/v1/processos"
DOCUMENTOS_PATH = "/v1/documentos"

# Alfabeto dos tokens opacos da API (``idProcesso`` e ``id`` dos documentos)
# observado nos samples: base64 para URL, sem ``=``. Os dois tokens vêm do
# servidor e entram em URL; o do documento vira também nome de arquivo. Aceitar
# ``/`` ou ``.`` deixaria uma resposta com ``../`` ou caminho absoluto gravar
# fora do diretório do processo ou desviar a requisição para outra rota. O
# teto de comprimento existe pelo nome de arquivo: os tokens observados têm de
# 64 a 68 caracteres, e ``<token>.pdf`` acima de 255 bytes é recusado pelo
# sistema de arquivos na hora de gravar, depois de a peça já ter sido baixada.
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{1,200}")


def token_valido(valor: object) -> TypeGuard[str]:
    """Diz se ``valor`` é um token da API (``idProcesso`` ou ``id`` de documento) seguro para URL e arquivo."""
    return isinstance(valor, str) and _TOKEN_RE.fullmatch(valor) is not None


#: Recursos paginados de um processo, na ordem em que são baixados. As chaves
#: são os nomes das rotas e também as chaves do dicionário bruto devolvido por
#: :func:`baixar_processo`.
RECURSOS_PAGINADOS: tuple[str, ...] = (
    "poloAtivo",
    "poloPassivo",
    "outrosInteressados",
    "movimentacoes",
    "documentos",
)

# Cabeçalhos de uma chamada XHR do navegador. Os de navegação de página
# (``Upgrade-Insecure-Requests``, ``Sec-Fetch-User``) saem, e os ``Sec-Fetch-*``
# passam a descrever uma chamada ``cors`` da própria origem, como faz o Chrome
# ao executar a aplicação Angular.
API_HEADERS: dict[str, str] = {
    **{
        chave: valor
        for chave, valor in BROWSER_HEADERS.items()
        if chave not in ("Upgrade-Insecure-Requests", "Sec-Fetch-User")
    },
    "Accept": "application/json, text/plain, */*",
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
}


def build_pagina_origem_headers(app: AplicacaoPJe, rota: str) -> dict[str, str]:
    """Monta o cabeçalho ``x-pagina-origem`` que a aplicação envia em toda chamada.

    ``rota`` é a rota da tela que dispara a chamada: ``"/"`` para a busca,
    ``"/processo/<id>"`` para o detalhe. Sem ``origem_url``, devolve ``{}``.
    """
    if app.origem_url is None:
        return {}
    return {"x-pagina-origem": f"{app.origem_url}{rota}", "Referer": f"{app.origem_url}{rota}"}


def build_busca_params(numero_processo: str, page: int = 0) -> dict[str, Any]:
    """Monta a query string da busca por número de processo.

    ``numero_processo`` vai com máscara (``NNNNNNN-DD.AAAA.J.TR.OOOO``), como a
    aplicação envia.
    """
    return {"page": page, "numeroProcesso": numero_processo}


def busca_url(api_url: str) -> str:
    """URL da busca de processos."""
    return f"{api_url}{PROCESSOS_PATH}"


def recurso_url(api_url: str, id_processo: str, recurso: str) -> str:
    """URL de um recurso do processo (``dados`` ou um de :data:`RECURSOS_PAGINADOS`)."""
    return f"{api_url}{PROCESSOS_PATH}/{id_processo}/{recurso}"


def documento_download_url(api_url: str, id_documento: str) -> str:
    """URL que devolve o PDF de um documento do processo."""
    return f"{api_url}{DOCUMENTOS_PATH}/{id_documento}/download"


def guarda_anti_bot(resp: requests.Response, tribunal: str) -> None:
    """Levanta :class:`BotChallengeBlockedError` no 403 do anti-bot da frente da API.

    Reconhece o ``Access Denied`` e a página do sensor de bot do Akamai (TRF3),
    por :func:`~juscraper.core.anti_bot.guarda_akamai`, e o desafio do
    Cloudflare (2º grau do TRF1), que vem com o cabeçalho
    ``cf-mitigated: challenge`` e a página "Just a moment...". O cabeçalho
    vale em qualquer status: o Cloudflare também desafia com 503. Um 403 com
    outro corpo segue para o retry do ``HTTPScraper``.
    """
    guarda_akamai(resp, tribunal)
    # Só a família _pje_api fala com o Cloudflare hoje; com um segundo portal, o
    # predicado do cabeçalho sobe para o core, ao lado de core/anti_bot.py.
    if resp.headers.get("cf-mitigated") == "challenge":
        raise BotChallengeBlockedError(tribunal, resp.url)


def _get_json(
    request_fn: RequestFn,
    app: AplicacaoPJe,
    url: str,
    *,
    rota: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Faz um ``GET`` na API e devolve o envelope JSON.

    Raises:
        BotChallengeBlockedError: 403 do anti-bot (:func:`guarda_anti_bot`).
        ValueError: Envelope com ``status`` diferente de ``"ok"``.
    """
    resp = request_fn(
        "GET",
        url,
        params=params,
        headers=build_pagina_origem_headers(app, rota),
        perfil="api",
        on_response=lambda r: guarda_anti_bot(r, app.tribunal),
    )
    data: dict[str, Any] = exigir_json(resp, dict)
    if data.get("status") != "ok":
        raise ValueError(f"{app.tribunal}: resposta da API com status {data.get('status')!r} em {url}: {data}")
    return data


def buscar_processo(request_fn: RequestFn, app: AplicacaoPJe, numero_processo: str) -> dict[str, Any]:
    """Busca o processo pelo número e devolve o envelope da busca."""
    return _get_json(request_fn, app, busca_url(app.api_url), rota="/", params=build_busca_params(numero_processo))


def baixar_recurso_paginado(
    request_fn: RequestFn,
    app: AplicacaoPJe,
    id_processo: str,
    recurso: str,
    *,
    sleep_time: float = 0.0,
) -> list[dict[str, Any]]:
    """Baixa todas as páginas de um recurso paginado do processo.

    Devolve a lista dos envelopes, uma entrada por página. A primeira página
    informa em ``pageInfo`` o total de itens (``count``), o tamanho da página
    (``size``) e a última página (``last``, 1-based); as demais são pedidas
    com ``page`` 0-based, de ``1`` a ``last - 1``. Cada página é conferida
    (:func:`_paginacao`): ao menos um item dentro do total, sem repetir outra.

    Raises:
        PaginaInesperadaError: ``pageInfo`` sem a contagem ou incoerente, ou
            página que vem sem itens dentro do total ou repete outra.
    """
    url = recurso_url(app.api_url, id_processo, recurso)
    rota = f"/processo/{id_processo}"
    intervalo = IntervaloEntrePedidos()  # entre as páginas do recurso: a conferência de cada uma abate da espera
    with intervalo.pedido(sleep_time):
        primeira = _get_json(request_fn, app, url, rota=rota, params={"page": 0})
    n_pags, conferencia = _paginacao(app.tribunal, primeira, recurso, url)
    paginas = [primeira]
    for page in range(1, n_pags):
        with intervalo.pedido(sleep_time):
            envelope = _get_json(request_fn, app, url, rota=rota, params={"page": page})
        _conferir(conferencia, page + 1, envelope, url)
        paginas.append(envelope)
    return paginas


# Onde o envelope traz o total (``pageInfo.count``) e os itens (``result``). O item inteiro identifica a
# linha: os recursos não têm um id comum.
_RESPOSTA = RespostaJson(
    ("pageInfo", "count"), ("result",), lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False)
)


def _conferir(conferencia: ConferenciaDePaginas, pagina: int, envelope: dict[str, Any], url: str) -> None:
    """Confere a página (1-based) do recurso: lista de itens, ao menos um dentro do total, sem repetir outra."""
    conferencia.conferir_itens(pagina, _RESPOSTA.itens_da_pagina(envelope), url=url)


def _paginacao(
    tribunal: str, primeira: dict[str, Any], recurso: str, url: str
) -> tuple[int, ConferenciaDePaginas]:
    """O total de páginas do recurso, pelo ``pageInfo`` da primeira página, e a conferência delas.

    ``count`` é a fonte do total, conferido com ``last``. A API informa
    ``last`` 0 na lista vazia (``count`` 0), em que a página já baixada é a
    única. A primeira página sai conferida.

    Raises:
        PaginaInesperadaError: ``count``, ``size`` ou ``last`` ausente (ou
            ``size`` 0), ``last`` diferente do total da conta, primeira
            página sem itens com ``count`` positivo ou, com mais de uma
            página, sem ``size`` itens.
    """
    tamanho = contagem_json(primeira, "pageInfo", "size")
    ultima = contagem_json(primeira, "pageInfo", "last")
    if not tamanho or ultima is None:
        raise PaginaInesperadaError(
            f"{tribunal}: o pageInfo de {recurso} não traz size e last em {url}: {primeira.get('pageInfo')!r}",
            tribunal=tribunal,
            etapa="contagem",
            url=url,
        )
    contagem = _RESPOSTA.contagem(
        primeira,
        resultados_por_pagina=tamanho,
        totais_links=() if ultima == 0 == _RESPOSTA.n_resultados(primeira) else (ultima,),
        tribunal=tribunal,
    )
    conferencia = ConferenciaDePaginas(
        tribunal,
        n_pags=contagem.n_pags,
        n_resultados=contagem.n_resultados,
        itens=recurso,
        resultados_por_pagina=contagem.resultados_por_pagina,
    )
    _conferir(conferencia, 1, primeira, url)
    return contagem.n_pags, conferencia


def _escolher_processo(app: AplicacaoPJe, busca: dict[str, Any], numero_processo: str) -> dict[str, Any] | None:
    """Escolhe, entre os resultados da busca, o processo com o número pedido.

    A busca por número devolve no máximo um processo nos casos observados; a
    conferência pelo número evita aceitar um resultado de outro processo se a
    API passar a fazer busca aproximada. Se mais de um resultado tiver o
    número pedido, fica o primeiro e os demais são descartados com aviso no
    log: a saída tem uma linha por CNJ, e o aviso é o que permite notar que a
    consulta pública tinha mais de um processo para aquele número.

    Raises:
        PaginaInesperadaError: Envelope sem a lista ``result``, que não pode
            ser lido como busca sem resultado.
    """
    resultados = _RESPOSTA.lista(busca)
    if resultados is None:
        raise PaginaInesperadaError(
            f"{app.tribunal}: a busca de {numero_processo} veio sem a lista de processos: {busca!r}",
            tribunal=app.tribunal,
            etapa="busca",
        )
    iguais = [item for item in resultados if item.get("numeroProcesso") == numero_processo]
    if len(iguais) > 1:
        app.logger.warning(
            "%s: a busca de %s devolveu %d processos com esse número; só o primeiro é consultado",
            app.tribunal,
            numero_processo,
            len(iguais),
        )
    return iguais[0] if iguais else None


FALHAS_DOS_RECURSOS = "falhas_recursos"
"""Chave do bruto de :func:`baixar_processo` com o motivo de cada recurso paginado que falhou."""


def baixar_processo(
    request_fn: RequestFn,
    app: AplicacaoPJe,
    numero_processo: str,
    *,
    sleep_time: float = 0.0,
) -> dict[str, Any] | None:
    """Baixa os envelopes brutos de um processo, ou ``None`` se a busca não o achar.

    O dicionário devolvido tem as chaves ``"busca"`` (item da busca),
    ``"dados"`` (envelope de ``/dados``) e uma chave por recurso de
    :data:`RECURSOS_PAGINADOS`, com a lista de envelopes de cada página.

    Um recurso paginado cuja falha vira linha na matriz de falhas
    (:func:`~juscraper.core.failures.destino_da_falha`: erro HTTP depois das
    tentativas, rede, página fora do formato) fica ``None``, e o resto do
    processo segue; o motivo vai para ``bruto[FALHAS_DOS_RECURSOS]``
    (``{recurso: motivo}``), e o processo sai com os dados que vieram e esse
    motivo em ``motivo_falha`` (:func:`motivo_dos_recursos`), o que faz a
    ``retomada`` pedi-lo de novo. A API do TRF3 responde 500 de forma
    reproduzível ao ``poloPassivo`` de alguns mandados de segurança, e
    perder o processo inteiro por isso descartaria dados que vieram certos.
    O 401 e o ``ImportError`` propagam, e o bloqueio encerra o lote. Erro em
    ``/dados`` continua derrubando o processo.

    Raises:
        ValueError: ``idProcesso`` ausente ou recusado por
            :func:`token_valido`; nenhuma requisição de detalhe é feita.
        Exception: A falha de um recurso paginado que não vira linha na
            matriz de falhas (a que propaga, o bloqueio), como veio.
    """
    busca = buscar_processo(request_fn, app, numero_processo)
    item = _escolher_processo(app, busca, numero_processo)
    if item is None:
        return None
    id_processo = item.get("idProcesso")
    if not token_valido(id_processo):
        raise ValueError(f"{app.tribunal}: idProcesso inválido na busca de {numero_processo}: {id_processo!r}")
    bruto: dict[str, Any] = {"busca": item}
    bruto["dados"] = _get_json(
        request_fn, app, recurso_url(app.api_url, id_processo, "dados"), rota=f"/processo/{id_processo}"
    )
    for recurso in RECURSOS_PAGINADOS:
        try:
            bruto[recurso] = baixar_recurso_paginado(request_fn, app, id_processo, recurso, sleep_time=sleep_time)
        except Exception as exc:
            if not falha_vira_linha(exc):
                raise
            app.logger.warning("%s: %s de %s falhou: %s", app.tribunal, recurso, numero_processo, exc)
            bruto[recurso] = None
            bruto.setdefault(FALHAS_DOS_RECURSOS, {})[recurso] = motivo_falha_ou_inesperada(exc)
    return bruto


def motivo_dos_recursos(bruto: dict[str, Any] | None) -> str | None:
    """O motivo do primeiro recurso paginado que falhou em ``bruto`` (:func:`baixar_processo`); ``None`` sem falha."""
    falhas = (bruto or {}).get(FALHAS_DOS_RECURSOS) or {}
    return next(iter(falhas.values()), None)


class PecaNaoPdfError(RespostaSemPdfError):
    """O documento pedido em :func:`baixar_documento` não veio em PDF; nada é gravado.

    A peça entra em ``pecas_falhas`` com ``motivo_falha`` ``nao_pdf``.
    """


def baixar_documento(
    request_fn: RequestFn,
    app: AplicacaoPJe,
    id_documento: str,
    id_processo: str,
) -> bytes:
    """Baixa o PDF de um documento do processo.

    A rota responde 415 sem ``Content-Type: application/json``, mesmo sendo
    ``GET``; a aplicação manda esse cabeçalho junto com ``Accept:
    application/pdf``. Documentos de texto (``binario=False``) e arquivos
    anexados (``binario=True``) saem em PDF pela mesma rota. A resposta é
    conferida pelo corpo (:func:`~juscraper.core.download.tem_cabecalho_pdf`),
    como nos demais downloads de PDF, e não pelo ``Content-Type``.

    Raises:
        BotChallengeBlockedError: 403 do anti-bot (:func:`guarda_anti_bot`).
        ValueError: Token recusado por :func:`token_valido`; nenhuma
            requisição é feita.
        PecaNaoPdfError: O corpo da resposta não é PDF (``nao_pdf``).
    """
    for nome, token in (("id_documento", id_documento), ("id_processo", id_processo)):
        if not token_valido(token):
            raise ValueError(f"{app.tribunal}: {nome} inválido: {token!r}")
    url = documento_download_url(app.api_url, id_documento)
    headers = {
        **build_pagina_origem_headers(app, f"/processo/{id_processo}"),
        "Content-Type": "application/json",
        "Accept": "application/pdf",
    }
    resp = request_fn(
        "GET", url, headers=headers, perfil="documento", on_response=lambda r: guarda_anti_bot(r, app.tribunal)
    )
    if not tem_cabecalho_pdf(resp.content):
        raise PecaNaoPdfError(
            f"{app.tribunal}: documento {id_documento} não veio em PDF "
            f"(Content-Type {resp.headers.get('Content-Type')!r}, começa por {resp.content[:60]!r})"
        )
    return resp.content
