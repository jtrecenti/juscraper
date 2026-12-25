"""Camada HTTP da consulta pública do PJe que consome a API JSON ``/v1`` (TRF1 e TRF3).

As rotas são ``GET`` e respondem no envelope ``{"status", "code", "messages",
"result", "pageInfo"}``. A busca por CNJ devolve o ``idProcesso``, token opaco
das rotas ``/dados`` e dos recursos paginados, válido também em outra sessão.
Nos recursos paginados, ``page`` é 0-based, e ``pageInfo.last`` é 1-based.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, TypeGuard

import requests

from ...core.anti_bot import BROWSER_HEADERS, guarda_akamai
from ...core.corpo_json import exigir_json
from ...core.download import RespostaSemPdfError, mensagem_sem_pdf, tem_cabecalho_pdf
from ...core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from ...core.failures import falha_vira_linha, motivo_falha_ou_inesperada
from ...core.http import RequestFn
from ...core.intervalo import IntervaloEntrePedidos
from ...utils.pagination import ConferenciaDePaginas, RespostaJson, contagem_json


@dataclass(frozen=True)
class AplicacaoPJe:
    """Uma instalação da consulta pública: sigla do tribunal e raízes da API e da tela."""

    #: Sigla usada nas mensagens de erro e no logger (``juscraper.<sigla>``).
    tribunal: str
    #: Raiz sob a qual ficam as rotas ``/v1/...``, sem barra no fim.
    api_url: str
    #: Raiz da tela que vai no cabeçalho ``x-pagina-origem`` (TRF3); ``None`` sem o cabeçalho (TRF1).
    origem_url: str | None = None
    #: Se a API só responde a TLS de navegador (extra ``juscraper[tls]``).
    tls_navegador: bool = False

    @property
    def logger(self) -> logging.Logger:
        """Logger do tribunal, ``juscraper.<sigla em minúsculas>``."""
        return logging.getLogger(f"juscraper.{self.tribunal.lower()}")


PROCESSOS_PATH = "/v1/processos"
DOCUMENTOS_PATH = "/v1/documentos"

# Alfabeto dos tokens da API (base64 para URL). O token entra em URL e em nome de
# arquivo: sem ``/`` e ``.``, não desvia a rota nem grava fora da pasta; o teto
# evita ``<token>.pdf`` acima dos 255 bytes do sistema de arquivos.
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{1,200}")


def token_valido(valor: object) -> TypeGuard[str]:
    """Diz se ``valor`` é um token da API (``idProcesso`` ou ``id`` de documento) seguro para URL e arquivo."""
    return isinstance(valor, str) and _TOKEN_RE.fullmatch(valor) is not None


#: Recursos paginados de um processo: nomes das rotas e chaves do bruto de :func:`baixar_processo`.
RECURSOS_PAGINADOS: tuple[str, ...] = (
    "poloAtivo",
    "poloPassivo",
    "outrosInteressados",
    "movimentacoes",
    "documentos",
)

# Cabeçalhos de uma chamada XHR ``cors`` da própria origem, como a da aplicação Angular no Chrome.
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
    """Cabeçalho ``x-pagina-origem`` da tela ``rota`` (``"/"`` ou ``"/processo/<id>"``); ``{}`` sem ``origem_url``."""
    if app.origem_url is None:
        return {}
    return {"x-pagina-origem": f"{app.origem_url}{rota}", "Referer": f"{app.origem_url}{rota}"}


def build_busca_params(numero_processo: str, page: int = 0) -> dict[str, Any]:
    """Query string da busca; ``numero_processo`` vai com máscara, como a aplicação envia."""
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
    """Levanta :class:`BotChallengeBlockedError` no bloqueio do anti-bot da frente da API.

    Reconhece o Akamai (TRF3) e o desafio do Cloudflare (2º grau do TRF1), pelo
    cabeçalho ``cf-mitigated: challenge`` em qualquer status, inclusive 503.
    """
    guarda_akamai(resp, tribunal)
    # Só a família _pje_api fala com o Cloudflare hoje; com um segundo portal, o
    # predicado do cabeçalho sobe para o core, ao lado de core/anti_bot.py.
    # Em 23/12/2026, o TRF1 desafiou o requests e não o curl_cffi, que o raspador
    # já usa: a saída do desafio com o TLS de navegador não foi conferida.
    if resp.headers.get("cf-mitigated") == "challenge":
        ray_id = resp.headers.get("cf-ray")
        mensagem = (
            f"O Cloudflare do {tribunal} respondeu com um desafio (HTTP {resp.status_code}) em {resp.url}. "
            "O desafio só se resolve num navegador que executa JavaScript, o que o raspador não faz. "
            "Aguarde alguns minutos ou troque de IP antes de tentar de novo, o que pode não bastar "
            "enquanto o Cloudflare desafiar essa conexão."
        )
        if ray_id:
            mensagem += f" Ray ID: {ray_id}."
        raise BotChallengeBlockedError(
            tribunal, resp.url, reference=ray_id, bot_manager="Cloudflare", mensagem=mensagem
        )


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
        BotChallengeBlockedError: Bloqueio do anti-bot.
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
    """Baixa e confere todas as páginas de um recurso paginado; devolve um envelope por página.

    Raises:
        PaginaInesperadaError: ``pageInfo`` incoerente, ou página vazia dentro do total ou repetida.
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
    """Total de páginas do recurso pelo ``pageInfo`` da primeira, e a conferência, já com ela.

    ``count`` dá o total, conferido com ``last``, que a API informa 0 na lista vazia.

    Raises:
        PaginaInesperadaError: ``pageInfo`` incompleto ou incoerente, ou primeira página fora da contagem.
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


def _processos_do_numero(app: AplicacaoPJe, busca: dict[str, Any], numero_processo: str) -> list[dict[str, Any]]:
    """Os resultados da busca com o número pedido.

    Conferir o número evita aceitar outro processo se a busca ficar aproximada.

    Raises:
        PaginaInesperadaError: Envelope sem a lista ``result``.
    """
    resultados = _RESPOSTA.lista(busca)
    if resultados is None:
        raise PaginaInesperadaError(
            f"{app.tribunal}: a busca de {numero_processo} veio sem a lista de processos: {busca!r}",
            tribunal=app.tribunal,
            etapa="busca",
        )
    return [item for item in resultados if item.get("numeroProcesso") == numero_processo]


def _escolher_processo(app: AplicacaoPJe, busca: dict[str, Any], numero_processo: str) -> dict[str, Any] | None:
    """O processo com o número pedido; com mais de um, o primeiro, com aviso no log.

    Raises:
        PaginaInesperadaError: Envelope sem a lista ``result``.
    """
    iguais = _processos_do_numero(app, busca, numero_processo)
    if len(iguais) > 1:
        app.logger.warning(
            "%s: a busca de %s devolveu %d processos com esse número; só o primeiro é consultado",
            app.tribunal,
            numero_processo,
            len(iguais),
        )
    return iguais[0] if iguais else None


def _baixar_dados(request_fn: RequestFn, app: AplicacaoPJe, item: dict[str, Any], numero: str) -> dict[str, Any]:
    """``{"busca": item, "dados": envelope de /dados}`` de um resultado da busca.

    Raises:
        ValueError: ``idProcesso`` ausente ou inválido.
    """
    id_processo = item.get("idProcesso")
    if not token_valido(id_processo):
        raise ValueError(f"{app.tribunal}: idProcesso inválido na busca de {numero}: {id_processo!r}")
    dados = _get_json(
        request_fn, app, recurso_url(app.api_url, id_processo, "dados"), rota=f"/processo/{id_processo}"
    )
    return {"busca": item, "dados": dados}


def baixar_dados_do_numero(
    request_fn: RequestFn, app: AplicacaoPJe, numero_processo: str, *, sleep_time: float = 0.0
) -> list[dict[str, Any]]:
    """A busca do número e o ``/dados`` de cada processo que o tem, sem partes, movimentações nem documentos.

    Devolve ``{"busca", "dados"}`` por processo, como em :func:`baixar_processo`; vazio se a busca não o achar.

    Raises:
        PaginaInesperadaError: Busca sem a lista ``result``.
        ValueError: ``idProcesso`` ausente ou inválido.
    """
    intervalo = IntervaloEntrePedidos()
    with intervalo.pedido(sleep_time):
        busca = buscar_processo(request_fn, app, numero_processo)
    brutos = []
    for item in _processos_do_numero(app, busca, numero_processo):
        with intervalo.pedido(sleep_time):
            brutos.append(_baixar_dados(request_fn, app, item, numero_processo))
    return brutos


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

    Devolve ``"busca"`` (item da busca), ``"dados"`` (envelope de ``/dados``) e
    os envelopes de cada recurso de :data:`RECURSOS_PAGINADOS`. Recurso cuja
    falha vira linha na matriz de falhas fica ``None``, com o motivo em
    ``bruto[FALHAS_DOS_RECURSOS]``, e o resto segue: a API do TRF3 responde 500
    ao ``poloPassivo`` de alguns mandados de segurança.

    Raises:
        ValueError: ``idProcesso`` ausente ou inválido.
        Exception: Falha de recurso paginado que não vira linha.
    """
    busca = buscar_processo(request_fn, app, numero_processo)
    item = _escolher_processo(app, busca, numero_processo)
    if item is None:
        return None
    bruto = _baixar_dados(request_fn, app, item, numero_processo)
    id_processo = item["idProcesso"]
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
    """O documento pedido não veio em PDF (``motivo_falha`` ``nao_pdf``); nada é gravado."""


def baixar_documento(
    request_fn: RequestFn,
    app: AplicacaoPJe,
    id_documento: str,
    id_processo: str,
) -> bytes:
    """Baixa o PDF de um documento do processo, de texto ou anexo.

    A rota responde 415 sem ``Content-Type: application/json``, mesmo em ``GET``.

    Raises:
        BotChallengeBlockedError: Bloqueio do anti-bot.
        ValueError: Token inválido; nenhuma requisição é feita.
        PecaNaoPdfError: O corpo da resposta não é PDF.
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
        raise PecaNaoPdfError(f"{app.tribunal}: documento {id_documento}: {mensagem_sem_pdf('a API', resp)}")
    return resp.content
