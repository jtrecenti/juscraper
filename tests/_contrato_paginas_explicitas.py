"""O que outros testes usam de ``test_contrato_paginas_explicitas.py``, fora dele para não os acoplar."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Callable
from functools import partial
from typing import Any, cast
from urllib.parse import parse_qs, urlparse

import responses

from juscraper.courts.tjba import download as tjba_download
from juscraper.courts.tjes import download as tjes_download
from juscraper.courts.tjpa import download as tjpa_download
from juscraper.courts.tjpb import download as tjpb_download
from juscraper.courts.tjpe import download as tjpe_download
from juscraper.courts.tjpi import download as tjpi_download
from juscraper.courts.tjro import download as tjro_download
from juscraper.courts.tjrs import download as tjrs_download
from tests._eproc.trf import url_da_pagina
from tests._helpers import corpo_da_pagina, load_sample, load_sample_bytes
from tests.tjes._cjsg_contract import TAMANHO_DOS_SAMPLES as TAMANHO_TJES
from tests.tjpb._helpers import add_get_classes
from tests.tjsc._cjsg_contract import AJAX_URL, SEARCH_URL


def _registrar_tjrn() -> None:
    responses.add_callback(
        responses.POST,
        "https://jurisprudencia.tjrn.jus.br/api/pesquisar",
        callback=lambda request: (
            200,
            {},
            corpo_da_pagina(load_sample("tjrn", "cjsg/results_normal_page_01.json"), _pagina_tjrn(request)),
        ),
        content_type="application/json",
    )


def _pagina_tjrn(request) -> int:
    return cast("int", json.loads(request.body)["page"])


def _registrar_tjpe(total: int = 1000) -> None:
    """A página 1 do sample (100 decisões) em toda página, com ``X-Total-Count`` de ``total`` (10 páginas).

    A contagem do TJPE vem no cabeçalho; a página 2 do sample, de 30
    decisões, levantaria pela conferência numa página que não é a última.
    """
    corpo = json.dumps(json.loads(load_sample("tjpe", "cjsg/results_normal_page_01.json"))["corpo"])
    responses.add_callback(
        responses.GET,
        tjpe_download.SEARCH_URL,
        callback=lambda request: (200, {"X-Total-Count": str(total)}, corpo_da_pagina(corpo, _pagina_tjpe(request))),
        content_type="application/json",
    )


def _pagina_tjpe(request) -> int:
    """``page`` é 0-based na API do TJPE."""
    return int(parse_qs(urlparse(request.url).query)["page"][0]) + 1


def _registrar_eproc(sigla: str, urls: tuple[str, str]) -> None:
    """A página 1 tem um endereço, e as seguintes, outro."""
    corpo = load_sample_bytes(sigla, "cjsg/results_normal_page_02.html")
    for url in urls:
        responses.add_callback(
            responses.POST,
            url,
            callback=lambda request: (200, {}, corpo_da_pagina(corpo, _pagina_do_eproc(request))),
            content_type="text/html; charset=iso-8859-1",
        )


def _pagina_do_eproc(request) -> int:
    return int(parse_qs(request.body)["hdnPaginaAtual"][0])


def _pagina_tjba(request) -> int:
    return cast("int", json.loads(request.body)["variables"]["pageNumber"]) + 1


def _pagina_tjpa(request) -> int:
    return cast("int", json.loads(request.body)["page"]) + 1


def _pagina_tjpb(request) -> int | None:
    """O GET do token, que antecede as buscas, não é página."""
    return cast("int", json.loads(request.body)["page"]) if request.method == "POST" else None


def _pagina_tjro(request) -> int:
    return cast("int", json.loads(request.body)["from"]) // tjro_download.RESULTS_PER_PAGE + 1


def _pagina_tjrs(request) -> int:
    """A página vai em ``pagina_atual`` dos parâmetros Solr, codificados dentro do corpo."""
    return int(parse_qs(parse_qs(request.body)["parametros"][0])["pagina_atual"][0])


def _pagina_da_query(request) -> int:
    return int(parse_qs(urlparse(request.url).query)["page"][0])


# Busca de cada portal de uma URL só: método, URL, extensão dos samples e
# leitura da página pedida.
BUSCAS = {
    "tjba": (responses.POST, tjba_download.GRAPHQL_URL, "json", _pagina_tjba),
    "tjes": (responses.GET, f"{tjes_download.BASE_URL}/search", "json", _pagina_da_query),
    "tjpa": (responses.POST, tjpa_download.BASE_URL, "json", _pagina_tjpa),
    "tjpb": (responses.POST, tjpb_download.SEARCH_URL, "json", _pagina_tjpb),
    "tjpi": (responses.GET, tjpi_download.BASE_URL, "html", _pagina_da_query),
    "tjro": (responses.POST, tjro_download.BASE_URL, "json", _pagina_tjro),
    "tjrs": (responses.POST, tjrs_download.BASE_URL, "json", _pagina_tjrs),
}

# O que vai ao ``cjsg`` além da pesquisa: o tamanho de página dos samples, menor que o padrão destes raspadores.
ARGUMENTOS: defaultdict[str, dict[str, Any]] = defaultdict(
    dict, {"tjba": {"tamanho_pagina": 10}, "tjes": {"tamanho_pagina": TAMANHO_TJES}}
)

MODULOS_COM_TETO = {"tjba": tjba_download, "tjpb": tjpb_download, "tjro": tjro_download}


def _sample(tribunal: str, nome: str) -> str:
    return load_sample(tribunal, f"cjsg/{nome}.{BUSCAS[tribunal][2]}")


def registrar_busca(tribunal: str, sample: str = "results_normal_page_02", corpo_de=None) -> None:
    """Registra a busca do portal: responde ``sample`` a toda página, ou ``corpo_de(pagina)``.

    O ``sample`` sai com os ids marcados com a página (``corpo_da_pagina``): a
    conferência recusa a página que repete os itens de outra.
    """
    metodo, url, extensao, pagina_de = BUSCAS[tribunal]
    corpo = _sample(tribunal, sample)
    if tribunal == "tjpb":
        add_get_classes()
    responses.add_callback(
        metodo,
        url,
        callback=lambda request: (
            200,
            {},
            (corpo_de or partial(corpo_da_pagina, corpo))(cast("int", pagina_de(request))),
        ),
        content_type="text/html; charset=utf-8" if extensao == "html" else "application/json",
    )


def _registrar_alem_do_total(tribunal: str, ajustar: Callable[[dict, int], object] | None = None) -> None:
    """A busca do ``alem_do_total`` (total dentro do teto) com as decisões da página 2 em toda página pedida.

    O sample é a resposta a uma página além do total, sem decisões; a página
    dentro do total sem decisões levantaria pela conferência. ``ajustar`` recebe
    a resposta e o número de decisões por página, para mudar o total.
    """
    dados = json.loads(_sample(tribunal, "alem_do_total"))
    *caminho, campo = MODULOS_COM_TETO[tribunal]._RESPOSTA.itens  # noqa: SLF001 - caminho declarado no download
    destino, origem = dados, json.loads(_sample(tribunal, "results_normal_page_02"))
    for chave in caminho:
        destino, origem = destino[chave], origem[chave]
    destino[campo] = origem[campo]
    if ajustar is not None:
        ajustar(dados, len(origem[campo]))
    corpo = json.dumps(dados)
    registrar_busca(tribunal, corpo_de=partial(corpo_da_pagina, corpo))


# Por portal: registro das respostas, leitura da página pedida e uma página
# além do total da busca do sample (no TJBA, no TJPB e no TJRO, a do ``alem_do_total``;
# no TJPA, a de três dias com 643 decisões, 7 páginas, porque a página além da 100 levanta).
PORTAIS: dict[str, tuple[Callable[[], None], Callable[..., int | None], int]] = {
    "tjba": (partial(_registrar_alem_do_total, "tjba"), _pagina_tjba, 901),
    "tjes": (partial(registrar_busca, "tjes"), _pagina_da_query, 10**6),
    "tjpa": (partial(registrar_busca, "tjpa", "janela_abaixo_do_teto"), _pagina_tjpa, 8),
    "tjpb": (partial(_registrar_alem_do_total, "tjpb"), _pagina_tjpb, 901),
    "tjpe": (_registrar_tjpe, _pagina_tjpe, 11),
    "tjpi": (partial(registrar_busca, "tjpi"), _pagina_da_query, 10**6),
    "tjrn": (_registrar_tjrn, _pagina_tjrn, 10**6),
    "tjro": (partial(_registrar_alem_do_total, "tjro"), _pagina_tjro, 501),
    "tjrs": (partial(registrar_busca, "tjrs"), _pagina_tjrs, 10**6),
    "tjsc": (partial(_registrar_eproc, "tjsc", (SEARCH_URL, AJAX_URL)), _pagina_do_eproc, 10**6),
    **{
        sigla: (
            partial(_registrar_eproc, sigla, (url_da_pagina(sigla, 1), url_da_pagina(sigla, 2))),
            _pagina_do_eproc,
            10**6,
        )
        for sigla in ("trf2", "trf4")
    },
}
