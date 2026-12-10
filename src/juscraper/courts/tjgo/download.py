"""HTTP-level helpers for the TJGO jurisprudence search."""
from __future__ import annotations

import functools
import re

from juscraper.core.avisos import avisar
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    Retomada,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    exigir_pagina,
    extract_count_with_cascade,
)

from .parse import cjsg_parse, n_resultados, resultados_da_pagina
from .schemas import InputCJSGTJGO
from .sessao import COMO_AUTORIZAR, conferir_sessao

SEARCH_URL = "https://projudi.tjgo.jus.br/ConsultaJurisprudencia"

AVISO_TURNSTILE = (
    "TJGO: a busca voltou sem resultados. Desde 12/11/2026 (Projudi 3.194.1) o "
    "portal só busca numa sessão autorizada pelo Cloudflare Turnstile, e sem ela "
    "toda busca volta vazia, sem mensagem de erro. Se a busca deveria trazer "
    "resultados, passe uma sessão autorizada. " + COMO_AUTORIZAR
)

AVISO_SESSAO_SEM_RESULTADOS = (
    "TJGO: a busca voltou sem resultados na sessão informada em jsessionid. Se ela "
    "deveria trazer resultados, a sessão não passou pelo Cloudflare Turnstile: copie "
    "o cookie depois de uma busca que trouxe resultados no navegador. " + COMO_AUTORIZAR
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


def build_cjsg_payload(inp: InputCJSGTJGO, page: int = 1) -> dict:
    """Monta o corpo do formulario da busca do Projudi (TJGO).

    ``page`` e 1-based; o backend usa o deslocamento 0-based
    ``PosicaoPaginaAtual``, calculado aqui. ``cf-turnstile-response`` e
    ``g-recaptcha-response`` vao vazios: desde o Projudi 3.194.1 (12/11/2026) o
    servidor valida o token Cloudflare Turnstile em ``g-recaptcha-response`` só
    até a sessão ser autorizada; a sessão autorizada (``jsessionid``, ver
    :mod:`.sessao`) dispensa o token, e a outra devolve o formulario sem
    resultados e sem erro (ver :data:`AVISO_TURNSTILE`).

    Args:
        inp: Entrada validada de ``cjsg``, com as datas ja no formato do
            backend (``DD/MM/AAAA``). Filtro ausente vai vazio.
        page: Pagina 1-based.
    """
    return {
        "PaginaAtual": "2",
        "PosicaoPaginaAtual": str(page - 1),
        "Viewstate": "",
        "Texto": inp.pesquisa or "",
        "Id_Instancia": str(inp.id_instancia),
        "Id_Area": str(inp.id_area),
        "Id_ServentiaSubTipo": str(inp.id_serventia_subtipo),
        "Serventia": "",
        "Id_Serventia": "",
        "Usuario": "",
        "Id_Usuario": "",
        "ArquivoTipo": "",
        "Id_ArquivoTipo": "",
        "ProcessoNumero": inp.numero_processo or "",
        "DataInicial": inp.data_publicacao_inicio or "",
        "DataFinal": inp.data_publicacao_fim or "",
        "cf-turnstile-response": "",
        "g-recaptcha-response": "",
        "Localizar": "Consultar",
        "qtdeItensPagina": str(inp.tamanho_pagina),
    }


def _extract_total(html: str) -> int | None:
    """Lê o total do ``legend``; ``None`` sem ele, como na busca vazia ou bloqueada."""
    return extract_count_with_cascade(
        html,
        css_selectors=_PAGINATION_CSS_SELECTORS,
        regex_patterns=_PAGINATION_REGEXES,
    )


def _fetch_page(request_fn: RequestFn, inp: InputCJSGTJGO, page: int, *, sessao_informada: bool) -> str:
    payload = build_cjsg_payload(inp, page)
    resp = request_fn("POST", SEARCH_URL, data=payload, perfil="cjsg")
    if sessao_informada:
        conferir_sessao(resp)
    resp.encoding = "iso-8859-1"
    return exigir_pagina(resp.text, _PAGINA_DA_BUSCA, pagina=page, url=SEARCH_URL)


def cjsg_download(
    inp: InputCJSGTJGO,
    *,
    request_fn: RequestFn,
    sleep_time: float,
    retomada: Retomada | None = None,
    sessao_informada: bool = False,
) -> list:
    """Faz a busca no TJGO e devolve o HTML bruto de cada página.

    Args:
        inp: Entrada validada de ``cjsg``: a pesquisa, as paginas
            (``inp.paginas_normalizadas``; ``None`` busca todas), os filtros
            do formulario e o tamanho da pagina (``qtdeItensPagina``), com
            as datas ja no formato do backend. Ver :func:`build_cjsg_payload`.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
            Em uso normal e ``TJGOScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``).
        sleep_time: Pausa, em segundos, antes de cada pagina depois da
            primeira.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio e
            as tabelas ficam na pasta.
        sessao_informada: Se a sessão de ``request_fn`` é a autorizada que
            quem usa passou em ``jsessionid``. Com ela, cada resposta é
            conferida por :func:`.sessao.conferir_sessao`, e a busca vazia
            avisa que a sessão pode não ter passado pelo Turnstile.

    Raises:
        PaginaInesperadaError: Uma resposta não é a página da busca; a página
            1 traz resultados sem o total (markup novo) ou mais resultados que
            ele; ou uma página dentro do total vem sem resultados (o bloqueio
            do Turnstile no meio da paginação) ou repete outra. Herda de
            ``ValueError``, o erro levantado antes dela.
        SessaoTJGOExpiradaError: A sessão informada venceu, e o portal abriu
            outra, antes de uma página ou no meio da paginação.
    """
    # Prime the session (cookies) with a GET on the form.
    formulario = request_fn("GET", SEARCH_URL, perfil="formulario")
    if sessao_informada:
        conferir_sessao(formulario)
    buscar_pagina = functools.partial(_fetch_page, request_fn, inp, sessao_informada=sessao_informada)
    # A busca abre na página 1, que traz o total; ela vai ao laço comum em
    # ``pagina_1``, e as demais saem de ``buscar``.
    first = buscar_pagina(page=1)
    total = _extract_total(first)
    n_linhas = n_resultados(first)
    if not total and not n_linhas:
        # Com o token valido, uma busca sem resultados devolve o mesmo HTML da
        # busca bloqueada; por isso o aviso sai em toda busca vazia. Esse HTML
        # nao traz marcador proprio: a falta de resultados e o unico sinal.
        avisar(AVISO_SESSAO_SEM_RESULTADOS if sessao_informada else AVISO_TURNSTILE)
        contagem: Contagem = Contagem(n_pags=1, n_resultados=total)
    else:
        contagem = contagem_pelos_resultados(
            total, resultados_por_pagina=inp.tamanho_pagina, tribunal="TJGO", n_linhas=n_linhas
        )

    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        lambda pagina: buscar_pagina(page=pagina),
        contagem,
        tribunal="TJGO",
        ler_parcial=cjsg_parse,
        sleep_time=sleep_time,
        pagina_1=first,
        itens_da_pagina=resultados_da_pagina,
        retomada=retomada,
    )
