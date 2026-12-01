"""HTTP-level helpers for the TJGO jurisprudence search."""
from __future__ import annotations

import functools
import re

from juscraper.core.avisos import avisar
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    Paginas,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    exigir_pagina,
    extract_count_with_cascade,
)

from .parse import cjsg_parse, n_resultados, resultados_da_pagina

SEARCH_URL = "https://projudi.tjgo.jus.br/ConsultaJurisprudencia"
RESULTS_PER_PAGE = 10

AVISO_TURNSTILE = (
    "TJGO: a busca voltou sem resultados. Desde 12/11/2026 (Projudi 3.194.1) o "
    "portal exige o token Cloudflare Turnstile, que o juscraper não envia, e sem "
    "ele toda busca volta vazia, sem mensagem de erro. Se a busca deveria trazer "
    "resultados, o cjsg do TJGO está bloqueado por esse token."
)

_PAGINA_DA_BUSCA = PaginaEsperada(
    "TJGO",
    "cjsg",
    lambda html: n_resultados(html) is not None,
    "a página da busca (fieldset formLocalizar)",
    "o portal devolveu outra página no lugar da busca, como manutenção ou erro",
)

_PAGINATION_CSS_SELECTORS: tuple[str, ...] = ("legend.formLocalizarLegenda",)
_PAGINATION_REGEXES: tuple[re.Pattern[str], ...] = (
    re.compile(r"(\d[\d\.]*)\s*resultados?\s+encontrados?", re.IGNORECASE),
    re.compile(r"(\d[\d\.]*)\s*resultados?", re.IGNORECASE),
)


def build_cjsg_payload(
    pesquisa: str,
    page: int = 1,
    *,
    id_instancia: str | int = "0",
    id_area: str | int = "0",
    id_serventia_subtipo: str | int = "0",
    numero_processo: str = "",
    data_publicacao_inicio: str = "",
    data_publicacao_fim: str = "",
    qtde_itens_pagina: int = RESULTS_PER_PAGE,
) -> dict:
    """Monta o corpo do formulario da busca do Projudi (TJGO).

    ``page`` e 1-based; o backend usa o deslocamento 0-based
    ``PosicaoPaginaAtual``, calculado aqui. ``cf-turnstile-response`` e
    ``g-recaptcha-response`` vao vazios: desde o Projudi 3.194.1 (12/11/2026) o
    servidor valida o token Cloudflare Turnstile em ``g-recaptcha-response`` e,
    sem ele, devolve o formulario sem resultados e sem erro (ver
    :data:`AVISO_TURNSTILE`).
    """
    return {
        "PaginaAtual": "2",
        "PosicaoPaginaAtual": str(page - 1),
        "Viewstate": "",
        "Texto": pesquisa,
        "Id_Instancia": str(id_instancia),
        "Id_Area": str(id_area),
        "Id_ServentiaSubTipo": str(id_serventia_subtipo),
        "Serventia": "",
        "Id_Serventia": "",
        "Usuario": "",
        "Id_Usuario": "",
        "ArquivoTipo": "",
        "Id_ArquivoTipo": "",
        "ProcessoNumero": numero_processo,
        "DataInicial": data_publicacao_inicio,
        "DataFinal": data_publicacao_fim,
        "cf-turnstile-response": "",
        "g-recaptcha-response": "",
        "Localizar": "Consultar",
        "qtdeItensPagina": str(qtde_itens_pagina),
    }


def _extract_total(html: str) -> int | None:
    """Lê o total do ``legend``; ``None`` sem ele, como na busca vazia ou bloqueada."""
    return extract_count_with_cascade(
        html,
        css_selectors=_PAGINATION_CSS_SELECTORS,
        regex_patterns=_PAGINATION_REGEXES,
    )


