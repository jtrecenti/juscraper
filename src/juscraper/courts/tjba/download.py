"""
Downloads raw results from the TJBA jurisprudence search (GraphQL API).
"""

from datetime import date
from functools import partial

from juscraper.core.http import RequestFn
from juscraper.utils.divisao_por_data import BuscaComTeto, baixar_dividindo_por_data
from juscraper.utils.pagination import (
    baixar_paginas_pedidas,
    contagem_json,
    itens_json,
    n_itens_json,
    paginas_declaradas_json,
    resolve_total_pages,
)
from juscraper.utils.params import to_iso_date

from .parse import cjsg_parse

GRAPHQL_URL = "https://jurisprudenciaws.tjba.jus.br/graphql"
# O portal entrega só os 10.000 primeiros resultados de uma busca. Medido em
# 16/11/2026: quando ``(pageNumber + 1) * itemsPerPage`` passa de 10.000, a
# resposta é HTTP 200 com ``data: null`` e ``errors`` (com 10 por página, o
# ``pageNumber`` 999 responde e o 1000 falha; com 20, o 499 e o 500), embora
# ``pageCount`` informe o total inteiro (109.200 páginas em "dano moral").
MAX_RESULTS = 10_000
# Início que o portal já recebe quando a busca não informa
# ``data_publicacao_inicio``, e início das janelas da busca dividida por data.
# Medido em 16/11/2026: em "dano moral", os 1.091.994 resultados têm data de
# publicação entre essa data e o dia da medição.
PISO_DATA_PUBLICACAO = date(1980, 2, 1)

FILTER_QUERY = """
query filter(
  $decisaoFilter: DecisaoFilter!,
  $pageNumber: Int!,
  $itemsPerPage: Int!
) {
  filter(
    decisaoFilter: $decisaoFilter,
    pageNumber: $pageNumber,
    itemsPerPage: $itemsPerPage
  ) {
    decisoes {
      dataPublicacao
      relator { id nome }
      orgaoJulgador { id nome }
      classe { id descricao }
      conteudo
      tipoDecisao
      ementa
      hash
      numeroProcesso
    }
    relatores { key value }
    orgaos { key value }
    classes { key value }
    pageCount
    itemCount
  }
}
""".strip()


def _build_filter(
    pesquisa: str = "",
    numero_recurso: str | None = None,
    orgaos: list | None = None,
    relatores: list | None = None,
    classes: list | None = None,
    data_publicacao_inicio: str | None = None,
    data_publicacao_fim: str | None = None,
    segundo_grau: bool = True,
    turmas_recursais: bool = True,
    tipo_acordaos: bool = True,
    tipo_decisoes_monocraticas: bool = True,
    ordenado_por: str = "dataPublicacao",
) -> dict:
    """Build the ``DecisaoFilter`` input for the GraphQL query."""
    filtro = {
        "assunto": pesquisa or "",
        "orgaos": orgaos or [],
        "relatores": relatores or [],
        "classes": classes or [],
        "dataInicial": _to_iso(data_publicacao_inicio or PISO_DATA_PUBLICACAO.isoformat()),
        "segundoGrau": segundo_grau,
        "turmasRecursais": turmas_recursais,
        "tipoAcordaos": tipo_acordaos,
        "tipoDecisoesMonocraticas": tipo_decisoes_monocraticas,
        "ordenadoPor": ordenado_por,
    }
    if data_publicacao_fim:
        filtro["dataFinal"] = _to_iso(data_publicacao_fim)
    if numero_recurso:
        filtro["numeroRecurso"] = numero_recurso
    return filtro


def _to_iso(date_str: str | None) -> str | None:
    """Convert ``DD/MM/YYYY`` or ``YYYY-MM-DD`` to ISO 8601 with timezone offset."""
    if not date_str:
        return None
    if "T" in date_str:
        return date_str
    iso = to_iso_date(date_str)
    return f"{iso}T03:00:00.000Z"


def _chave_da_decisao(decisao: dict) -> tuple:
    """Identifica a linha de uma decisão, para retirar a que o portal devolver em duas janelas de data.

    O ``hash`` sozinho não serve: é do texto. Medido em 16/11/2026, em "dano
    moral" de 01/01 a 20/02/2024: 444 das 11.361 linhas repetem o ``hash`` de
    outra, com outro órgão julgador, outra data de publicação ou outro
    processo, e 3 vêm sem ``hash``.
    """
    return (
        decisao.get("hash"),
        decisao.get("numeroProcesso"),
        decisao.get("dataPublicacao"),
        (decisao.get("orgaoJulgador") or {}).get("id"),
    )


def _decisoes(pagina: dict) -> list | None:
    """As decisões de uma página; ``None`` quando a resposta não traz a lista."""
    return itens_json(pagina, "data", "filter", "decisoes")


def _n_resultados(pagina: dict) -> int | None:
    """O ``itemCount`` de uma página; ``None`` quando a resposta não o traz."""
    return contagem_json(pagina, "data", "filter", "itemCount")


def _n_decisoes(pagina: dict) -> int | None:
    return n_itens_json(pagina, "data", "filter", "decisoes")


