"""Pedidos da busca de jurisprudência do TJGO (Projudi), com o token do Turnstile."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

from juscraper.core.exceptions import CaptchaEsgotadoError, PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    Retomada,
    baixar_paginas_pedidas,
    coleta_completa,
    contagem_pelos_resultados,
    exigir_pagina,
    extract_count_with_cascade,
)
from juscraper.utils.pagination.laco import OpcoesDoLaco

from .parse import cjsg_parse, mensagem_do_portal, n_resultados, resultados_da_pagina
from .schemas import InputCJSGTJGO
from .turnstile import PAGINA_DA_BUSCA, TOKENS_POR_PAGINA, recusou

SEARCH_URL = PAGINA_DA_BUSCA

# A página do Projudi é ISO-8859-1, e o servidor lê o corpo da busca nessa
# codificação: "usucapião" em UTF-8 vira a busca por "usucapiÃ£o" (23/12/2026).
CODIFICACAO = "iso-8859-1"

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


class TurnstileRecusadoError(CaptchaEsgotadoError):
    """O Projudi recusou o token do Turnstile em todas as tentativas de uma página."""


def build_cjsg_payload(inp: InputCJSGTJGO, page: int, token: str) -> dict[str, bytes]:
    """Monta o corpo do formulário da busca do Projudi, já em ISO-8859-1.

    ``page`` é 1-based; o backend usa o deslocamento 0-based
    ``PosicaoPaginaAtual``, calculado aqui. O ``token`` do Turnstile vai em
    ``g-recaptcha-response``, o campo que o servidor confere, e em
    ``cf-turnstile-response``, como o formulário o manda; vazio, nas páginas
    seguintes da busca que a sessão já abriu. O caractere fora do ISO-8859-1
    vai como referência numérica (``&#8212;``), como o navegador o manda.

    Args:
        inp: Entrada validada de ``cjsg``, com as datas já no formato do
            backend (``DD/MM/AAAA``). Filtro ausente vai vazio.
        page: Página 1-based.
        token: Token do Turnstile; vazio na página seguinte da mesma busca.
    """
    campos = {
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
        "cf-turnstile-response": token,
        "g-recaptcha-response": token,
        "Localizar": "Consultar",
        "qtdeItensPagina": str(inp.tamanho_pagina),
    }
    return {campo: valor.encode(CODIFICACAO, errors="xmlcharrefreplace") for campo, valor in campos.items()}


def _extract_total(html: str) -> int | None:
    """Lê o total do ``legend``; ``None`` sem ele, como na busca vazia."""
    return extract_count_with_cascade(
        html,
        css_selectors=_PAGINATION_CSS_SELECTORS,
        regex_patterns=_PAGINATION_REGEXES,
    )


class _BuscaNoProjudi:
    """As páginas de uma busca, na sessão HTTP do raspador.

    A página pedida com um token autoriza a sessão para as seguintes da mesma
    busca, que vão sem token. A recusa desautoriza a sessão, e a página é
    pedida de novo com um token novo; a página ``n`` com token também abre a
    busca, de modo que a retomada que começa no meio não precisa da página 1.
    """

    def __init__(self, inp: InputCJSGTJGO, request_fn: RequestFn, gerar_token: Callable[[], str]) -> None:
        self._inp = inp
        self._request_fn = request_fn
        self._gerar_token = gerar_token
        self._autorizada = False

    def pagina(self, page: int) -> str:
        for _ in range(TOKENS_POR_PAGINA):
            token = "" if self._autorizada else self._gerar_token()
            resp = self._request_fn(
                "POST", SEARCH_URL, data=build_cjsg_payload(self._inp, page, token), perfil="cjsg"
            )
            resp.encoding = CODIFICACAO
            self._autorizada = not recusou(resp.text)
            if self._autorizada:
                html = exigir_pagina(resp.text, _PAGINA_DA_BUSCA, pagina=page, url=SEARCH_URL)
                aviso = mensagem_do_portal(html)
                if aviso:
                    # Sem o aviso, a busca que o Projudi não fez ("É necessário informar algum filtro da
                    # pesquisa.") voltava como a busca sem resultados.
                    raise PaginaInesperadaError(
                        f"TJGO cjsg: o Projudi não fez a busca e respondeu {aviso!r}.",
                        tribunal="TJGO", etapa="cjsg", pagina=page, url=SEARCH_URL,
                    )
                return html
        raise TurnstileRecusadoError(
            f"TJGO cjsg: o Projudi recusou o token do Turnstile {TOKENS_POR_PAGINA} vezes na página {page} "
            '("O sistema de proteção identificou um comportamento incomum"). Espere alguns minutos e tente de novo.'
        )


def cjsg_download(
    inp: InputCJSGTJGO,
    *,
    request_fn: RequestFn,
    gerar_token: Callable[[], str],
    sleep_time: float,
    retomada: Retomada | None = None,
) -> list:
    """Faz a busca no TJGO e devolve o HTML bruto de cada página.

    Args:
        inp: Entrada validada de ``cjsg``: a pesquisa, as páginas
            (``inp.paginas_normalizadas``; ``None`` busca todas), os filtros
            do formulário e o tamanho da página (``qtdeItensPagina``), com
            as datas já no formato do backend. Ver :func:`build_cjsg_payload`.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        gerar_token: Devolve um token novo do Turnstile a cada chamada
            (:class:`~juscraper.courts.tjgo.turnstile.TokensDoTurnstile`).
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio e
            as tabelas ficam na pasta.

    Raises:
        TurnstileRecusadoError: O Projudi recusou o token em todas as
            tentativas de uma página.
        PaginaInesperadaError: Uma resposta não é a página da busca; a página
            1 traz resultados sem o total (markup novo) ou mais resultados que
            ele; ou uma página dentro do total vem sem resultados ou repete outra.
    """
    if coleta_completa(retomada, inp.paginas_normalizadas, None, tribunal="TJGO"):
        # Com a pasta completa, nem o Chrome abre: o token só é gerado no primeiro pedido.
        return []
    busca = _BuscaNoProjudi(inp, request_fn, gerar_token)
    # A busca abre na página 1, que traz o total; ela vai ao laço comum em
    # ``pagina_1``, e as demais saem de ``busca.pagina``.
    first = busca.pagina(1)
    total = _extract_total(first)
    n_linhas = n_resultados(first)
    if not total and not n_linhas:
        # A busca sem resultado não traz o total: a recusa do token já ficou para trás em ``busca.pagina``.
        contagem: Contagem = Contagem(n_pags=1, n_resultados=0)
    else:
        # O total de páginas é o da divisão, mas as páginas vêm com menos itens que o tamanho pedido: "divórcio"
        # (697 resultados, 70 páginas de 10) trouxe 8, 10 e 7 nas primeiras e 6 na 70ª, e a 71ª veio vazia
        # (23/12/2026). Por isso a página 1 não precisa vir cheia.
        contagem = replace(
            contagem_pelos_resultados(
                total, resultados_por_pagina=inp.tamanho_pagina, tribunal="TJGO", n_linhas=n_linhas
            ),
            resultados_por_pagina=None,
        )

    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        busca.pagina,
        contagem,
        OpcoesDoLaco(
            tribunal="TJGO",
            ler_parcial=cjsg_parse,
            sleep_time=sleep_time,
            pagina_1=first,
            itens_da_pagina=resultados_da_pagina,
            retomada=retomada,
        ),
    )
