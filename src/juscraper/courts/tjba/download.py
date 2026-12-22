"""Downloads raw results from the TJBA jurisprudence search (GraphQL API)."""

from datetime import date

from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.divisao_por_data import BuscaComTeto, baixar_com_teto, leitores_json
from juscraper.utils.pagination import RespostaJson, Retomada, paginas_declaradas_json

from .exceptions import DecisoesNaoServidasWarning
from .parse import cjsg_parse
from .schemas import InputCJSGTJBA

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

# No máximo, as passadas extras pelas páginas de uma janela com menos decisões distintas que o total; duas seguidas
# sem decisão nova as encerram. Medido em 16/12/2026, o portal não tem ordem estável (``ordenadoPor`` só aceita
# ``dataPublicacao`` e ``relevancia``): em 14/03/2024 (1.020 decisões, 10 por página), uma passada trouxe 996
# distintas, duas passadas 1.016, e mais duas, nada a mais: o portal informa 1.020 e serve 1.016.
REPASSADAS = 4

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


def _build_filter(inp: InputCJSGTJBA, inicio: str | None, fim: str | None) -> dict:
    """Monta o ``DecisaoFilter`` da consulta GraphQL com os filtros de ``inp`` e a janela de publicação.

    Args:
        inp: Filtros já validados por :class:`InputCJSGTJBA`.
        inicio: Data inicial de publicação da janela, em ``AAAA-MM-DD``;
            ``None`` usa :data:`PISO_DATA_PUBLICACAO`.
        fim: Data final de publicação da janela, no mesmo formato; ``None``
            não manda ``dataFinal``.

    Returns:
        O dicionário de ``variables.decisaoFilter``.
    """
    filtro = {
        "assunto": inp.pesquisa or "",
        "orgaos": inp.orgaos or [],
        "relatores": inp.relatores or [],
        "classes": inp.classe or [],
        "dataInicial": _to_iso(inicio or PISO_DATA_PUBLICACAO.isoformat()),
        "segundoGrau": inp.segundo_grau,
        "turmasRecursais": inp.turmas_recursais,
        "tipoAcordaos": inp.tipo_acordaos,
        "tipoDecisoesMonocraticas": inp.tipo_decisoes_monocraticas,
        "ordenadoPor": inp.ordenado_por,
    }
    if fim:
        filtro["dataFinal"] = _to_iso(fim)
    if inp.numero_recurso:
        filtro["numeroRecurso"] = inp.numero_recurso
    return filtro


def _to_iso(date_str: str | None) -> str | None:
    """O instante ISO 8601 da data ``AAAA-MM-DD`` (o ``BACKEND_DATE_FORMAT`` do schema), com o fuso."""
    if not date_str:
        return None
    if "T" in date_str:
        return date_str
    # ``T03:00:00.000Z`` é a meia-noite de Brasília, como o portal envia, e
    # o fim nesse instante não perde o dia final: a API guarda só a data.
    # Medido em 29/11/2026: ``dataPublicacao`` vem sempre em ``T03:00:00Z``, e
    # de 14/03/2024 a 14/03/2024 deu 1.020 decisões, de 15/03 a 15/03, 753, e
    # de 14/03 a 15/03, 1.773 (a soma, sem perder nem repetir dia).
    return f"{date_str}T03:00:00.000Z"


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


# As colunas da tabela com os campos de ``_chave_da_decisao``, que conferem a decisão repetida na tabela.
COLUNAS_DA_DECISAO = ["hash", "processo", "data_publicacao", "orgao_julgador_id"]

# Onde a resposta traz a contagem, as decisões e a chave de cada uma.
_RESPOSTA = RespostaJson(("data", "filter", "itemCount"), ("data", "filter", "decisoes"), _chave_da_decisao)


def cjsg_download(
    inp: InputCJSGTJBA, *, request_fn: RequestFn, sleep_time: float = 1.0, retomada: Retomada | None = None
) -> list:
    """Baixa os resultados brutos da pesquisa de jurisprudência do TJBA (várias páginas).

    Args:
        inp: Filtros já validados por :class:`InputCJSGTJBA`. As páginas
            saem de ``inp.paginas_normalizadas`` (``None`` baixa todas); as
            datas de publicação, em ``AAAA-MM-DD`` (o ``BACKEND_DATE_FORMAT``
            do schema), limitam a busca; ``inp.tamanho_pagina`` é o número de
            resultados por página; e ``inp.auto_chunk``, com ``paginas=None``,
            divide por data de publicação a busca que passa de
            ``MAX_RESULTS`` (ver
            :func:`juscraper.utils.divisao_por_data.baixar_dividindo_por_data`).
        request_fn: Função HTTP que cuida do retry e do ``raise_for_status``; em
            uso normal, ``TJBAScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), que centraliza o backoff exponencial para
            429/5xx.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira;
            o client passa ``self.sleep_time``.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.

    Returns:
        Lista dos dicionários brutos da resposta GraphQL, um por página.

    Raises:
        PaginaInesperadaError: Quando a primeira página pedida não traz o
            ``itemCount``, ou quando uma página dentro do total vem sem a
            lista de decisões, sem decisão ou com as decisões de outra.
    """
    def _fetch_page(page_number: int, inicio: str | None, fim: str | None) -> dict:
        payload = {
            "operationName": "filter",
            "variables": {
                "decisaoFilter": _build_filter(inp, inicio, fim),
                "pageNumber": page_number,
                "itemsPerPage": inp.tamanho_pagina,
            },
            "query": FILTER_QUERY,
        }
        resp = request_fn("POST", GRAPHQL_URL, json=payload, perfil="cjsg")
        data: dict = exigir_json(resp, dict)
        if "errors" in data:
            raise ValueError(f"GraphQL errors: {data['errors']}")
        return data

    busca: BuscaComTeto[dict] = BuscaComTeto(
        **leitores_json(_RESPOSTA),
        tribunal="TJBA",
        rotulo="data_publicacao",
        teto=MAX_RESULTS,
        por_pagina=inp.tamanho_pagina,
        piso=PISO_DATA_PUBLICACAO,
        buscar=lambda inicio, fim, pagina: _fetch_page(pagina - 1, inicio, fim),
        parse=cjsg_parse,
        sleep_time=sleep_time,
        nome_dos_itens="decisões",
        paginas_declaradas=lambda pagina: paginas_declaradas_json(pagina, "data", "filter", "pageCount"),
        repassadas=REPASSADAS,
        aviso_do_repasse=DecisoesNaoServidasWarning,
    )
    return baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        inp.data_publicacao_inicio,
        inp.data_publicacao_fim,
        auto_chunk=inp.auto_chunk,
        retomada=retomada,
    )