def _chaves(pagina: dict) -> list[tuple]:
    return [_chave_da_decisao(decisao) for decisao in _decisoes(pagina) or ()]


def cjsg_download(
    pesquisa: str = "",
    paginas=None,
    numero_recurso: str | None = None,
    orgaos: list | None = None,
    relatores: list | None = None,
    classes: list | None = None,
    data_publicacao_inicio: str | None = None,
    data_publicacao_fim: str | None = None,
    segundo_grau: bool = True,
    turmas_recursais: bool = True,
    tipo_acordaos: bool = True,
    tipo_decisoes_monocraticas: bool = True,
    ordenado_por: str = "dataPublicacao",
    items_per_page: int = 10,
    auto_chunk: bool = True,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
) -> list:
    """Baixa os resultados brutos da pesquisa de jurisprudência do TJBA (várias páginas).

    Args:
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira;
            o client passa ``self.sleep_time``.
        pesquisa: Termo de busca.
        paginas (list | range | None): Páginas a baixar (1-based). ``None``
            baixa todas as páginas disponíveis.
        numero_recurso: Número do processo/recurso.
        orgaos: Lista de IDs de órgão julgador.
        relatores: Lista de IDs de relator.
        classes: Lista de IDs de classe.
        data_publicacao_inicio: Data inicial de publicação.
        data_publicacao_fim: Data final de publicação.
        segundo_grau: Inclui resultados do segundo grau.
        turmas_recursais: Inclui resultados das turmas recursais.
        tipo_acordaos: Inclui acórdãos.
        tipo_decisoes_monocraticas: Inclui decisões monocráticas.
        ordenado_por: ``"dataPublicacao"`` ou ``"relevancia"``.
        items_per_page: Resultados por página (default 10).
        auto_chunk: Com ``paginas=None``, divide por data de publicação a busca
            que passa de ``MAX_RESULTS`` (ver
            :func:`juscraper.utils.divisao_por_data.baixar_dividindo_por_data`).
        request_fn: Função HTTP que cuida do retry e do ``raise_for_status``; em
            uso normal, ``TJBAScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), que centraliza o backoff exponencial para
            429/5xx.

    Returns:
        Lista dos dicionários brutos da resposta GraphQL, um por página.

    Raises:
        PaginaInesperadaError: Quando a primeira página pedida não traz o
            ``itemCount``, ou quando uma página dentro do total vem sem a
            lista de decisões, sem decisão ou com as decisões de outra.
    """
    filtro_da_janela = partial(
        _build_filter,
        pesquisa=pesquisa,
        numero_recurso=numero_recurso,
        orgaos=orgaos,
        relatores=relatores,
        classes=classes,
        segundo_grau=segundo_grau,
        turmas_recursais=turmas_recursais,
        tipo_acordaos=tipo_acordaos,
        tipo_decisoes_monocraticas=tipo_decisoes_monocraticas,
        ordenado_por=ordenado_por,
    )

    def _fetch_page(page_number: int, inicio: str | None, fim: str | None) -> dict:
        payload = {
            "operationName": "filter",
            "variables": {
                "decisaoFilter": filtro_da_janela(data_publicacao_inicio=inicio, data_publicacao_fim=fim),
                "pageNumber": page_number,
                "itemsPerPage": items_per_page,
            },
            "query": FILTER_QUERY,
        }
        resp = request_fn("POST", GRAPHQL_URL, json=payload, perfil="cjsg")
        data: dict = resp.json()
        if "errors" in data:
            raise ValueError(f"GraphQL errors: {data['errors']}")
        return data

    if paginas is None and auto_chunk:
        busca: BuscaComTeto[dict] = BuscaComTeto(
            tribunal="TJBA",
            rotulo="data_publicacao",
            teto=MAX_RESULTS,
            por_pagina=items_per_page,
            piso=PISO_DATA_PUBLICACAO,
            buscar=lambda inicio, fim, pagina: _fetch_page(pagina - 1, inicio, fim),
            contar_resultados=_n_resultados,
            itens=_decisoes,
            chave=_chave_da_decisao,
            parse=cjsg_parse,
            sleep_time=sleep_time,
        )
        return baixar_dividindo_por_data(
            busca, to_iso_date(data_publicacao_inicio) or None, to_iso_date(data_publicacao_fim) or None
        )

    def _n_pags(first: dict) -> int:
        return resolve_total_pages(
            _n_resultados(first),
            resultados_por_pagina=items_per_page,
            totais_links=paginas_declaradas_json(first, "data", "filter", "pageCount"),
            tribunal="TJBA",
            n_linhas=_n_decisoes(first),
        )

    return baixar_paginas_pedidas(
        paginas,
        lambda pagina: _fetch_page(pagina - 1, data_publicacao_inicio, data_publicacao_fim),
        _n_pags,
        tribunal="TJBA",
        sleep_time=sleep_time,
        teto=MAX_RESULTS // items_per_page,
        n_itens=_n_decisoes,
        chaves=_chaves,
        itens="decisões",
        contar_resultados=_n_resultados,
    )
