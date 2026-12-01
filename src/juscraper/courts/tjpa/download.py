"""Downloads raw results from the TJPA jurisprudence search."""
import json
from datetime import date
from typing import Any

import requests

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.divisao_por_data import BuscaComTeto, baixar_com_teto, leitores_json
from juscraper.utils.pagination import Paginas, RespostaJson, paginas_declaradas_json

from .parse import cjsg_parse_manager

BASE_URL = "https://jurisprudencia.tjpa.jus.br/bff/api/decisoes/buscar"
SITE_URL = "https://jurisprudencia.tjpa.jus.br"
RESULTS_PER_PAGE = 25
#: Quantos resultados o BFF entrega de uma busca. Acima disso, ``totalElements``
#: para nesse número e a resposta traz ``excedeuLimiteTecnico: true`` e
#: ``limiteMaximo`` (01/12/2026).
MAX_RESULTS = 10_000
#: Início das janelas de data de julgamento quando a busca não tem data inicial.
#: O índice tem decisões com o ano errado, como 0015 e 1015 (01/12/2026): o
#: piso no ano 1 as alcança, ao custo de poucas janelas vazias.
PISO_DATA_JULGAMENTO = date(1, 1, 1)
#: ``buscar_em`` -> valor de ``queryScope`` no front do portal.
QUERY_SCOPE = {"ementa": "ementa", "inteiro_teor": "inteiroTeor"}

CJSG_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
    "Referer": SITE_URL + "/",
    "Origin": SITE_URL,
}


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("data", "totalElements"), ("data", "content"), "id")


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


def _conferir_teto(dados: dict, pagina: int) -> dict:
    """Devolve ``dados``; levanta se o BFF sinaliza um teto diferente de :data:`MAX_RESULTS`.

    A divisão por data conta com o teto de 10.000: com outro, a contagem
    cortada passaria por total real, e a busca viria truncada sem aviso.

    Raises:
        PaginaInesperadaError: Quando ``excedeuLimiteTecnico`` vem verdadeiro
            com ``limiteMaximo`` diferente de :data:`MAX_RESULTS`.
    """
    corpo = dados.get("data")
    if isinstance(corpo, dict) and corpo.get("excedeuLimiteTecnico") and corpo.get("limiteMaximo") != MAX_RESULTS:
        raise PaginaInesperadaError(
            f"TJPA: o portal sinaliza um teto de {corpo.get('limiteMaximo')!r} resultados por busca, e o juscraper "
            f"conta com {MAX_RESULTS}; a busca não pode ser dividida nem baixada sem truncar.",
            tribunal="TJPA",
            etapa="contagem",
            pagina=pagina,
        )
    return dados


def _data_julgamento(item: dict) -> date | None:
    """O ``datajulgamento`` (ISO) de uma decisão; ``None`` sem ele ou em outro formato."""
    try:
        return date.fromisoformat(item.get("datajulgamento") or "")
    except ValueError:
        return None


def cjsg_download_manager(
    pesquisa: str,
    paginas: Paginas | None = None,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    auto_chunk: bool = True,
    **kwargs: Any,
) -> list:
    """Downloads raw results from the TJPA jurisprudence search (multiple pages).

    Returns a list of raw JSON responses.

    Args:
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira;
            o client passa ``self.sleep_time``.
        pesquisa: Search term.
        paginas: Pages to download (1-based).
            None: downloads all available pages.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
            Em uso normal e ``TJPAScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``).
        auto_chunk: Com ``paginas=None``, divide por data de julgamento a
            busca cuja contagem chega a ``MAX_RESULTS`` (ver
            :func:`juscraper.utils.divisao_por_data.baixar_dividindo_por_data`).
        **kwargs: Additional parameters forwarded to ``build_cjsg_payload``.

    Raises:
        PaginaInesperadaError: Quando a primeira página pedida (ou a de uma
            janela de data) não traz ``data.totalElements``, quando o portal
            sinaliza um teto diferente de ``MAX_RESULTS``, ou quando uma página
            dentro do total vem sem a lista ``data.content``, sem decisão ou
            com as decisões de outra.
    """
    por_pagina = kwargs.get("size", RESULTS_PER_PAGE)

    def _get_page(pagina_1based: int, inicio: str | None, fim: str | None) -> dict:
        filtros = {**kwargs, "data_julgamento_inicio": inicio, "data_julgamento_fim": fim}
        payload = build_cjsg_payload(pesquisa, pagina_0based=pagina_1based - 1, **filtros)
        resp = post_cjsg(request_fn, payload)
        resp.encoding = "utf-8"
        return _conferir_teto(exigir_json(resp, dict), pagina_1based)

    # Acima do teto, ``totalElements`` para em ``MAX_RESULTS``: a contagem não diz o total real.
    busca: BuscaComTeto[dict] = BuscaComTeto(
        **leitores_json(_RESPOSTA),
        tribunal="TJPA",
        rotulo="data_julgamento",
        teto=MAX_RESULTS,
        por_pagina=por_pagina,
        piso=PISO_DATA_JULGAMENTO,
        buscar=lambda inicio, fim, pagina: _get_page(pagina, inicio, fim),
        parse=cjsg_parse_manager,
        sleep_time=sleep_time,
        contagem_para_no_teto=True,
        data_do_item=_data_julgamento,
        nome_dos_itens="decisões",
        paginas_declaradas=lambda pagina: paginas_declaradas_json(pagina, "data", "totalPages"),
    )
    # O BFF responde a uma página além do total com a última, sem erro; por
    # isso o total corta as páginas pedidas antes da requisição.
    return baixar_com_teto(
        busca,
        paginas,
        kwargs.get("data_julgamento_inicio"),
        kwargs.get("data_julgamento_fim"),
        auto_chunk=auto_chunk,
    )
