"""Pedidos da busca de jurisprudência do TJGO (Projudi), com o token do Turnstile."""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import date

from juscraper.common.avisos import avisar
from juscraper.common.contagem_previa import ressalvar
from juscraper.common.datas import ler_data_br
from juscraper.core.exceptions import BuscaRecusadaError, CaptchaEsgotadoError, PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.core.token_no_navegador import TOKENS_POR_RECUSA
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    Retomada,
    baixar_paginas_pedidas,
    coleta_completa,
    contagem_pelos_resultados,
    exigir_pagina,
    extract_count_with_cascade,
    recusar_alem_do_teto,
    resolve_total_pages,
)
from juscraper.utils.pagination.laco import OpcoesDoLaco

from .exceptions import DecisoesNaoListadasWarning
from .parse import cjsg_parse, mensagem_do_portal, n_resultados, resultados_da_pagina
from .schemas import InputCJSGTJGO
from .turnstile import SEARCH_URL, recusou

# A página do Projudi é ISO-8859-1, e o servidor lê o corpo da busca nessa
# codificação: "usucapião" em UTF-8 vira a busca por "usucapiÃ£o" (23/12/2026).
CODIFICACAO = "iso-8859-1"

# O portal entrega só os 10.000 primeiros resultados de uma busca, com qualquer tamanho de página. Em 25 e 26/12/2026,
# em "recurso" publicado em 2024 (15.776), a última página inteira dentro deles veio cheia (a 200ª de 50, a 333ª de 30 e
# a 1.000ª de 10), e a seguinte, sem decisões e sem o total, mesmo a 334ª de 30, que só em parte passaria deles.
MAX_RESULTS = 10_000

# A primeira e a última data de publicação em que o Projudi não lista quase nenhuma decisão das que conta (25/12/2026).
_PERIODO_SEM_LISTA = (date(2021, 3, 22), date(2022, 10, 27))
_SAIDA_DO_PERIODO = (
    "Em 25/12/2026, isso acontecia com quase todas as decisões publicadas de 22/03/2021 a 27/10/2022, também "
    "no formulário do portal, e dividir o período não resolvia. Para coletar as outras, faça uma busca com "
    "data_publicacao_fim até 21/03/2021 e outra com data_publicacao_inicio a partir de 28/10/2022."
)

_RESPOSTA_DA_BUSCA = PaginaEsperada(
    "TJGO",
    "cjsg",
    lambda html: n_resultados(html) is not None,
    "a página da busca (fieldset formLocalizar)",
    "o portal devolveu outra página no lugar da busca, como manutenção ou erro",
)

_PAGINATION_CSS_SELECTORS: tuple[str, ...] = ("legend.formLocalizarLegenda",)
# O ``legend`` diz "N resultados encontrados para o filtro da pesquisa".
_PAGINATION_REGEXES: tuple[re.Pattern[str], ...] = (re.compile(r"(\d[\d\.]*)\s*resultados?", re.IGNORECASE),)


class TurnstileRecusadoError(CaptchaEsgotadoError):
    """O Projudi recusou o token do Turnstile em todas as tentativas de uma página ou de um arquivo."""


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
        "Id_Instancia": inp.codigo_da_instancia,
        "Id_Area": inp.id_area,
        "Id_ServentiaSubTipo": inp.id_serventia_subtipo,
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


def _alcanca_o_periodo_sem_lista(inp: InputCJSGTJGO) -> bool:
    """Se as datas da busca, ou a falta delas, alcançam :data:`_PERIODO_SEM_LISTA`."""
    inicio, fim = ler_data_br(inp.data_publicacao_inicio), ler_data_br(inp.data_publicacao_fim)
    return (inicio is None or inicio <= _PERIODO_SEM_LISTA[1]) and (fim is None or fim >= _PERIODO_SEM_LISTA[0])


