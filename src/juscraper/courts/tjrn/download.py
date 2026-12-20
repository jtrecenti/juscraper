"""Downloads raw results from the TJRN jurisprudence search (Elasticsearch API)."""

from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.pagination import Contagem, RespostaJson, Retomada, baixar_paginas_pedidas

from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRN

BASE_URL = "https://jurisprudencia.tjrn.jus.br/api/pesquisar"
RESULTS_PER_PAGE = 10


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("hits", "total"), ("hits", "hits"), "_id")


def _lista_de_nomes(valor: str | None) -> list[str] | str:
    # O formulário manda a seleção de classe, órgão, relator e colegiado como
    # lista de nomes (``converterListas`` do ``index.js`` devolve o ``label`` de
    # cada opção). O texto solto, nome ou ``_id``, o servidor ignora e devolve a
    # busca sem o filtro; a lista com o ``_id`` dá 0 (17/12/2026).
    return [valor] if valor else ""


def build_cjsg_payload(inp: InputCJSGTJRN, page: int = 1) -> dict:
    """Monta o corpo JSON da busca de jurisprudência do TJRN.

    ``classe``, ``orgao_julgador``, ``relator`` e ``colegiado`` vão aos campos
    ``id_classe_judicial``, ``id_orgao_julgador``, ``id_relator`` e
    ``id_colegiado`` do corpo, que levam o nome, e não o id. ``pesquisa`` vai no campo que
    ``buscar_em`` indica (``"ementa"`` ou ``"inteiro_teor"``), e o outro vai
    vazio. ``id_juiz``, ``id_vara`` e ``origem`` não têm filtro público e vão
    vazios.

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
            "id_classe_judicial": _lista_de_nomes(inp.classe),
            "id_orgao_julgador": _lista_de_nomes(inp.orgao_julgador),
            "id_relator": _lista_de_nomes(inp.relator),
            "id_colegiado": _lista_de_nomes(inp.colegiado),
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
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Download raw results from the TJRN jurisprudence search.

    Returns a list of raw JSON responses (one per page).

    Args:
        inp: Busca validada, com o termo, os filtros (ver :func:`build_cjsg_payload`)
            e as páginas pedidas (1-based; ``None`` busca todas).
        request_fn: HTTP callable that handles retry + raise_for_status — em
            uso normal e ``TJRNScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), centralizando backoff exponencial
            para 429/5xx.
        sleep_time: Delay (em segundos) entre páginas. Default 1.0; o client
            normalmente passa ``self.sleep_time`` herdado de ``HTTPScraper``.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.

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
        inp.paginas_normalizadas,
        _get_page,
        _contagem,
        tribunal="TJRN",
        ler_parcial=cjsg_parse_manager,
        sleep_time=sleep_time,
        itens_da_pagina=_RESPOSTA.itens_da_pagina,
        itens="decisões",
        retomada=retomada,
    )
