"""Downloads raw results from the TJES jurisprudence search."""
from typing import Any, Final, get_args

from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.pagination import (
    Contagem,
    RespostaJson,
    Retomada,
    baixar_paginas_pedidas,
    paginas_declaradas_json,
)

from .parse import cjsg_parse
from .schemas import CoreCJSG, InputCJPGTJES, InputCJSGTJES

BASE_URL = "https://sistemas.tjes.jus.br/consulta-jurisprudencia/api"

# Maps tab names used in the UI to core identifiers in the API
CORES = {
    "pje1g": "pje1g",
    "pje2g": "pje2g",
    "pje2g_mono": "pje2g_mono",
    "legado": "legado",
    "turma_recursal_legado": "turma_recursal_legado",
}

DEFAULT_CORE: Final = "pje2g"
CJSG_CORES = frozenset(get_args(CoreCJSG))
CJPG_CORE = "pje1g"
DEFAULT_PER_PAGE = 20


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("total",), ("docs",), "id")


def _build_params(inp: InputCJSGTJES | InputCJPGTJES, pagina: int, core: str) -> dict[str, Any]:
    """Monta os parâmetros da query string do endpoint de busca.

    Args:
        inp: Filtros já validados, do cjsg ou do cjpg. As datas de
            julgamento já vêm no formato do backend.
        pagina: Página pedida, 1-based.
        core: Core do Solr consultado (``inp.core`` no cjsg,
            :data:`CJPG_CORE` no cjpg).

    Returns:
        Os parâmetros, na ordem em que vão para a URL.
    """
    params = {
        "core": core,
        "q": inp.pesquisa or "*",
        "page": pagina,
        "per_page": inp.tamanho_pagina,
    }
    if inp.busca_exata:
        params["exact_match"] = "true"
    # O TJES só tem um intervalo de datas: dataIni/dataFim, sobre o dt_juntada.
    if inp.data_julgamento_inicio:
        params["dataIni"] = inp.data_julgamento_inicio
    if inp.data_julgamento_fim:
        params["dataFim"] = inp.data_julgamento_fim
    if inp.relator:
        params["magistrado"] = inp.relator
    if inp.orgao_julgador:
        params["orgao_julgador"] = inp.orgao_julgador
    if inp.classe:
        params["classe_judicial"] = inp.classe
    if inp.jurisdicao:
        params["jurisdicao"] = inp.jurisdicao
    if inp.assunto:
        params["lista_assunto"] = inp.assunto
    if inp.ordenacao:
        params["sort"] = inp.ordenacao
    return params


def cjsg_download(
    inp: InputCJSGTJES | InputCJPGTJES,
    *,
    core: str,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Download raw JSON results from the TJES jurisprudence search.

    Returns a list of raw page responses (each containing ``docs``, ``total``,
    ``page``, ``per_page``, ``total_pages``). HTTP via ``request_fn`` (tipicamente
    ``TJESScraper._request_with_retry`` de ``core.http.HTTPScraper``), que
    centraliza retry exponencial para 429/5xx.

    Args:
        inp: Filtros já validados, do cjsg ou do cjpg. As páginas saem de
            ``inp.paginas_normalizadas`` (``None`` baixa todas), e
            ``inp.tamanho_pagina`` é o número de resultados por página.
        core: Core do Solr consultado (``inp.core`` no cjsg,
            :data:`CJPG_CORE` no cjpg).
        request_fn: Função HTTP que cuida do retry e do ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da
            primeira; o client passa ``self.sleep_time``.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.

    Returns:
        As respostas JSON brutas, uma por página.

    Raises:
        PaginaInesperadaError: Quando a primeira página pedida não traz
            ``total``, ou quando uma página dentro do total vem sem a lista
            ``docs``, sem documento ou com os documentos de outra.
    """
    url = f"{BASE_URL}/search"

    def _get_page(pagina: int) -> dict:
        params = _build_params(inp, pagina, core)
        # O perfil cjsg exige JSON: o backend Solr do TJES devolve esporadicamente 200 com
        # corpo vazio; _request_with_retry retenta e, persistindo, levanta
        # InvalidJSONResponseError com contexto em vez de JSONDecodeError opaco (#275).
        resp = request_fn("GET", url, params=params, perfil="cjsg")
        return exigir_json(resp, dict)

    def _contagem(first: dict) -> Contagem:
        return _RESPOSTA.contagem(
            first,
            resultados_por_pagina=inp.tamanho_pagina,
            totais_links=paginas_declaradas_json(first, "total_pages"),
            tribunal="TJES",
        )

    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        _get_page,
        _contagem,
        tribunal="TJES",
        ler_parcial=cjsg_parse,
        sleep_time=sleep_time,
        itens_da_pagina=_RESPOSTA.itens_da_pagina,
        itens="documentos",
        retomada=retomada,
    )