class _BuscaNoProjudi:
    """As páginas de uma busca, na sessão HTTP do raspador.

    A página pedida com um token autoriza a sessão para as seguintes da mesma
    busca, que vão sem token. A recusa desautoriza a sessão, e a página é
    pedida de novo com um token novo; a página ``n`` com token também abre a
    busca, de modo que a retomada que começa no meio não precisa da página 1.

    ``n_pags`` é o total de páginas da busca, sem o corte do teto, lido da página 1 por quem a abriu.
    """

    n_pags: int | None = None

    def __init__(self, inp: InputCJSGTJGO, request_fn: RequestFn, gerar_token: Callable[[], str]) -> None:
        self._inp = inp
        self._request_fn = request_fn
        self._gerar_token = gerar_token
        self._autorizada = False

    def pagina(self, page: int) -> str:
        for _ in range(TOKENS_POR_RECUSA):
            token = "" if self._autorizada else self._gerar_token()
            resp = self._request_fn(
                "POST", SEARCH_URL, data=build_cjsg_payload(self._inp, page, token), perfil="cjsg"
            )
            resp.encoding = CODIFICACAO
            self._autorizada = not recusou(resp.text)
            if self._autorizada:
                html = exigir_pagina(resp.text, _RESPOSTA_DA_BUSCA, pagina=page, url=SEARCH_URL)
                aviso = mensagem_do_portal(html)
                if aviso:
                    # Sem o aviso, a busca que o Projudi não fez ("É necessário informar algum filtro da
                    # pesquisa.") voltava como a busca sem resultados.
                    raise BuscaRecusadaError(aviso, tribunal="TJGO", etapa="cjsg", pagina=page, url=SEARCH_URL)
                self._exigir_lista(html, page)
                return html
        raise TurnstileRecusadoError(
            f"TJGO cjsg: o Projudi recusou o token do Turnstile {TOKENS_POR_RECUSA} vezes na página {page} "
            '("O sistema de proteção identificou um comportamento incomum"). Espere alguns minutos e tente de novo.'
        )

    def e_a_ultima_sem_lista(self, page: int, html: str) -> bool:
        """Se a página sem decisões é a última da busca e traz o total; sem ele, a resposta é a da busca vazia."""
        return page == self.n_pags and _extract_total(html) is not None

    def _exigir_lista(self, html: str, page: int) -> None:
        """Levanta se o portal conta decisões na busca e não lista nenhuma na página, com o que dá para fazer.

        A última página passa: a falta, de uma página no máximo, sai em :func:`_avisar_das_nao_listadas`.
        """
        if n_resultados(html):
            return
        total = _extract_total(html)
        if total and page != self.n_pags:
            saida = _SAIDA_DO_PERIODO if _alcanca_o_periodo_sem_lista(self._inp) else (
                "Tente de novo; se continuar, divida a busca por data_publicacao_* para coletar as decisões que o "
                "portal lista."
            )
            raise PaginaInesperadaError(
                f"TJGO cjsg: o Projudi conta {total} resultados nesta busca, mas não listou nenhum na página {page}. "
                f"{saida}",
                tribunal="TJGO",
                etapa="cjsg",
                pagina=page,
                url=SEARCH_URL,
            )


