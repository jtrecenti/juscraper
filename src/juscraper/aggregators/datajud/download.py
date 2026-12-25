"""Busca no DataJud: o body Elasticsearch e o pedido ``_search`` de um alias."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Protocol

from juscraper.common.sob_demanda import requests

from ...common.avisos import avisar
from ...common.cnj import clean_cnj
from ...common.identidade import impressao_dos_itens
from ...common.logging_cfg import redact_headers
from ...core.corpo_json import exigir_json
from ...core.failures import e_status
from ...core.http import RaspadorHTTP, requisitar_pelo_raspador
from .movimentos import TIPOS_MOVIMENTACAO

if TYPE_CHECKING:
    from .schemas import InputContarProcessosDataJud, InputListarProcessosDataJud


class _RaspadorDatajud(RaspadorHTTP, Protocol):
    """Contrato estrutural do raspador DataJud usado em :func:`call_datajud_api`."""

    BASE_API_URL: str
    api_key: str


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
    """Body Elasticsearch de uma página de ``listar_processos``.

    A query sai de :func:`_build_query`. Os filtros amigáveis entram numa ordem
    fixa, que os contratos offline conferem pelo body inteiro;
    ``inp.mostrar_movs`` decide o ``_source``.

    Args:
        inp: Filtros validados da busca.
        numero_processo: CNJs do alias consultado (``inp.numero_processo``
            pode cruzar tribunais).
        tamanho_pagina: ``size`` desta busca, menor depois do fallback de 504/timeout.
        search_after: Cursor do último hit da busca anterior; ``None`` na primeira.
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
    """A chave ``query`` do payload: ``inp.query`` literal ou a montada pelos filtros amigáveis."""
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


def codigos_na_identidade(inp: InputListarProcessosDataJud) -> dict[str, str] | None:
    """O que ``tipos_movimentacao`` acrescenta à identidade da pasta de ``retomada``: a impressão dos códigos.

    O campo guarda o nome da categoria. Sem os códigos, a pasta começada com a lista antiga seguiria do cursor
    com a nova, e metade da tabela viria de cada filtro.
    """
    if not inp.tipos_movimentacao:
        return None
    codigos = {codigo for tipo in inp.tipos_movimentacao for codigo in TIPOS_MOVIMENTACAO[tipo]}
    return {"codigos_de_tipos_movimentacao": impressao_dos_itens(sorted(codigos))}


def _condicao_data_ajuizamento(
    inp: InputListarProcessosDataJud | InputContarProcessosDataJud,
) -> dict[str, Any] | None:
    """A condição de ``dataAjuizamento`` (``ano_ajuizamento`` ou intervalo de datas), ou ``None`` sem filtro de data."""
    inicio, fim = inp.data_ajuizamento_inicio, inp.data_ajuizamento_fim
    if inp.ano_ajuizamento:
        inicio, fim = f"{inp.ano_ajuizamento}-01-01", f"{inp.ano_ajuizamento}-12-31"
    if inicio is None and fim is None:
        return None
    # Dois formatos, no ano e no intervalo (refs #51): TRF3/TRF4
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
    if inicio is not None:
        range_iso["gte"], range_compact["gte"] = inicio, f"{inicio.replace('-', '')}000000"
    if fim is not None:
        range_iso["lte"], range_compact["lte"] = fim, f"{fim.replace('-', '')}235959"
    return {
        "bool": {
            "should": [
                {"range": {"dataAjuizamento": range_iso}},
                {"range": {"dataAjuizamento": range_compact}},
            ],
            "minimum_should_match": 1,
        }
    }


def _build_query_amigavel(
    inp: InputListarProcessosDataJud | InputContarProcessosDataJud, numero_processo: str | list[str] | None
) -> dict[str, Any]:
    """Monta ``query.bool.must`` a partir dos filtros amigáveis; ``numero_processo`` traz os CNJs do alias."""
    must_conditions: list[dict[str, Any]] = []
    if numero_processo:
        nproc = [numero_processo] if isinstance(numero_processo, str) else list(numero_processo)
        nproc = [clean_cnj(n) for n in nproc]
        must_conditions.append({"terms": {"numeroProcesso": nproc}})
    if condicao_data := _condicao_data_ajuizamento(inp):
        must_conditions.append(condicao_data)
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
    """Body de ``contar_processos``: a query de :func:`_build_query`, com ``size=0`` e a contagem exata."""
    return {
        "query": _build_query(inp, numero_processo),
        "size": 0,
        "track_total_hits": True,
    }


def call_datajud_api(*, scraper: _RaspadorDatajud, alias: str, query_payload: dict[str, Any]) -> dict[str, Any]:
    """Faz a busca ``_search`` de um alias pelo perfil ``"busca"`` e devolve o JSON.

    Em 504 ou timeout de leitura, refaz a busca uma vez com ``size`` menor
    (:func:`_reduzir_size`, que muta ``query_payload["size"]``). O corpo de
    toda resposta de erro vai ao log em ``WARNING``.

    Raises:
        RetryExhaustedError: Status repetível em todas as tentativas do perfil.
        requests.HTTPError: Status de erro que não se repete, com a resposta em ``.response``.
        requests.Timeout: Timeout, também depois do fallback.
        requests.RequestException: Erro de conexão.
        InvalidJSONResponseError: Resposta 200 cujo corpo não é JSON.
    """
    api_url = f"{scraper.BASE_API_URL}/{alias}/_search"
    headers = {"Authorization": f"APIKey {scraper.api_key}"}
    logger.debug("Calling Datajud API: %s", api_url)
    logger.debug("Headers: %s", redact_headers(headers))
    logger.debug("Payload: %s", query_payload)

    def _registrar(response: requests.Response) -> None:
        # Roda em toda resposta, inclusive nas que o retry repete ou converte em
        # exceção: o corpo de erro do Elasticsearch (``parsing_exception``,
        # ``es_rejected_execution_exception``) só aparece aqui.
        logger.debug("Response Status Code: %s", response.status_code)
        if not response.ok:
            logger.warning(
                "DataJud: HTTP %s em %s: %s", response.status_code, api_url, response.text[:1000],
            )

    def _do_post() -> dict[str, Any]:
        response = requisitar_pelo_raspador(scraper)(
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
    """Diz se a falha é do gateway saturado (504 ou timeout), que o fallback de ``size`` trata.

    O ``ConnectTimeout`` fica de fora: a conexão nem abriu, e a página menor só multiplicaria os pedidos.
    """
    if isinstance(exc, requests.exceptions.Timeout):
        return not isinstance(exc, requests.exceptions.ConnectTimeout)
    return e_status(exc, *FALLBACK_RETRY_STATUS)


def _reduzir_size(alias: str, query_payload: dict[str, Any]) -> bool:
    """Divide ``query_payload["size"]`` por ``FALLBACK_DIVISOR``, no lugar, para a nova busca após 504/timeout.

    O chamador lê o ``size`` efetivo para saber se a página acabou e como teto
    das buscas seguintes. Devolve ``False``, sem mexer no payload, com o ``size`` já no mínimo.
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
