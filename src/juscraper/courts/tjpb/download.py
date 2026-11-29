"""Downloads raw results from the TJPB jurisprudence search (Laravel API)."""
from urllib.parse import unquote

from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.divisao_por_data import BuscaComTeto, baixar_dividindo_por_data
from juscraper.utils.pagination import RespostaJson, baixar_paginas_pedidas, recusar_alem_do_teto
from juscraper.utils.params import OPEN_ENDED_DATE_FLOOR_DATE, to_br_date

from .parse import cjsg_parse_manager

BASE_URL = "https://pje-jurisprudencia.tjpb.jus.br"
CLASSES_URL = f"{BASE_URL}/api/pje/classes/list"
SEARCH_URL = f"{BASE_URL}/api/jurisprudencia/pesquisar"
RESULTS_PER_PAGE = 10
# O backend entrega só os 10.000 primeiros resultados de uma busca. Medido em
# 16/11/2026, em "dano moral" (``total`` 49.220): a página 1000 responde e a
# 1001 dá HTTP 500 ("Whoops, looks like something went wrong."), assim como a
# 1.000.000. Dentro do teto, a página além do total responde 200 com ``hits``
# vazio e o ``total`` da busca.
MAX_RESULTS = 10_000
# Início das janelas quando a busca dividida por data não informa
# ``data_julgamento_inicio``: o mesmo piso que a biblioteca dá à busca que só
# informa a data final (``OPEN_ENDED_DATE_FLOOR``). O filtro
# ``dt_inicio``/``dt_fim`` age sobre uma data interna de disponibilização, não
# sobre ``dt_ementa``. Medido em 29/11/2026, na busca sem termo: com
# ``decisoes=True``, nada até 31/12/1999 e 11 resultados até 31/12/2009; com
# ``decisoes=False``, nada até 31/12/2013, em cada ``id_origem``. Em "dano
# moral", os 49.220 resultados caem todos entre 01/01/1900 e o dia da medição.
PISO_DATA_JULGAMENTO = OPEN_ENDED_DATE_FLOOR_DATE


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("total",), ("hits",), "_id")


def fetch_csrf_token(request_fn: RequestFn) -> str:
    """Obtém o cookie ``XSRF-TOKEN`` exigido pela API de pesquisa do TJPB.

    O GET vai à API de classes, que responde sem o desafio do Cloudflare
    que hoje bloqueia a home. Ele passa por ``request_fn`` para que os
    cookies ``XSRF-TOKEN`` e ``laravel_session`` fiquem na sessão
    compartilhada pelo ``HTTPScraper``; os POSTs seguintes herdam esses
    cookies e enviam o token decodificado no header ``X-XSRF-TOKEN``.
    """
    response = request_fn("GET", CLASSES_URL, perfil="classes")
    response.raise_for_status()
    token = response.cookies.get("XSRF-TOKEN")
    if not token:
        raise RuntimeError("Could not find XSRF-TOKEN cookie in TJPB API response.")
    return unquote(token)


def build_cjsg_payload(
    pesquisa: str,
    *,
    page: int = 1,
    teor: str = "",
    nr_processo: str = "",
    id_classe: str = "",
    id_orgao_julgador: str = "",
    id_relator: str = "",
    dt_inicio: str = "",
    dt_fim: str = "",
    id_origem: str = "8,2",
    decisoes: bool = False,
) -> dict:
    """Build the JSON payload for the TJPB search API.

    The ``nr_rocesso`` (sic) key matches the backend spelling — do not
    rename it without confirming the live API still accepts it.

    ``dt_inicio`` e ``dt_fim`` chegam em ``AAAA-MM-DD`` e vão em
    ``DD/MM/AAAA``. Medido em 29/11/2026: com a data em ISO, a API responde
    HTTP 500 ("Whoops, looks like something went wrong.").
    """
    return {
        "jurisprudencia": {
            "ementa": pesquisa,
            "teor": teor,
            "nr_rocesso": nr_processo,
            "id_classe_judicial": id_classe,
            "id_orgao_julgador": id_orgao_julgador,
            "id_relator": id_relator,
            "dt_inicio": to_br_date(dt_inicio),
            "dt_fim": to_br_date(dt_fim),
            "id_origem": id_origem,
            "decisoes": decisoes,
        },
        "page": page,
    }


