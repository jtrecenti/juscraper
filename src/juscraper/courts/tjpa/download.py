"""
Downloads raw results from the TJPA jurisprudence search.
"""
import json

import requests

from juscraper.core.http import RequestFn
from juscraper.utils.pagination import (
    baixar_paginas_pedidas,
    contagem_json,
    itens_json,
    n_itens_json,
    paginas_declaradas_json,
    resolve_total_pages,
)

BASE_URL = "https://jurisprudencia.tjpa.jus.br/bff/api/decisoes/buscar"
SITE_URL = "https://jurisprudencia.tjpa.jus.br"
RESULTS_PER_PAGE = 25
#: ``buscar_em`` -> valor de ``queryScope`` no front do portal.
QUERY_SCOPE = {"ementa": "ementa", "inteiro_teor": "inteiroTeor"}

CJSG_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
    "Referer": SITE_URL + "/",
    "Origin": SITE_URL,
}


def build_cjsg_payload(
    pesquisa: str,
    pagina_0based: int,
    size: int = RESULTS_PER_PAGE,
    origem: list | None = None,
    tipo: list | None = None,
    relator: str | None = None,
    orgao_julgador_colegiado: str | None = None,
    classe: str | None = None,
    assunto: str | None = None,
    data_julgamento_inicio: str | None = None,
    data_julgamento_fim: str | None = None,
    data_publicacao_inicio: str | None = None,
    data_publicacao_fim: str | None = None,
    sort_by: str = "datajulgamento",
    sort_order: str = "desc",
    query_type: str = "free",
    buscar_em: str = "ementa",
) -> dict:
    """Monta o corpo JSON da busca de jurisprudencia do TJPA.

    As datas vao ao corpo como recebidas: o BFF, que em 15/11/2026 deslocava
    o filtro de julgamento em um dia (#508), ja nao desloca em 26/11/2026.
    """
    if origem is None:
        origem = ["tribunal de justiça do estado do pará"]
    if tipo is None:
        tipo = ["acórdão", "decisão monocrática"]

    payload = {
        "query": pesquisa,
        "queryType": query_type,
        "queryScope": QUERY_SCOPE[buscar_em],
        "origem": origem,
        "tipo": tipo,
        "page": pagina_0based,
        "size": size,
        "sortBy": sort_by,
        "sortOrder": sort_order,
    }

    if relator:
        payload["relator"] = relator
    if orgao_julgador_colegiado:
        payload["orgaoJulgadorColegiado"] = orgao_julgador_colegiado
    if classe:
        payload["classe"] = classe
    if assunto:
        payload["assunto"] = assunto
    if data_julgamento_inicio:
        payload["dataJulgamentoInicio"] = data_julgamento_inicio
    if data_julgamento_fim:
        payload["dataJulgamentoFim"] = data_julgamento_fim
    if data_publicacao_inicio:
        payload["dataPublicacaoInicio"] = data_publicacao_inicio
    if data_publicacao_fim:
        payload["dataPublicacaoFim"] = data_publicacao_fim

    return payload


def post_cjsg(request_fn: RequestFn, payload: dict) -> requests.Response:
    """Send the TJPA CJSG search request via ``request_fn``.

    Single source of truth for the request shape (URL + body serialization
    with ``ensure_ascii=False`` + headers). Both ``cjsg_download_manager``
    and the capture script in ``tests/fixtures/capture/tjpa.py`` call this
    helper so a change to body/headers can't drift silently.
    """
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return request_fn("POST", BASE_URL, data=body, headers=CJSG_HEADERS, perfil="cjsg")


def cjsg_download_manager(
    pesquisa: str,
    paginas=None,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    **kwargs,
) -> list:
    """
    Downloads raw results from the TJPA jurisprudence search (multiple pages).
    Returns a list of raw JSON responses.

    Args:
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira;
            o client passa ``self.sleep_time``.
        pesquisa: Search term.
        paginas (list, range, or None): Pages to download (1-based).
            None: downloads all available pages.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
            Em uso normal e ``TJPAScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``).
        **kwargs: Additional parameters forwarded to ``build_cjsg_payload``.

    Raises:
        PaginaInesperadaError: Quando a primeira página pedida não traz
            ``data.totalElements``, ou quando uma página dentro do total vem
            sem a lista ``data.content``, sem decisão ou com as decisões de outra.
    """
    def _get_page(pagina_1based):
        payload = build_cjsg_payload(pesquisa, pagina_0based=pagina_1based - 1, **kwargs)
        resp = post_cjsg(request_fn, payload)
        resp.encoding = "utf-8"
        data: dict = resp.json()
        return data

    def _n_pags(first: dict) -> int:
        # ``totalElements`` já vem cortado no limite técnico de 10.000 do BFF.
        return resolve_total_pages(
            contagem_json(first, "data", "totalElements"),
            resultados_por_pagina=kwargs.get("size", RESULTS_PER_PAGE),
            totais_links=paginas_declaradas_json(first, "data", "totalPages"),
            tribunal="TJPA",
            n_linhas=n_itens_json(first, "data", "content"),
        )

    # O BFF responde a uma página além do total com a última, sem erro; por
    # isso o total corta as páginas pedidas antes da requisição.
    return baixar_paginas_pedidas(
        paginas,
        _get_page,
        _n_pags,
        tribunal="TJPA",
        sleep_time=sleep_time,
        n_itens=lambda pagina: n_itens_json(pagina, "data", "content"),
        chaves=lambda pagina: [item.get("id") for item in itens_json(pagina, "data", "content") or ()],
        itens="decisões",
        contar_resultados=lambda first: contagem_json(first, "data", "totalElements"),
    )
