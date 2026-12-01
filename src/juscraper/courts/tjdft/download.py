"""Functions for downloading specific to TJDFT."""
from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.pagination import Contagem, Paginas, RespostaJson, baixar_paginas_pedidas

from .parse import cjsg_tabela

BASE_URL = "https://jurisdf.tjdft.jus.br/api/v1/pesquisa"
# Maior ``tamanho`` que a API aceita; acima disso ela responde HTTP 400.
MAX_TAMANHO_PAGINA = 40


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("hits", "value"), ("registros",), "uuid")


def build_cjsg_payload(
    query: str,
    pagina: int,
    *,
    sinonimos: bool = True,
    espelho: bool = True,
    buscar_em: str = "ementa",
    quantidade_por_pagina: int = 10,
    termos_acessorios: list | None = None,
) -> dict:
    """Build the JSON payload sent to the TJDFT jurisprudence search API.

    ``pagina`` vai como está no campo ``pagina`` da API, que conta a partir de
    0: a primeira página de resultados é ``pagina=0``. ``cjsg_download`` recebe
    páginas 1-based e subtrai 1.

    ``buscar_em="inteiro_teor"`` liga ``inteiroTeor``, que soma o inteiro
    teor aos campos buscados.

    Shared between the scraper and the offline capture script so both stay
    in sync with the API contract.
    """
    return {
        "query": query,
        "termosAcessorios": list(termos_acessorios) if termos_acessorios else [],
        "pagina": pagina,
        "tamanho": quantidade_por_pagina,
        "sinonimos": sinonimos,
        "espelho": espelho,
        "inteiroTeor": buscar_em == "inteiro_teor",
        "retornaInteiroTeor": False,
        "retornaTotalizacao": True,
    }


def cjsg_download(
    query: str,
    paginas: Paginas | None = None,
    *,
    request_fn: RequestFn,
    sleep_time: float,
    sinonimos: bool = True,
    espelho: bool = True,
    buscar_em: str = "ementa",
    quantidade_por_pagina: int = 10,
    base_url: str = BASE_URL,
    data_julgamento_inicio: str | None = None,
    data_julgamento_fim: str | None = None,
    data_publicacao_inicio: str | None = None,
    data_publicacao_fim: str | None = None,
) -> list[dict]:
    """Downloads raw results from the TJDFT jurisprudence search.

    Returns a list of raw results (JSON).

    Args:
        query: Termo de busca livre (campo ``query`` da API).
        paginas: Pages to download (1-based).
            None: downloads all available pages.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
            Em uso normal e ``TJDFTScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``).
        sleep_time: Pausa, em segundos, antes de cada página depois da
            primeira; o client passa ``self.sleep_time``.
        sinonimos: Inclui sinônimos do termo na busca (campo ``sinonimos``).
        espelho: Pesquisa no espelho do acórdão (campo ``espelho``).
        buscar_em: ``"ementa"`` ou ``"inteiro_teor"``; o segundo liga
            ``inteiroTeor`` (ver :func:`build_cjsg_payload`).
        quantidade_por_pagina: Resultados por página (campo ``tamanho``),
            até :data:`MAX_TAMANHO_PAGINA`.
        base_url: URL do endpoint de pesquisa.
        data_julgamento_inicio: Início do intervalo de julgamento, em
            ``%Y-%m-%d``. Só vale com ``data_julgamento_fim``: o par vira o
            termo acessório ``dataJulgamento``.
        data_julgamento_fim: Fim do intervalo de julgamento, em ``%Y-%m-%d``.
            Só vale com ``data_julgamento_inicio``.
        data_publicacao_inicio: Início do intervalo de publicação, em
            ``%Y-%m-%d``. Só vale com ``data_publicacao_fim``: o par vira o
            termo acessório ``dataPublicacao``.
        data_publicacao_fim: Fim do intervalo de publicação, em ``%Y-%m-%d``.
            Só vale com ``data_publicacao_inicio``.

    Raises:
        PaginaInesperadaError: Quando a primeira página pedida não traz
            ``hits.value``, ou quando uma página dentro do total vem sem a
            lista ``registros``, sem registro ou com os registros de outra.
    """
    headers = {"Content-Type": "application/json"}

    termos_acessorios: list = []
    # Datas chegam aqui ja em BACKEND_DATE_FORMAT (%Y-%m-%d) — coercao feita
    # por apply_input_pipeline_search no client a partir do schema.
    if data_julgamento_inicio and data_julgamento_fim:
        termos_acessorios.append(
            {"campo": "dataJulgamento", "valor": f"entre {data_julgamento_inicio} e {data_julgamento_fim}"}
        )
    if data_publicacao_inicio and data_publicacao_fim:
        termos_acessorios.append(
            {"campo": "dataPublicacao", "valor": f"entre {data_publicacao_inicio} e {data_publicacao_fim}"}
        )

    def _fetch_page(pagina: int) -> dict:
        payload = build_cjsg_payload(
            query,
            pagina - 1,
            sinonimos=sinonimos,
            espelho=espelho,
            buscar_em=buscar_em,
            quantidade_por_pagina=quantidade_por_pagina,
            termos_acessorios=termos_acessorios,
        )
        resp = request_fn("POST", base_url, json=payload, headers=headers, perfil="cjsg")
        return exigir_json(resp, dict)

    def _contagem(data: dict) -> Contagem:
        return _RESPOSTA.contagem(data, resultados_por_pagina=quantidade_por_pagina, tribunal="TJDFT")

    pages = baixar_paginas_pedidas(
        paginas,
        _fetch_page,
        _contagem,
        tribunal="TJDFT",
        ler_parcial=lambda baixadas: cjsg_tabela(_registros(baixadas)),
        sleep_time=sleep_time,
        itens_da_pagina=_RESPOSTA.itens_da_pagina,
        itens="registros",
    )
    return _registros(pages)


def _registros(pages: list[dict]) -> list[dict]:
    """Os registros das respostas da API, na ordem das páginas."""
    return [registro for data in pages for registro in data.get("registros", [])]
