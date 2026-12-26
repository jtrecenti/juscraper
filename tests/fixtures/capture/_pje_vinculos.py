"""Captura dos samples do ``vinculos`` do PJe em HTML, comum ao TRF5 e ao TJPE.

Cada consulta passa pelo ``vinculos`` do raspador, o fluxo de produção, e as páginas saem de um hook na sessão.
"""
from __future__ import annotations

from collections.abc import Callable

import requests

from juscraper.courts._trf.base import TRFConsultaScraper
from juscraper.courts._trf.download import DETAIL_PATH, LISTVIEW_PATH

from ._util import respostas_da_sessao, rotas

PROCESSOS_DO_VINCULOS_PJE = (("detail_derivado.html", "search_derivados.html"),)
"""Os arquivos que citam as mesmas partes, para o ``dump_por_processo``."""


def capturar_vinculos(
    scraper: TRFConsultaScraper,
    principal: str,
    derivado: str,
    descartar: Callable[[requests.Response], bool] = lambda _resp: False,
) -> dict[str, bytes]:
    """``search_derivados.html``, os derivados do ``principal``, e ``detail_derivado.html``, o detalhe do ``derivado``.

    Raises:
        RuntimeError: O raspador não achou o vínculo nos dois sentidos.
    """
    return {
        "search_derivados.html": _paginas(scraper, principal, ("derivado", derivado), descartar)[-1].content,
        "detail_derivado.html": _paginas(scraper, derivado, ("principal", principal), descartar)[-2].content,
    }


def capturar_derivados_incompletos(scraper: TRFConsultaScraper, principal: str, derivado: str) -> bytes:
    """A busca que conta mais derivados de ``principal`` do que mostra; o ``derivado`` é o que ela mostra."""
    return _paginas(scraper, principal, ("derivado", derivado), incompletos=True)[-1].content


def _paginas(
    scraper: TRFConsultaScraper,
    numero: str,
    vinculo: tuple[str, str],
    descartar: Callable[[requests.Response], bool] = lambda _resp: False,
    *,
    incompletos: bool = False,
) -> list[requests.Response]:
    """A busca, o detalhe e a busca por referência de ``numero``, conferidos com o ``vinculo`` esperado."""
    with respostas_da_sessao(scraper.session) as respostas:
        tabela = scraper.vinculos(numero)
    listview, detalhe = scraper.BASE_URL + LISTVIEW_PATH, scraper.BASE_URL + DETAIL_PATH
    validas = [r for r in respostas if r.ok and not r.is_redirect and not descartar(r)]
    # Sem o formulário, e sem as buscas da divisão por data, que vêm depois da inteira.
    paginas = [r for r in validas if rotas([r]) != [f"GET {listview}"]][:3]
    vinculos = list(tabela[["sentido", "processo_vinculado"]].itertuples(index=False, name=None))
    if (
        rotas(paginas) != [f"POST {listview}", f"GET {detalhe}", f"POST {listview}"]
        or vinculo not in vinculos
        or ("nao_informado" in set(tabela["situacao"])) != incompletos
    ):
        raise RuntimeError(
            f"[{scraper.TRIBUNAL_NAME.lower()}] {numero}: esperava o vínculo {vinculo} em busca, detalhe e busca; "
            f"veio {vinculos} em {rotas(paginas)}"
        )
    return paginas
