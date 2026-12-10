"""Funcoes de download para o agregador PDPJ.

A API ``api-processo-integracao.data-lake.pdpj.jus.br/processo-api/api/v1``
e um conjunto de endpoints REST GET autenticados via JWT
(``Authorization: Bearer <token>``). Cada chamada devolve JSON estruturado
ou, no caso de ``/documentos/{id}/texto``, ``text/plain`` em UTF-8.

Os ``fetch_*`` recebem ``request_fn``, o ``HTTPScraper._request_with_retry``
ligado do :class:`~juscraper.aggregators.pdpj.client.PdpjScraper`, e escolhem
o perfil da chamada (``"listagem"`` ou ``"documento"``); timeout, tentativas e
status retentáveis vêm do perfil, e por isso nenhuma chamada passa
``timeout=``, que venceria o perfil. Nenhum ``fetch_*`` devolve ``None`` por
falha: o erro sobe para o cliente, que decide entre linha de falha e erro.
Resposta 200 cujo corpo não tem a forma esperada levanta
:class:`~juscraper.core.exceptions.InvalidJSONResponseError`.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from itertools import chain
from typing import TYPE_CHECKING, Any, cast

import pandas as pd
import requests

from ...core.exceptions import ColetaParcialError, InvalidJSONResponseError
from ...core.failures import (
    descrever_erro,
    e_status,
    falha_propaga,
    falha_vira_linha,
    motivo_falha_ou_inesperada,
    repetir_resolve,
)
from ...core.http import RequestFn
from ...core.intervalo import IntervaloEntrePedidos
from ...core.parse_utils import corpo_json_objeto, exigir_json, tabela
from ...utils.pagination import ColetaPorCursor, Paginas, exigir_avanco_do_cursor, maior_pagina, pagina_pedida
from .parse import COLUNAS_PESQUISA, parse_pesquisa_response

if TYPE_CHECKING:
    from ...utils.pagination.retomada import Retomada

logger = logging.getLogger(__name__)

# Base URL completa da API DATALAKE - API Processos.
BASE_URL = "https://api-processo-integracao.data-lake.pdpj.jus.br/processo-api/api/v1"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

PERFIL_LISTAGEM = "listagem"
PERFIL_DOCUMENTO = "documento"

STATUS_SEM_REGISTRO = 404
"""Resposta da API a processo inexistente nos endpoints por processo, e à
``pesquisa`` sem resultado ("Não foram encontrados registros")."""


_MENSAGEM_SEM_REGISTRO = "encontrados registros"
"""Trecho da ``message`` do 404 da ``pesquisa``, "Não foram encontrados registros"."""


def _e_sem_registro(exc: requests.HTTPError) -> bool:
    """Diz se o erro é o 404 da ``pesquisa`` com o corpo medido, ``{code, message}``.

    O corpo decide, e não só o status: um 404 de roteamento (URL base errada,
    gateway, página HTML) viraria busca vazia na ``pesquisa`` e processo
    ausente na confirmação do 500.
    """
    # ``exc.response is None`` já sai ``False`` em ``e_status``; o teste repetido só estreita o tipo para o mypy.
    if not e_status(exc, STATUS_SEM_REGISTRO) or exc.response is None:
        return False
    mensagem = corpo_json_objeto(exc.response).get("message")
    return isinstance(mensagem, str) and _MENSAGEM_SEM_REGISTRO in mensagem.lower()


def fetch_processo_existe(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> bool:
    """Indica se o processo existe na base do Data Lake (endpoint ``/existe``).

    Raises:
        InvalidJSONResponseError: Quando o corpo não é JSON, ou é JSON que não
            é ``true`` nem ``false``.
    """
    url = f"{base_url}/processos/{numero_processo}/existe"
    response = request_fn("GET", url, perfil=PERFIL_LISTAGEM)
    return exigir_json(response, bool)


def fetch_processo_detalhes(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> list[dict[str, Any]]:
    """Recupera os detalhes do processo. A API responde com **lista** de tramitacoes.

    Lista vazia é o processo que a API não encontrou. Um objeto no lugar da
    lista, ou item da lista que não é objeto, é forma errada, e não um
    processo único: aceitá-lo escondia uma mudança de contrato da API.
    """
    url = f"{base_url}/processos/{numero_processo}"
    response = request_fn("GET", url, perfil=PERFIL_LISTAGEM)
    detalhes: list[dict[str, Any]] = exigir_json(response, list)
    if not all(isinstance(item, dict) for item in detalhes):
        raise InvalidJSONResponseError.fora_da_forma(response)
    return detalhes


def _fetch_objeto(request_fn: RequestFn, url: str) -> dict[str, Any]:
    response = request_fn("GET", url, perfil=PERFIL_LISTAGEM)
    return exigir_json(response, dict)


def fetch_processo_documentos(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> dict[str, Any]:
    """Recupera a lista de documentos do processo."""
    return _fetch_objeto(request_fn, f"{base_url}/processos/{numero_processo}/documentos")


def fetch_processo_movimentos(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> dict[str, Any]:
    """Recupera a lista de movimentos do processo."""
    return _fetch_objeto(request_fn, f"{base_url}/processos/{numero_processo}/movimentos")


def fetch_processo_partes(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> dict[str, Any]:
    """Recupera a lista de partes do processo."""
    return _fetch_objeto(request_fn, f"{base_url}/processos/{numero_processo}/partes")


def fetch_documento_texto(
    request_fn: RequestFn,
    numero_processo: str,
    id_documento: str,
    *,
    base_url: str = BASE_URL,
) -> str:
    """Recupera o texto bruto de um documento (UTF-8)."""
    url = f"{base_url}/processos/{numero_processo}/documentos/{id_documento}/texto"
    response = request_fn("GET", url, perfil=PERFIL_DOCUMENTO)
    try:
        return response.content.decode("utf-8")
    except UnicodeDecodeError:
        logger.warning(
            "Decodificacao UTF-8 falhou para doc %s do processo %s. Usando response.text.",
            id_documento, numero_processo,
        )
        return response.text


def fetch_documento_binario(
    request_fn: RequestFn,
    numero_processo: str,
    id_documento: str,
    *,
    base_url: str = BASE_URL,
) -> bytes:
    """Recupera o binario do documento (HTML, PDF, imagem etc)."""
    url = f"{base_url}/processos/{numero_processo}/documentos/{id_documento}/binario"
    response = request_fn("GET", url, perfil=PERFIL_DOCUMENTO)
    return response.content


def levantar_parcial_da_pesquisa(rows: list[dict[str, Any]], pagina: int, exc: Exception) -> None:
    """Levanta o ``ColetaParcialError`` da falha da ``pagina`` da ``pesquisa``, se já há linhas lidas.

    Sem linhas, ou com a falha que repetir não resolve
    (:func:`~juscraper.core.failures.repetir_resolve`: o 401, a falha do SSO,
    ``ImportError``), volta sem levantar, e quem chamou relança ``exc``. O cursor não
    conhece o total, e a página que falhou pode ser de passagem: a mensagem diz
    só de onde faltam as pedidas.

    Raises:
        ColetaParcialError: Com ``rows``, que vão no ``resultado``.
    """
    if rows and repetir_resolve(exc):
        raise ColetaParcialError(
            f"PDPJ: a página {pagina} da pesquisa falhou ({descrever_erro(exc)}), e a busca parou. "
            f"As {len(rows)} linha(s) lidas antes estão no atributo .resultado do erro; "
            f"faltam as pedidas da {pagina} em diante.",
            resultado=pd.DataFrame(rows),
            falhas=[(None, None, exc)],
        ) from exc


def fetch_pesquisa(
    request_fn: RequestFn,
    params: dict[str, Any],
    *,
    base_url: str = BASE_URL,
) -> dict[str, Any] | None:
    """Pesquisa profunda em ``/processos`` (paginacao via ``searchAfter``).

    Devolve ``None`` quando a API responde :data:`STATUS_SEM_REGISTRO` com a
    mensagem "Não foram encontrados registros", a forma que ela usa para a
    página seguinte à última com dados e para a busca sem resultado; outro
    erro sobe, inclusive o 404 sem essa mensagem. A página vazia em 200, descrita
    abaixo, continua aceita.

    O objeto precisa trazer ``content`` como lista: sem ela, o laço da
    ``pesquisa`` leria uma página vazia e encerraria a coleta em silêncio.
    A exceção é ``content: null`` com ``numberOfElements`` inteiro igual a 0 (não ``false`` nem ``0.0``), que vira
    lista vazia. A API manda ``searchAfter`` preenchido até na última página,
    então toda coleta sem limite pede uma página terminal vazia, e o mesmo
    endpoint serializa outras listas vazias como ``null``. Exigir o zero
    explícito mantém a proteção: uma página com ``null`` que não se declara
    vazia continua sendo forma errada.
    """
    try:
        response = request_fn("GET", f"{base_url}/processos", params=params, perfil=PERFIL_LISTAGEM)
    except requests.HTTPError as exc:
        if _e_sem_registro(exc):
            return None
        raise
    data: dict[str, Any] = exigir_json(response, dict)
    content = data.get("content")
    elementos = data.get("numberOfElements")
    # ``false`` e ``0.0`` também são ``== 0``, e ``bool`` herda de ``int``; a
    # chave ``content`` tem de estar presente, com ``null``.
    zero = isinstance(elementos, int) and not isinstance(elementos, bool) and elementos == 0
    if "content" in data and content is None and zero:
        return {**data, "content": []}
    if not isinstance(content, list):
        raise InvalidJSONResponseError.fora_da_forma(response)
    return data


def ler_pagina_da_pesquisa(
    request_fn: RequestFn,
    base_params: dict[str, Any],
    search_after: list[Any] | None,
    pagina: int,
    *,
    base_url: str = BASE_URL,
) -> tuple[list[dict[str, Any]], list[Any] | None, int | None] | None:
    """Linhas, cursor e total de uma página da ``pesquisa``; ``None`` no 404 sem registros.

    Raises:
        PaginaInesperadaError: Quando a página com linhas devolve o cursor
            que recebeu (:func:`~juscraper.utils.pagination.exigir_avanco_do_cursor`);
            a página vazia encerra a coleta, com qualquer cursor.
    """
    params = dict(base_params)
    if search_after is not None:
        # API espera searchAfter como string CSV: timestamp,id
        params["searchAfter"] = ",".join(str(v) for v in search_after)
    data = fetch_pesquisa(request_fn, params, base_url=base_url)
    if data is None:
        return None
    page_rows, proximo, total = parse_pesquisa_response(data)
    exigir_avanco_do_cursor(search_after, proximo if page_rows else None, tribunal="PDPJ", pagina=pagina)
    return page_rows, proximo, total


def paginar_pesquisa(
    ler_pagina: Callable[[list[Any] | None, int], tuple[list[dict[str, Any]], list[Any] | None, int | None] | None],
    permitidas: Paginas | None,
    retomada: Retomada | None = None,
    *,
    sleep_time: float = 0.0,
) -> list[dict[str, Any]]:
    """Segue o cursor ``searchAfter`` até a página vazia, o fim do cursor ou a maior página pedida.

    ``ler_pagina(search_after, pagina)`` é :func:`ler_pagina_da_pesquisa` com a
    requisição, os filtros e a URL do raspador.

    A API devolve em cada página o cursor da seguinte; as linhas de uma
    página entram só quando ela está em ``permitidas`` (``None`` = todas).
    A página seguinte à última com dados vem como 404 com ``{code, message}``
    ("Não foram encontrados registros"), e a página 1 da busca sem resultado
    também: os dois encerram a coleta com o que já foi lido. Outro status
    de erro levanta.

    A página que devolve o mesmo ``searchAfter`` que recebeu levanta
    ``PaginaInesperadaError`` (:func:`~juscraper.utils.pagination.exigir_avanco_do_cursor`):
    é o cursor que não avançou, e sem ``paginas`` a coleta repetiria a
    mesma página sem fim.

    Com ``retomada`` (unidade ``cursor``), cada página vai para a pasta
    com o cursor da seguinte (a não pedida, sem linhas, só pelo cursor), e
    a coleta começa depois da última gravada (:meth:`Retomada.retomar_cursor`);
    o fim do cursor conclui a pasta, que não é pedida de novo. O total da
    primeira resposta de cada sessão vai para :meth:`Retomada.observar`,
    que avisa quando mudou. As linhas ficam na pasta, e o retorno, vazio.

    Raises:
        ColetaParcialError: Quando uma página falha depois de linhas lidas
            (ver :meth:`PdpjScraper.pesquisa`).
        Exception: A falha da página antes de linhas lidas sobe como veio.
    """
    coleta: ColetaPorCursor[list[dict[str, Any]]] = ColetaPorCursor(
        retomada, lambda linhas: tabela(linhas or [], COLUNAS_PESQUISA),
        ate=None if permitidas is None else maior_pagina(permitidas),
    )
    intervalo = IntervaloEntrePedidos()
    while coleta.por_pedir:
        pagina = coleta.unidade
        try:
            with intervalo.pedido(sleep_time):
                lida = ler_pagina(cast("list[Any] | None", coleta.cursor), pagina)
        except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
            levantar_parcial_da_pesquisa(list(chain.from_iterable(coleta.guardadas)), pagina, exc)
            raise
        if lida is None:
            break
        page_rows, search_after, total = lida
        coleta.observar(0, total)
        coleta.guardar(page_rows if pagina_pedida(permitidas, pagina) else [], search_after or None)
        if not search_after or not page_rows or not coleta.por_pedir:
            break
    coleta.concluir()
    return list(chain.from_iterable(coleta.guardadas))


# O data lake responde 500, e não 404, nos endpoints por processo quando o
# processo não está no índice dele; a ``pesquisa`` por ``numeroProcesso``
# responde 404 ao mesmo processo. Medido em campo nas duas direções: todo
# processo que deu 404 na ``pesquisa`` deu 500 nos endpoints, e nenhum que deu
# 200 na ``pesquisa`` ficou sem resposta. O 500 sozinho não distingue ausência
# de pane, e a ``pesquisa`` sozinha nunca marca ausência.
_STATUS_A_CONFIRMAR = 500


class ProcessoAusenteError(Exception):
    """O endpoint do processo respondeu 500 e a ``pesquisa`` por número, 404."""


def pesquisa_sem_registro(request_fn: RequestFn, numero_processo: str, *, base_url: str = BASE_URL) -> bool:
    """Diz se a ``pesquisa`` por ``numeroProcesso`` responde 404, numa tentativa só.

    Uma tentativa porque a pesquisa serve só de sinal: se ela falhar por outro
    motivo, o processo segue as tentativas do próprio perfil, e retentar a
    pesquisa atrasaria esse caminho. A falha que não vira linha na matriz de
    falhas (o 401, o bloqueio, ``ImportError``) sobe, para o lote do processo.
    """
    uma_tentativa = partial(request_fn, max_retries=1)
    try:
        return fetch_pesquisa(uma_tentativa, {"numeroProcesso": numero_processo}, base_url=base_url) is None
    except Exception as exc:
        if not falha_vira_linha(exc):
            raise
        return False


def confirmador_de_ausencia(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> Callable[[requests.Response], None]:
    """Gancho ``on_response`` que confirma o primeiro 500 do processo pela ``pesquisa``.

    O core chama o gancho em cada resposta, antes de decidir se retenta, e a
    exceção que ele levanta propaga sem novas tentativas. Só o primeiro 500 de
    uma chamada dispara a pesquisa; os seguintes, depois de ela não confirmar a
    ausência, seguem o perfil. ``request_fn`` faz a pesquisa e não pode levar o
    próprio gancho.

    Raises:
        ProcessoAusenteError: Quando a pesquisa responde 404.
    """
    pendente = True

    def gancho(resposta: requests.Response) -> None:
        nonlocal pendente
        if not pendente or resposta.status_code != _STATUS_A_CONFIRMAR:
            return
        pendente = False
        if pesquisa_sem_registro(request_fn, numero_processo, base_url=base_url):
            raise ProcessoAusenteError(numero_processo)

    return gancho


def _contagem(data: object) -> int | None:
    """Extrai o total das formas aceitas, ``42`` ou ``{"total": 42}``, inteiro não negativo."""
    if isinstance(data, dict):
        data = data.get("total")
    # ``bool`` herda de ``int``: ``true`` não é contagem.
    if isinstance(data, int) and not isinstance(data, bool) and data >= 0:
        return data
    return None


def fetch_contar(
    request_fn: RequestFn,
    params: dict[str, Any],
    *,
    base_url: str = BASE_URL,
) -> int:
    """Total de processos que casam com ``params`` (``/processos:contar``).

    Raises:
        InvalidJSONResponseError: Quando o corpo não é JSON, ou é JSON que não
            traz um inteiro.
    """
    response = request_fn("GET", f"{base_url}/processos:contar", params=params, perfil=PERFIL_LISTAGEM)
    total = _contagem(exigir_json(response))
    if total is None:
        raise InvalidJSONResponseError.fora_da_forma(response)
    return total


def buscar_conteudo(
    buscar: Callable[..., Any],
    request_fn: RequestFn,
    cnj_limpo: str,
    id_documento: str,
    base_url: str,
) -> tuple[Any, str | None]:
    """Busca texto ou binario; devolve ``(conteudo, None)`` ou ``(None, motivo)``.

    O destino da falha sai da matriz de falhas (``destino_da_falha``): o
    401, a falha do SSO e o ``ImportError`` propagam; o resto vira o motivo
    (``motivo_falha_ou_inesperada``), e o do bloqueio encerra o lote. Uma
    resposta 200 com corpo vazio chega como ``""`` ou ``b""`` e não é falha.
    """
    try:
        return buscar(request_fn, cnj_limpo, id_documento, base_url=base_url), None
    except Exception as exc:
        if falha_propaga(exc):
            raise
        return None, motivo_falha_ou_inesperada(exc)
