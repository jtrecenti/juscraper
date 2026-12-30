"""A "Pesquisa por Número" dos acórdãos do TJMG, que a busca por palavras não substitui.

O formulário é outro, e só recebe o número CNJ com a máscara. Medido em 29/12/2026:

- com vários acórdãos, a resposta é a lista da busca comum; com um só, é a página dele (o "Espelho do Acórdão"), sem
  lista; com nenhum, é o formulário com "Acórdão não encontrado.";
- a lista vem inteira numa página: o portal ignora ``paginaNumero`` e ``linhasPorPagina``, e a página 2 de 2 traz os
  mesmos acórdãos da 1.
"""
from __future__ import annotations

import re

import requests

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import Contagem, baixar_paginas_pedidas, contagem_pelos_resultados
from juscraper.utils.pagination.laco import OpcoesDoLaco
from juscraper.utils.pagination.retomada import Retomada

from .download import BASE, fetch_page_revalidating, resolver_nomes_e_captcha, total_de_linhas
from .parse import INICIO_DO_ACORDAO, cjsg_parse, e_espelho, id_do_acordao, levantar_se_sem_lista
from .schemas import InputCJSGTJMG

NUMERO_URL = f"{BASE}/pesquisaNumeroCNJEspelhoAcordao.do"

_NAO_ENCONTRADO_RE = re.compile(r'<p class="aviso">\s*Acórdão não encontrado\.', re.IGNORECASE)


def _total(html: str) -> int | None:
    """Quantos acórdãos o portal diz ter do número; ``None`` na página que não é resposta desta busca."""
    if e_espelho(html):
        return 1
    if _NAO_ENCONTRADO_RE.search(html):
        return 0
    return total_de_linhas(html)


def _itens(html: str) -> tuple[int, list[str | None]] | None:
    """``(quantos, chaves)`` dos acórdãos da página, para a conferência do laço."""
    if e_espelho(html):
        return 1, [None]
    if _NAO_ENCONTRADO_RE.search(html):
        return 0, []
    blocos = html.split(INICIO_DO_ACORDAO)[1:]
    return (len(blocos), [id_do_acordao(bloco) for bloco in blocos]) if blocos else None


def numero_download(
    inp: InputCJSGTJMG,
    *,
    sleep_time: float,
    request_fn: RequestFn,
    session: requests.Session,
    retomada: Retomada | None = None,
) -> list[str]:
    """Os acórdãos do ``numero_processo`` de ``inp``, num pedido depois do captcha.

    Raises:
        BuscaRecusadaError: O formulário volta com a recusa do portal.
        TJMGBuscaSemListaError: A página traz o erro do banco.
        PaginaInesperadaError: A resposta não é nenhuma das três da busca, ou lista menos acórdãos do que conta.
    """
    params = {
        "numeroRegistro": "1",
        "totalLinhas": "1",
        "linhasPorPagina": str(inp.tamanho_pagina),
        "numeroUnico": inp.numero_processo or "",
        "pesquisaNumeroCNJ": "Pesquisar",
    }

    def buscar(_pagina: int) -> str:
        resolver_nomes_e_captcha(lambda _pedir: None, request_fn=request_fn, session=session, sleep_time=sleep_time)
        return fetch_page_revalidating(request_fn, session, params, url=NUMERO_URL)

    def contar(html: str) -> Contagem:
        levantar_se_sem_lista(html)
        total, itens = _total(html), _itens(html)
        if total is None or itens is None or itens[0] != total:
            raise PaginaInesperadaError(
                f"TJMG: a pesquisa por número respondeu com {itens[0] if itens else 'nenhum'} acórdão(s) na página e "
                f"total {total}. O portal pode ter mudado, e a lista não é dada por completa.",
                tribunal="TJMG",
                etapa="pesquisa por número",
                url=NUMERO_URL,
            )
        # Tudo numa página, qualquer que seja o total.
        return contagem_pelos_resultados(total, resultados_por_pagina=max(total, 1), tribunal="TJMG")

    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        buscar,
        contar,
        OpcoesDoLaco(
            tribunal="TJMG",
            ler_parcial=cjsg_parse,
            sleep_time=sleep_time,
            itens_da_pagina=_itens,
            itens="acórdãos",
            retomada=retomada,
        ),
    )
