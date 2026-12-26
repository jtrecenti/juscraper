"""As listas de opções que o portal publica, registradas no ``responses`` a partir dos samples ``opcoes*``.

O raspador as lê na primeira busca com filtro pelo nome (:mod:`juscraper.utils.catalogo`).
"""
from __future__ import annotations

import responses
from responses.matchers import query_param_matcher

from juscraper.aggregators.comunica_cnj.download import TRIBUNAIS_URL as URL_DO_COMUNICA
from juscraper.aggregators.falcao.download import FILTROS_URL as URL_DO_FALCAO
from juscraper.courts.stm.download import BASE_URL as URL_DO_STM
from juscraper.courts.stm.download import build_cjsg_params, params_do_catalogo
from juscraper.courts.stm.listar_processos_download import build_processos_params
from juscraper.courts.tjes.download import BASE_URL as URL_DO_TJES
from juscraper.courts.tjes.parse import CJPG_CORE
from juscraper.courts.tjes.schemas import CAMPOS_POR_CORE
from juscraper.courts.tjpi.download import BASE_URL as URL_DO_TJPI
from juscraper.courts.tjpi.download import TERMO_DO_CATALOGO
from juscraper.courts.tjrn.download import CATALOGOS_URL as URLS_DO_TJRN
from juscraper.courts.tjro.download import AGREGACOES_URL as URL_DO_TJRO
from tests._helpers import load_sample

_JSON = "application/json"
_HTML = "text/html; charset=utf-8"


def _tjrn() -> None:
    for filtro, url in URLS_DO_TJRN.items():
        responses.add(
            responses.GET, url, body=load_sample("tjrn", f"cjsg/opcoes_{filtro}.json"), content_type=_JSON
        )


def _tjes() -> None:
    for core in CAMPOS_POR_CORE:
        pasta = "cjpg" if core == CJPG_CORE else "cjsg"
        responses.add(
            responses.GET, f"{URL_DO_TJES}/facets", body=load_sample("tjes", f"{pasta}/opcoes_{core}.json"),
            content_type=_JSON, match=[query_param_matcher({"core": core})],
        )


def _tjro() -> None:
    responses.add(responses.POST, URL_DO_TJRO, body=load_sample("tjro", "cjsg/opcoes.json"), content_type=_JSON)


def _tjpi() -> None:
    responses.add(
        responses.GET, URL_DO_TJPI, body=load_sample("tjpi", "cjsg/opcoes.html"), content_type=_HTML,
        match=[query_param_matcher({"q": TERMO_DO_CATALOGO})],
    )


def _stm() -> None:
    for pasta, params in (("cjsg", build_cjsg_params("*")), ("processos", build_processos_params(""))):
        responses.add(
            responses.GET, URL_DO_STM, body=load_sample("stm", f"{pasta}/opcoes.html"), content_type=_HTML,
            match=[query_param_matcher(params_do_catalogo(params))],
        )


def _falcao() -> None:
    for colecao in ("acordaos", "recursorevista"):
        responses.add(
            responses.GET, URL_DO_FALCAO, body=load_sample("falcao", f"pesquisa/opcoes_{colecao}.json"),
            content_type=_JSON, match=[query_param_matcher({"colecao": colecao}, strict_match=False)],
        )


def _comunica_cnj() -> None:
    responses.add(
        responses.GET, URL_DO_COMUNICA, body=load_sample("comunica_cnj", "listar_comunicacoes/opcoes.json"),
        content_type=_JSON,
    )


_REGISTRAR = {
    "falcao": _falcao, "comunica_cnj": _comunica_cnj,
    "tjrn": _tjrn, "tjes": _tjes, "tjro": _tjro, "tjpi": _tjpi, "stm": _stm,
}


def registrar_listas(tribunal: str) -> None:
    """Registra as respostas das listas de ``tribunal``; registre-as antes de uma busca sem matcher."""
    _REGISTRAR[tribunal]()


def e_lista(url: str | None) -> bool:
    """Se o pedido foi o de uma lista de opções, e não o de uma busca."""
    url = url or ""
    return (
        url in URLS_DO_TJRN.values()
        or "/facets?" in url
        or url in (URL_DO_TJRO, URL_DO_COMUNICA)
        or url.startswith(URL_DO_FALCAO)
        or f"q={TERMO_DO_CATALOGO}" in url
        or (url.startswith(URL_DO_STM) and url.endswith("rows=1"))
    )


def buscas_feitas() -> list:
    """Os pedidos de busca já feitos, sem os das listas de opções."""
    return [chamada.request for chamada in responses.calls if not e_lista(chamada.request.url)]
