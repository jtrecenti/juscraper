"""Functions for downloading specific to TJDFT."""
from __future__ import annotations

from typing import TYPE_CHECKING

from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.pagination import Contagem, RespostaJson, Retomada, baixar_paginas_pedidas

from .parse import cjsg_tabela

if TYPE_CHECKING:
    from .schemas import InputCJSGTJDFT

BASE_URL = "https://jurisdf.tjdft.jus.br/api/v1/pesquisa"
# Maior ``tamanho`` que a API aceita; acima disso ela responde HTTP 400.
MAX_TAMANHO_PAGINA = 40


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("hits", "value"), ("registros",), "uuid")


def _termos_acessorios(inp: InputCJSGTJDFT) -> list[dict]:
    """Os filtros de data de ``inp`` como entradas de ``termosAcessorios``.

    As datas chegam já em ``BACKEND_DATE_FORMAT`` (``%Y-%m-%d``), convertidas
    por ``apply_input_pipeline_search`` no client. Cada intervalo só vale com
    as duas pontas.
    """
    termos: list[dict] = []
    if inp.data_julgamento_inicio and inp.data_julgamento_fim:
        termos.append(
            {"campo": "dataJulgamento", "valor": f"entre {inp.data_julgamento_inicio} e {inp.data_julgamento_fim}"}
        )
    if inp.data_publicacao_inicio and inp.data_publicacao_fim:
        termos.append(
            {"campo": "dataPublicacao", "valor": f"entre {inp.data_publicacao_inicio} e {inp.data_publicacao_fim}"}
        )
    return termos


def build_cjsg_payload(inp: InputCJSGTJDFT, pagina: int) -> dict:
    """Monta o corpo JSON enviado à API de pesquisa de jurisprudência do TJDFT.

    ``pagina`` vai como está no campo ``pagina`` da API, que conta a partir de
    0: a primeira página de resultados é ``pagina=0``. ``cjsg_download`` recebe
    páginas 1-based e subtrai 1.

    ``buscar_em="inteiro_teor"`` liga ``inteiroTeor``, que soma o inteiro
    teor aos campos buscados. Os intervalos de data de ``inp`` viram
    ``termosAcessorios`` (:func:`_termos_acessorios`).

    Compartilhado entre o scraper e o script de captura offline, para que os
    dois sigam o mesmo contrato da API.

    Args:
        inp: Entrada validada de ``cjsg``, com as datas já no formato do backend.
        pagina: Página 0-based, como a API a recebe.

    Returns:
        O corpo JSON da requisição.
    """
    return {
        "query": inp.pesquisa,
        "termosAcessorios": _termos_acessorios(inp),
        "pagina": pagina,
        "tamanho": inp.tamanho_pagina,
        "sinonimos": inp.sinonimos,
        "espelho": inp.espelho,
        "inteiroTeor": inp.buscar_em == "inteiro_teor",
        "retornaInteiroTeor": False,
        "retornaTotalizacao": True,
    }


def cjsg_download(
    inp: InputCJSGTJDFT,
    *,
    request_fn: RequestFn,
    sleep_time: float,
    base_url: str = BASE_URL,
    retomada: Retomada | None = None,
) -> list[dict]:
    """Baixa os registros brutos da pesquisa de jurisprudência do TJDFT.

    Args:
        inp: Entrada validada de ``cjsg``: termo, ``paginas`` (1-based;
            ``None`` baixa todas), ``sinonimos``, ``espelho``, ``buscar_em``,
            ``tamanho_pagina`` (campo ``tamanho``, até
            :data:`MAX_TAMANHO_PAGINA`) e as datas, já em ``%Y-%m-%d``. Cada
            intervalo de data só vale com as duas pontas: o par vira o termo
            acessório ``dataJulgamento`` ou ``dataPublicacao``.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
            Em uso normal e ``TJDFTScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``).
        sleep_time: Pausa, em segundos, antes de cada página depois da
            primeira; o client passa ``self.sleep_time``.
        base_url: URL do endpoint de pesquisa.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.

    Returns:
        Os registros do JSON da API, na ordem das páginas.

    Raises:
        PaginaInesperadaError: Quando a primeira página pedida não traz
            ``hits.value``, ou quando uma página dentro do total vem sem a
            lista ``registros``, sem registro ou com os registros de outra.
    """
    headers = {"Content-Type": "application/json"}

    def _fetch_page(pagina: int) -> dict:
        payload = build_cjsg_payload(inp, pagina - 1)
        resp = request_fn("POST", base_url, json=payload, headers=headers, perfil="cjsg")
        return exigir_json(resp, dict)

    def _contagem(data: dict) -> Contagem:
        return _RESPOSTA.contagem(data, resultados_por_pagina=inp.tamanho_pagina, tribunal="TJDFT")

    pages = baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        _fetch_page,
        _contagem,
        tribunal="TJDFT",
        ler_parcial=lambda baixadas: cjsg_tabela(_registros(baixadas)),
        sleep_time=sleep_time,
        itens_da_pagina=_RESPOSTA.itens_da_pagina,
        itens="registros",
        retomada=retomada,
    )
    return _registros(pages)


def _registros(pages: list[dict]) -> list[dict]:
    """Os registros das respostas da API, na ordem das páginas."""
    return [registro for data in pages for registro in data.get("registros", [])]