def cjsg_download_manager(
    pesquisa: str,
    paginas=None,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    auto_chunk: bool = True,
    **kwargs,
) -> list:
    """Download raw results from the TJPB jurisprudence search.

    Returns a list of raw JSON responses (one per page).

    Args:
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira;
            o client passa ``self.sleep_time``.
        pesquisa: Search term.
        paginas (list, range, or None): Pages to download (1-based).
        request_fn: HTTP callable that handles retry + raise_for_status — em
            uso normal e ``TJPBScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), centralizando backoff exponencial
            para 429/5xx.
        auto_chunk: Com ``paginas=None``, divide pela data que o backend
            filtra (``dt_inicio``/``dt_fim``) a busca que passa de
            ``MAX_RESULTS`` (ver
            :func:`juscraper.utils.divisao_por_data.baixar_dividindo_por_data`).
        **kwargs: Additional filter parameters, forwarded to
            ``build_cjsg_payload``; ``dt_inicio``/``dt_fim`` em ``AAAA-MM-DD``.

    Raises:
        PaginaInesperadaError: Quando a primeira página pedida (ou a de uma
            janela de data) não traz ``total``, ou quando uma página dentro do total vem sem a lista
            ``hits``, sem decisão ou com as decisões de outra.
    """
    def _n_pags(first: dict) -> int:
        return _RESPOSTA.n_pags(first, resultados_por_pagina=RESULTS_PER_PAGE, tribunal="TJPB")

    # Antes do token: a página além do teto é recusada sem nenhuma requisição.
    teto = MAX_RESULTS // RESULTS_PER_PAGE
    recusar_alem_do_teto(paginas, teto, tribunal="TJPB")
    xsrf_token = fetch_csrf_token(request_fn)
    headers = {
        "X-Requested-With": "XMLHttpRequest",
        "X-XSRF-TOKEN": xsrf_token,
    }

    def _get_page(pagina_1based: int, **datas: str) -> dict:
        payload = build_cjsg_payload(pesquisa, page=pagina_1based, **{**kwargs, **datas})
        resp = request_fn(
            "POST",
            SEARCH_URL,
            json=payload,
            headers=headers,
            perfil="cjsg",
        )
        return exigir_json(resp, dict)

    if paginas is None and auto_chunk:
        busca: BuscaComTeto[dict] = BuscaComTeto(
            tribunal="TJPB",
            rotulo="data_julgamento",
            teto=MAX_RESULTS,
            por_pagina=RESULTS_PER_PAGE,
            piso=PISO_DATA_JULGAMENTO,
            buscar=lambda inicio, fim, pagina: _get_page(pagina, dt_inicio=inicio or "", dt_fim=fim or ""),
            contar_resultados=_RESPOSTA.n_resultados,
            itens=_RESPOSTA.lista,
            chave=_RESPOSTA.chave_de,
            parse=cjsg_parse_manager,
            sleep_time=sleep_time,
        )
        return baixar_dividindo_por_data(busca, kwargs.get("dt_inicio") or None, kwargs.get("dt_fim") or None)

    return baixar_paginas_pedidas(
        paginas,
        _get_page,
        _n_pags,
        tribunal="TJPB",
        ler_parcial=cjsg_parse_manager,
        sleep_time=sleep_time,
        teto=teto,
        n_itens=_RESPOSTA.n_itens,
        chaves=_RESPOSTA.chaves,
        itens="decisões",
        contar_resultados=_RESPOSTA.n_resultados,
    )