def _fetch_page(
    request_fn: RequestFn,
    pesquisa: str,
    page: int,
    id_instancia: str,
    id_area: str,
    id_serventia_subtipo: str,
    data_publicacao_inicio: str,
    data_publicacao_fim: str,
    numero_processo: str,
    qtde_itens_pagina: int,
) -> str:
    payload = build_cjsg_payload(
        pesquisa=pesquisa,
        page=page,
        id_instancia=id_instancia,
        id_area=id_area,
        id_serventia_subtipo=id_serventia_subtipo,
        data_publicacao_inicio=data_publicacao_inicio,
        data_publicacao_fim=data_publicacao_fim,
        numero_processo=numero_processo,
        qtde_itens_pagina=qtde_itens_pagina,
    )
    resp = request_fn("POST", SEARCH_URL, data=payload, perfil="cjsg")
    resp.encoding = "iso-8859-1"
    return exigir_pagina(resp.text, _PAGINA_DA_BUSCA, pagina=page, url=SEARCH_URL)


def cjsg_download(
    pesquisa: str,
    paginas: Paginas | None,
    *,
    request_fn: RequestFn,
    id_instancia: str,
    id_area: str,
    id_serventia_subtipo: str,
    data_publicacao_inicio: str,
    data_publicacao_fim: str,
    numero_processo: str,
    qtde_itens_pagina: int,
    sleep_time: float,
) -> list:
    """Run a TJGO search and return the raw HTML of each page.

    Args:
        pesquisa: Termo de busca livre (campo ``Texto`` do formulario).
        paginas: Paginas 1-based; ``None`` busca todas.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
            Em uso normal e ``TJGOScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``).
        id_instancia: Valor de ``Id_Instancia`` no formulario.
        id_area: Valor de ``Id_Area`` no formulario.
        id_serventia_subtipo: Valor de ``Id_ServentiaSubTipo`` no formulario.
        data_publicacao_inicio: ``DataInicial`` do formulario, ja no formato
            do backend; vazio nao filtra.
        data_publicacao_fim: ``DataFinal`` do formulario, ja no formato do
            backend; vazio nao filtra.
        numero_processo: ``ProcessoNumero`` do formulario; vazio nao filtra.
        qtde_itens_pagina: Resultados por pagina (``qtdeItensPagina``).
        sleep_time: Pausa, em segundos, antes de cada pagina depois da
            primeira.

    Raises:
        PaginaInesperadaError: Uma resposta não é a página da busca; a página
            1 traz resultados sem o total (markup novo) ou mais resultados que
            ele; ou uma página dentro do total vem sem resultados (o bloqueio
            do Turnstile no meio da paginação) ou repete outra. Herda de
            ``ValueError``, o erro levantado antes dela.
    """
    # Prime the session (cookies) with a GET on the form.
    request_fn("GET", SEARCH_URL, perfil="formulario")
    buscar_pagina = functools.partial(
        _fetch_page,
        request_fn=request_fn,
        pesquisa=pesquisa,
        id_instancia=id_instancia,
        id_area=id_area,
        id_serventia_subtipo=id_serventia_subtipo,
        data_publicacao_inicio=data_publicacao_inicio,
        data_publicacao_fim=data_publicacao_fim,
        numero_processo=numero_processo,
        qtde_itens_pagina=qtde_itens_pagina,
    )
    # A busca abre na página 1, que traz o total; ela vai ao laço comum em
    # ``pagina_1``, e as demais saem de ``buscar``.
    first = buscar_pagina(page=1)
    total = _extract_total(first)
    n_linhas = n_resultados(first)
    if not total and not n_linhas:
        # Com o token valido, uma busca sem resultados devolve o mesmo HTML da
        # busca bloqueada; por isso o aviso sai em toda busca vazia. Esse HTML
        # nao traz marcador proprio: a falta de resultados e o unico sinal.
        avisar(AVISO_TURNSTILE)
        contagem: Contagem = Contagem(n_pags=1, n_resultados=total)
    else:
        contagem = contagem_pelos_resultados(
            total, resultados_por_pagina=qtde_itens_pagina, tribunal="TJGO", n_linhas=n_linhas
        )

    return baixar_paginas_pedidas(
        paginas,
        lambda pagina: buscar_pagina(page=pagina),
        contagem,
        tribunal="TJGO",
        ler_parcial=cjsg_parse,
        sleep_time=sleep_time,
        pagina_1=first,
        itens_da_pagina=resultados_da_pagina,
    )