def _avisar_das_nao_listadas(inp: InputCJSGTJGO, total: int | None, linhas: list[int | None]) -> None:
    """Avisa que a coleta completa trouxe menos linhas que o ``total``, ou que a última página pedida veio vazia.

    ``linhas`` são as de cada página da coleta. Só a última da busca passa vazia por ``_BuscaNoProjudi.pagina``.
    """
    if not total:  # a busca vazia
        return
    ultima_vazia = 0 in linhas
    n_linhas = sum(filter(None, linhas))
    teto = ""
    if inp.paginas_normalizadas is None and n_linhas < total:
        texto = f"a busca trouxe {n_linhas} de {total} decisões que o portal conta"
        # O laço também avisa do teto, mas não quando a pasta de ``retomada`` já está completa.
        if total > MAX_RESULTS:
            teto = (
                " e só entrega os 10.000 primeiros resultados de uma busca: para os demais, divida-a por "
                "data_publicacao_*"
            )
    elif ultima_vazia:
        ultima = resolve_total_pages(total, resultados_por_pagina=inp.tamanho_pagina, tribunal="TJGO")
        texto = (
            f"a página {ultima}, a última da busca, veio sem nenhuma das {total - (ultima - 1) * inp.tamanho_pagina} "
            f"decisões que o portal conta nela ({total} na busca)"
        )
    else:
        return
    periodo = f" {_SAIDA_DO_PERIODO}" if ultima_vazia and _alcanca_o_periodo_sem_lista(inp) else ""
    avisar(f"TJGO: {texto}. O Projudi conta decisões que não lista{teto}.{periodo}", DecisoesNaoListadasWarning)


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
        gerar_token: Devolve um token novo do Turnstile a cada chamada.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio e
            as tabelas ficam na pasta.

    Raises:
        ValueError: Uma página pedida passa dos 10.000 primeiros resultados
            (:data:`MAX_RESULTS`), que são os que o portal entrega; antes do
            primeiro pedido. Com todas as páginas, a busca para neles, com aviso.
        TurnstileRecusadoError: O Projudi recusou o token em todas as
            tentativas de uma página.
        PaginaInesperadaError: Uma resposta não é a página da busca; a página
            1 traz resultados sem o total (markup novo) ou mais resultados que
            ele; ou uma página dentro do total vem sem resultados
            (``_BuscaNoProjudi``), menos a última, que sai com ``DecisoesNaoListadasWarning``, ou repete outra. Com
            o aviso do portal (``mensagemErro``) no lugar da busca, sai a subclasse ``BuscaRecusadaError``.
    """
    teto = MAX_RESULTS // inp.tamanho_pagina
    recusar_alem_do_teto(inp.paginas_normalizadas, teto, tribunal="TJGO")
    # Com a pasta completa, nem o Chrome abre: o token só é gerado no primeiro pedido.
    completa = coleta_completa(retomada, inp.paginas_normalizadas, teto)
    busca = _BuscaNoProjudi(inp, request_fn, gerar_token)
    paginas = [] if completa else _baixar_paginas(inp, busca, sleep_time, retomada, teto)
    # O ``None``, da página que não é a da busca, já levantou em ``busca.pagina``.
    if retomada is not None:
        total, linhas = retomada.total(), [gravada.n_itens for gravada in retomada.gravadas().values()]
    else:
        # Sem página nenhuma, as pedidas passam todas da última.
        total, linhas = _extract_total(paginas[0]) if paginas else None, [n_resultados(html) for html in paginas]
    _avisar_das_nao_listadas(inp, total, linhas)
    return paginas


def _baixar_paginas(
    inp: InputCJSGTJGO, busca: _BuscaNoProjudi, sleep_time: float, retomada: Retomada | None, teto: int
) -> list[str]:
    """As páginas pedidas, até a do ``teto``; com ``retomada``, vão para a pasta, e a lista volta vazia."""
    # A busca abre na página 1, que traz o total; ela vai ao laço comum em
    # ``pagina_1``, e as demais saem de ``busca.pagina``.
    first = busca.pagina(1)
    total = _extract_total(first)
    n_linhas = n_resultados(first)
    if not n_linhas:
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
    busca.n_pags = contagem.n_pags
    ressalvar("maximo", "O TJGO conta decisões que não lista.")

    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        busca.pagina,
        contagem,
        OpcoesDoLaco(
            tribunal="TJGO",
            ler_parcial=cjsg_parse,
            sleep_time=sleep_time,
            teto=teto,
            pagina_1=first,
            itens_da_pagina=resultados_da_pagina,
            aceita_vazia=busca.e_a_ultima_sem_lista,
            retomada=retomada,
        ),
    )
