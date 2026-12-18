"""Functions for downloading specific data from the Datajud API."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import requests

from ...core.avisos import avisar
from ...core.failures import e_status
from ...core.parse_utils import exigir_json
from ...utils.cnj import clean_cnj
from ...utils.logging_cfg import redact_headers
from .mappings import TIPOS_MOVIMENTACAO

if TYPE_CHECKING:
    from .client import DatajudScraper
    from .schemas import InputContarProcessosDataJud, InputListarProcessosDataJud

logger = logging.getLogger(__name__)

# Quando a chamada falha com ``HTTP 504`` ou ``Timeout``, ``call_datajud_api``
# refaz a requisicao 1 unica vez com ``size`` reduzido pelo fator abaixo
# (``new_size = max(size // FALLBACK_DIVISOR, FALLBACK_MIN_SIZE)``). 504
# acontece quando o servidor demora mais que o timeout do gateway (~60s);
# uma reducao agressiva (4x, nao 2x) tem mais chance de passar na segunda
# tentativa, evitando a custosa cascata "5000 -> 2500 -> 1250" de 3
# tentativas perdidas.
FALLBACK_DIVISOR = 4
FALLBACK_MIN_SIZE = 100
FALLBACK_RETRY_STATUS = {504}

# Status que o perfil ``"busca"`` do ``DatajudScraper`` repete com espera, antes
# de qualquer fallback: o servidor pediu para tentar de novo mais tarde. O 429
# vem com ``es_rejected_execution_exception`` quando a fila de busca do cluster
# enche, sinal de sobrecarga e não da consulta. O 500 fica de fora, porque costuma ser erro da
# consulta, e o 504 tem o fallback de ``size`` acima.
STATUS_REPETIVEIS = frozenset({429, 502, 503})


def build_listar_processos_payload(
    inp: InputListarProcessosDataJud,
    *,
    numero_processo: str | list[str] | None,
    tamanho_pagina: int,
    search_after: list[Any] | None = None,
) -> dict[str, Any]:
    """Construir o body Elasticsearch para ``DatajudScraper.listar_processos``.

    Dois caminhos:

    1. **Amigavel** (``inp.query`` is ``None``): reune ``must_conditions`` na
       ordem canonica abaixo e monta ``query.bool.must`` (ou ``match_all``
       se nenhum filtro). A ordem importa — os contratos offline em
       ``tests/datajud/test_listar_processos_*_contract.py`` validam o body
       inteiro via ``json_params_matcher``.

       Ordem canonica das ``must_conditions``:

       1. ``numero_processo`` -> ``terms`` em ``numeroProcesso``
       2. ``ano_ajuizamento`` ou ``data_ajuizamento_inicio/fim`` -> ``bool.should``
          com 2 ``range`` em ``dataAjuizamento`` (ISO + compacto, refs #51).
          Mutuamente exclusivos no schema (validator); aqui ``ano_ajuizamento``
          tem precedencia se ambos chegarem.
       3. ``classe`` -> ``match`` em ``classe.codigo``
       4. ``assunto`` -> ``terms`` em ``assuntos.codigo``
       5. ``movimentos_codigo`` -> ``terms`` em ``movimentos.codigo``
       6. ``orgao_julgador`` -> ``match_phrase`` em ``orgaoJulgador.nome``

    2. **Override** (``inp.query`` is not ``None``): bypassa toda a montagem de
       ``must_conditions`` e usa ``inp.query`` literalmente como a chave
       ``query`` do payload Elasticsearch. O resto do payload
       (``size``/``sort``/``_source``/``search_after``) continua sendo
       construido pela biblioteca. O schema garante que os filtros
       amigaveis nao chegam aqui junto com ``query``, mas o builder em si
       e defensivo: ignora silenciosamente qualquer filtro amigavel quando
       ``inp.query`` e fornecido.

    Em ambos os caminhos, ``inp.mostrar_movs`` controla ``_source``.

    Args:
        inp: Filtros validados da busca; os amigaveis entram na query, salvo
            ``numero_processo``. ``movimentos_codigo`` soma os codigos TPU das
            categorias de ``inp.tipos_movimentacao`` aos de
            ``inp.movimentos_codigo``.
        numero_processo: CNJs do alias consultado (``inp.numero_processo``
            pode cruzar tribunais).
        tamanho_pagina: ``size`` desta busca: ``inp.tamanho_pagina`` ou o
            pedaco menor depois do fallback de 504/timeout.
        search_after: Cursor do ultimo hit da busca anterior; ``None`` na
            primeira.
    """
    payload: dict[str, Any] = {
        "query": _build_query(inp, numero_processo),
        "size": tamanho_pagina,
        "track_total_hits": True,
        "sort": [{"id.keyword": "asc"}],
    }
    if search_after is not None:
        payload["search_after"] = search_after
    if inp.mostrar_movs:
        payload["_source"] = True
    else:
        payload["_source"] = {"excludes": ["movimentacoes", "movimentos"]}
    return payload


def _build_query(
    inp: InputListarProcessosDataJud | InputContarProcessosDataJud, numero_processo: str | list[str] | None
) -> dict[str, Any]:
    """A chave ``query`` do payload: ``inp.query`` literal ou a montada pelos filtros amigaveis."""
    if inp.query is not None:
        return inp.query
    return _build_query_amigavel(inp, numero_processo)


def _resolve_movimentos_codigo(inp: InputListarProcessosDataJud | InputContarProcessosDataJud) -> list[int] | None:
    """Combina categorias amigáveis e códigos TPU preservando a ordem."""
    if not inp.tipos_movimentacao and not inp.movimentos_codigo:
        return None
    codigos = [
        codigo
        for tipo in inp.tipos_movimentacao or []
        for codigo in TIPOS_MOVIMENTACAO[tipo]
    ]
    codigos.extend(inp.movimentos_codigo or [])
    return list(dict.fromkeys(codigos))


def _build_query_amigavel(
    inp: InputListarProcessosDataJud | InputContarProcessosDataJud, numero_processo: str | list[str] | None
) -> dict[str, Any]:
    """Monta ``query.bool.must`` a partir dos filtros amigaveis; ``numero_processo`` traz os CNJs do alias."""
    must_conditions: list[dict[str, Any]] = []
    if numero_processo:
        nproc = [numero_processo] if isinstance(numero_processo, str) else list(numero_processo)
        nproc = [clean_cnj(n) for n in nproc]
        must_conditions.append({"terms": {"numeroProcesso": nproc}})
    if inp.ano_ajuizamento:
        date_range_iso = {
            "gte": f"{inp.ano_ajuizamento}-01-01",
            "lte": f"{inp.ano_ajuizamento}-12-31",
        }
        date_range_compact = {
            "gte": f"{inp.ano_ajuizamento}0101000000",
            "lte": f"{inp.ano_ajuizamento}1231235959",
        }
        must_conditions.append({
            "bool": {
                "should": [
                    {"range": {"dataAjuizamento": date_range_iso}},
                    {"range": {"dataAjuizamento": date_range_compact}},
                ],
                "minimum_should_match": 1,
            }
        })
    elif inp.data_ajuizamento_inicio is not None or inp.data_ajuizamento_fim is not None:
        # Mesmo padrao dual-format do ``ano_ajuizamento`` (refs #51): TRF3/TRF4
        # armazenam ``dataAjuizamento`` no formato compacto ``YYYYMMDDhhmmss``
        # e ignoram ``range`` ISO-only. ``minimum_should_match: 1`` cobre os
        # dois universos.
        # Os dois lados cobrem o dia final inteiro: medido em 29/11/2026, o
        # ``lte`` só com a data é arredondado pelo Elasticsearch para o fim do
        # dia (no TJAC, ``2024-03-14`` a ``2024-03-14`` achou os mesmos 257
        # processos ISO que ``T23:59:59.999``, com horas como
        # ``2024-03-14T07:37:30.000Z``), e a forma compacta vai em segundos
        # inteiros (``20240314083658``). Com a consulta inteira, 14/03/2024 e
        # 15/03/2024 somam o intervalo dos dois dias: TJAC, 385 + 276 = 661
        # (o TJAC guarda nos dois formatos); TRF4, 4.834 + 5.175 = 10.009.
        range_iso: dict[str, str] = {}
        range_compact: dict[str, str] = {}
        if inp.data_ajuizamento_inicio is not None:
            range_iso["gte"] = inp.data_ajuizamento_inicio
            range_compact["gte"] = (
                inp.data_ajuizamento_inicio.replace("-", "") + "000000"
            )
        if inp.data_ajuizamento_fim is not None:
            range_iso["lte"] = inp.data_ajuizamento_fim
            range_compact["lte"] = (
                inp.data_ajuizamento_fim.replace("-", "") + "235959"
            )
        must_conditions.append({
            "bool": {
                "should": [
                    {"range": {"dataAjuizamento": range_iso}},
                    {"range": {"dataAjuizamento": range_compact}},
                ],
                "minimum_should_match": 1,
            }
        })
    if inp.classe:
        must_conditions.append({"match": {"classe.codigo": inp.classe}})
    if inp.assunto:
        # ``assuntos.codigo`` e a chave do payload Elasticsearch (campo do
        # backend). O parametro Python e ``assunto`` (singular, refs #232).
        must_conditions.append({"terms": {"assuntos.codigo": inp.assunto}})
    if movimentos_codigo := _resolve_movimentos_codigo(inp):
        must_conditions.append({"terms": {"movimentos.codigo": movimentos_codigo}})
    if inp.orgao_julgador:
        # ``match`` casava qualquer palavra do nome: "Vara Unica de Rodrigues Alves"
        # trazia 4.629 dos 5.595 processos do TJAC em março de 2024, 15 de 100 do
        # órgão; ``match_phrase``, 60, todos do órgão (17/12/2026).
        must_conditions.append({"match_phrase": {"orgaoJulgador.nome": inp.orgao_julgador}})

    if must_conditions:
        return {"bool": {"must": must_conditions}}
    return {"match_all": {}}


def build_contar_processos_payload(
    inp: InputContarProcessosDataJud, *, numero_processo: str | list[str] | None
) -> dict[str, Any]:
    """Body Elasticsearch para ``DatajudScraper.contar_processos``.

    Reutiliza o mesmo conjunto de filtros de
    :func:`build_listar_processos_payload`, mas com ``size=0`` e
    ``track_total_hits=True`` — nao baixa documento nenhum, apenas o
    ``hits.total`` (``value`` + ``relation``). Sem ``sort`` nem
    ``_source`` (nao ha paginacao).

    A query sai de ``inp`` como em ``listar_processos``: os filtros
    amigaveis ou o escape-hatch ``inp.query`` (override total, mutuamente
    exclusivo com os filtros amigaveis pelo schema), com ``numero_processo``
    trazendo os CNJs do alias consultado. Capture e producao falham juntos
    quando o body real muda.
    """
    return {
        "query": _build_query(inp, numero_processo),
        "size": 0,
        "track_total_hits": True,
    }


def call_datajud_api(*, scraper: DatajudScraper, alias: str, query_payload: dict[str, Any]) -> dict[str, Any]:
    """Faz a busca ``_search`` de um alias do DataJud e devolve o JSON da resposta.

    Args:
        scraper: Raspador que provê a URL base (``BASE_API_URL``), a chave
            (``api_key``) e o ``_request_with_retry``, chamado no perfil
            ``"busca"``: dele vêm o ``timeout`` e as novas tentativas em
            :data:`STATUS_REPETIVEIS`, com espera pelo ``Retry-After``
            numérico ou pelo backoff exponencial do perfil. Com
            ``scraper.verbose > 1``, URL, payload e status vão ao log; o corpo
            de toda resposta com status de erro vai ao log em ``WARNING``,
            com ou sem ``verbose``.
        alias: Alias do índice do tribunal (por exemplo, api_publica_tjsp).
        query_payload: Body Elasticsearch.

    Returns:
        O JSON da resposta.

    Raises:
        juscraper.core.exceptions.RetryExhaustedError: Status repetível em
            todas as tentativas do perfil.
        requests.HTTPError: Status de erro que não se repete (401, 500, 504
            depois do fallback), com a resposta em ``.response``.
        requests.Timeout: Timeout, também depois do fallback.
        requests.RequestException: Erro de conexão.
        juscraper.core.exceptions.InvalidJSONResponseError: Resposta 200 cujo
            corpo não é JSON (página de manutenção, gateway). Não é repetida: o
            gateway sobrecarregado já sai como 502, 503 ou 504.

    Note:
        Em ``HTTP 504`` ou ``Timeout`` (gateway saturado), refaz a busca **uma
        vez** com ``size`` reduzido por ``FALLBACK_DIVISOR``, mutando
        ``query_payload["size"]`` no lugar: o caller lê ``query_payload["size"]``
        na heurística de última página (``len(hits) < query_payload["size"]``)
        para não parar antes do tempo e o usa como teto das buscas seguintes. Emite ``UserWarning`` com o novo size.
        Se ``size`` já está no mínimo ou a nova busca também falha, a exceção
        sobe para o caller.
    """
    api_url = f"{scraper.BASE_API_URL}/{alias}/_search"
    headers = {
        "Authorization": f"APIKey {scraper.api_key}",
        "Content-Type": "application/json"
    }
    verbose = scraper.verbose > 1

    if verbose:
        logger.info("Calling Datajud API: %s", api_url)
        logger.debug("Headers: %s", redact_headers(headers))
        logger.debug("Payload: %s", query_payload)

    def _registrar(response: requests.Response) -> None:
        # Roda em toda resposta, inclusive nas que o retry repete ou converte em
        # exceção: o corpo de erro do Elasticsearch (``parsing_exception``,
        # ``es_rejected_execution_exception``) só aparece aqui.
        if verbose:
            logger.debug("Response Status Code: %s", response.status_code)
        if not response.ok:
            logger.warning(
                "DataJud: HTTP %s em %s: %s", response.status_code, api_url, response.text[:1000],
            )

    def _do_post() -> dict[str, Any]:
        response = scraper._request_with_retry(  # noqa: SLF001 - API interna do pacote (#201)  # pylint: disable=protected-access
            "POST", api_url, perfil="busca", json=query_payload, headers=headers, on_response=_registrar,
        )
        # O corpo não é relido; as tentativas por status do perfil e o fallback de 504 ficam no log.
        return exigir_json(response, dict, url=api_url)

    try:
        return _do_post()
    except (requests.exceptions.HTTPError, requests.exceptions.Timeout) as exc:
        if not (_e_sobrecarga(exc) and _reduzir_size(alias, query_payload)):
            raise
    return _do_post()


def _e_sobrecarga(exc: BaseException) -> bool:
    """Diz se a falha é do gateway saturado (504 ou timeout), que o fallback de ``size`` trata."""
    if isinstance(exc, requests.exceptions.Timeout):
        return True
    return e_status(exc, *FALLBACK_RETRY_STATUS)


def _reduzir_size(alias: str, query_payload: dict[str, Any]) -> bool:
    """Reduz ``query_payload["size"]`` por ``FALLBACK_DIVISOR`` para a nova busca após 504/timeout.

    Muta ``query_payload["size"]`` no lugar para que o caller leia o size
    efetivo: ``client.py:_iter_process_pages`` o usa na heurística de última
    página (``len(hits) < query_payload['size']``) e como teto das buscas
    seguintes, que completam a página em pedaços. Devolve ``False``, sem mexer no
    payload, quando o ``size`` já está no mínimo e reduzir não ajuda.
    """
    original_size = query_payload.get("size")
    if not isinstance(original_size, int) or original_size <= FALLBACK_MIN_SIZE:
        return False
    new_size = max(original_size // FALLBACK_DIVISOR, FALLBACK_MIN_SIZE)
    avisar(
        f"DataJud: 504/timeout em ``size={original_size}`` no alias "
        f"{alias!r}. Refazendo com ``size={new_size}`` (1 retry).",
        UserWarning,
    )
    logger.warning(
        "DataJud: 504/timeout em size=%d (alias %s); refazendo com size=%d.",
        original_size, alias, new_size,
    )
    query_payload["size"] = new_size
    return True
