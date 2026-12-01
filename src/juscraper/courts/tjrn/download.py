"""Downloads raw results from the TJRN jurisprudence search (Elasticsearch API)."""

from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.pagination import Contagem, Paginas, RespostaJson, baixar_paginas_pedidas

from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRN

BASE_URL = "https://jurisprudencia.tjrn.jus.br/api/pesquisar"
RESULTS_PER_PAGE = 10


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("hits", "total"), ("hits", "hits"), "_id")


def build_cjsg_payload(inp: InputCJSGTJRN, page: int = 1) -> dict:
    """Build the JSON payload for the TJRN CJSG search API.

    The public parameter ``id_classe`` is the canonical name; the backend
    PJe field is ``id_classe_judicial`` and stays unchanged. ``pesquisa``
    goes in the field named by ``buscar_em`` (``"ementa"`` or
    ``"inteiro_teor"``); the other one is sent empty. ``id_juiz``,
    ``id_vara`` and ``origem`` have no public filter and go empty.

    Args:
        inp: Busca validada; as datas de julgamento já no
            ``BACKEND_DATE_FORMAT`` (``DD-MM-AAAA``) e os filtros ausentes
            (``None``) vão ao corpo como ``""``.
        page: Página pedida (1-based).
    """
    pesquisa = inp.pesquisa
    return {
        "jurisprudencia": {
            "ementa": pesquisa if inp.buscar_em == "ementa" else "",
            "inteiro_teor": pesquisa if inp.buscar_em == "inteiro_teor" else "",
            "nr_processo": inp.numero_processo or "",
            "id_classe_judicial": inp.id_classe or "",
            "id_orgao_julgador": inp.id_orgao_julgador or "",
            "id_relator": inp.id_relator or "",
            "id_colegiado": inp.id_colegiado or "",
            "id_juiz": "",
            "id_vara": "",
            "dt_inicio": inp.data_julgamento_inicio or "",
            "dt_fim": inp.data_julgamento_fim or "",
            "origem": "",
            "sistema": inp.sistema or "",
            "decisoes": inp.decisoes or "",
            "jurisdicoes": inp.jurisdicoes or "",
            "grau": inp.grau or "",
        },
        "page": page,
        "usuario": {"matricula": "", "token": ""},  # nosec
    }


def cjsg_download_manager(
    inp: InputCJSGTJRN,
    paginas: Paginas | None = None,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
) -> list:
    """Download raw results from the TJRN jurisprudence search.

    Returns a list of raw JSON responses (one per page).

    Args:
        inp: Busca validada, com o termo e os filtros (ver :func:`build_cjsg_payload`).
        paginas: Pages to download (1-based).
        request_fn: HTTP callable that handles retry + raise_for_status — em
            uso normal e ``TJRNScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), centralizando backoff exponencial
            para 429/5xx.
        sleep_time: Delay (em segundos) entre páginas. Default 1.0; o client
            normalmente passa ``self.sleep_time`` herdado de ``HTTPScraper``.

    Raises:
        PaginaInesperadaError: Quando a primeira página pedida não traz
            ``hits.total``, ou quando uma página dentro do total vem sem a
            lista ``hits.hits``, sem decisão ou com as decisões de outra.
    """
    def _get_page(pagina_1based: int) -> dict:
        payload = build_cjsg_payload(inp, page=pagina_1based)
        resp = request_fn("POST", BASE_URL, json=payload, perfil="cjsg")
        return exigir_json(resp, dict)

    def _contagem(first: dict) -> Contagem:
        return _RESPOSTA.contagem(first, resultados_por_pagina=RESULTS_PER_PAGE, tribunal="TJRN")

    return baixar_paginas_pedidas(
        paginas,
        _get_page,
        _contagem,
        tribunal="TJRN",
        ler_parcial=cjsg_parse_manager,
        sleep_time=sleep_time,
        itens_da_pagina=_RESPOSTA.itens_da_pagina,
        itens="decisões",
    )
