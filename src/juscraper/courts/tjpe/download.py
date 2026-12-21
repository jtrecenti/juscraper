"""Baixa a pesquisa de jurisprudência do TJPE na API JSON do +Jurisprudência.

A busca é um ``GET`` em :data:`SEARCH_URL`, com os filtros na query string e a
página em ``page`` (0-based) e ``size``; a contagem vem no cabeçalho
``X-Total-Count``. A troca do portal antigo está em ``docs/_dev/tjpe.md``.
"""
from __future__ import annotations

import functools
from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import PaginaInesperadaError, RetryExhaustedError
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.divisao_por_data import BuscaComTeto, baixar_com_teto, leitores_json
from juscraper.utils.opcoes import DICA_DA_LISTA_GUARDADA, CatalogosLidos, Opcao, Opcoes
from juscraper.utils.pagination import RespostaJson, recusar_alem_do_teto
from juscraper.utils.params import data_usuario_iso

from .parse import cjsg_parse, data_julgamento
from .schemas import InputCJSGTJPE

if TYPE_CHECKING:
    from collections.abc import Hashable

    import requests

    from juscraper.utils.pagination import Retomada

BASE_URL = "https://consultajurisprudencia.app.tjpe.jus.br"
SEARCH_URL = f"{BASE_URL}/api/v1/jurisprudencias"
RELATORES_URL = f"{BASE_URL}/api/v1/relatores"
CLASSES_URL = f"{BASE_URL}/api/v1/classes"
ASSUNTOS_URL = f"{BASE_URL}/api/v1/assuntos"

# Medido em 18/12/2026: ``size`` de 5 a 100 responde, e 500 dá HTTP 500
# ("Erro ao processar a consulta."). Com 100, cada página leva cerca de 2,5 s
# e 4 MB em "dano moral"; com 10, 0,7 s.
RESULTS_PER_PAGE = 100
# Teto de decisões por busca. ``X-Total-Count`` para em 10.000 (a busca sem
# filtro conta 10.000), e a página além dele dá HTTP 500: com 100 por página,
# a 99 (0-based) responde e a 100 não. Dentro do teto, a página além do total
# responde 200 com a lista vazia (18/12/2026).
MAX_RESULTS = 10_000
# Início das janelas da divisão quando a busca não tem data inicial: a decisão
# mais antiga do acervo é de 22/10/1979 (físicos; o eletrônico mais antigo é
# de 24/09/2014), em 18/12/2026.
PISO_DATA_JULGAMENTO = date(1979, 1, 1)

# ``tipoSentenca.in``: "A" (acórdãos) e "D" (decisões monocráticas). Os dois
# tipos numa busca só somam as duas buscas de um tipo (18/12/2026: 1897 + 99
# = 1996 em "dano moral" em março de 2025).
_TIPOS = {"acordaos": "A", "monocraticas": "D", "todos": "A,D"}
# ``origem.in`` sem ``meio_tramitacao``: os dois meios numa busca só, que soma
# as duas buscas de um meio (a opção "Ambos" da consulta antiga perdia processos).
_OS_DOIS_MEIOS = "ELETRONICO,FISICO"
# A ordem do navegador, explícita para a paginação não depender do default.
# A API não aceita segundo critério de desempate (``sort=chave,asc`` junto dá
# HTTP 500), mas a ordem dos empates foi estável: 231 acórdãos físicos de
# "dano moral" de 2005, 39 datas na página 1, vieram na mesma ordem e sem
# repetição em duas coletas seguidas (19/12/2026).
_ORDEM = "dataJulgamento,desc"

# A página que o download devolve: a lista do corpo e o ``X-Total-Count``.
_RESPOSTA = RespostaJson(("total",), ("jurisprudencias",), "chave")
# Na página remontada decisão por decisão (:func:`remontar_pagina`), as
# posições na busca (1-based) das decisões que a API não serve.
_PULADAS = "puladas"

# Filtros conferidos na lista de opções do formulário: com um valor fora dela,
# a API responde zero decisões sem erro (relator "Fulano de Tal", 18/12/2026).
# O filtro de relator compara o nome sem diferença de caixa nem de acento
# ("eurico brandao de barros correia" acha o "Eurico Brandão de Barros
# Correia" da lista) e por inteiro ("Eurico" não acha nada). Vai em
# ``relator.equals``, que conta o mesmo que ``relator.in`` (2709 decisões do
# Eurico, 19/12/2026) e não parte o valor na vírgula: ``relator.in`` lê
# "Nome,Outro" como dois nomes, e a lista tem "Ivanhoé Holanda Félix,".
_CATALOGOS = (
    ("relator", RELATORES_URL, "nomeRelator", "relatores"),
    ("classe", CLASSES_URL, "codigo", "classes"),
    ("assunto", ASSUNTOS_URL, "codigo", "assuntos"),
)


def build_cjsg_params(inp: InputCJSGTJPE, *, pagina: int, tamanho: int = RESULTS_PER_PAGE) -> dict[str, str]:
    """A query string do ``GET`` de :data:`SEARCH_URL`, com ``page`` 0-based e as datas inclusivas.

    Args:
        inp: Filtros validados da busca; o filtro ausente fica fora da query.
        pagina: Página pedida, a partir de 1.
        tamanho: Decisões por página; ``1`` pede a decisão da posição ``pagina``.
    """
    params = {
        "page": str(pagina - 1),
        "size": str(tamanho),
        "origem.in": inp.meio_tramitacao or _OS_DOIS_MEIOS,
        "tipoSentenca.in": _TIPOS[inp.tipo_decisao],
        "sort": _ORDEM,
    }
    filtros = {
        "pesquisaLivre.contains": inp.pesquisa,
        "dataJulgamento.greaterThanOrEqual": data_usuario_iso(inp.data_julgamento_inicio),
        "dataJulgamento.lessThanOrEqual": data_usuario_iso(inp.data_julgamento_fim),
        "relator.equals": inp.relator,
        "classeCNJ.in": inp.classe,
        "assuntoCNJ.in": inp.assunto,
    }
    params.update({nome: valor for nome, valor in filtros.items() if valor})
    return params


def pagina_da_resposta(resposta: requests.Response) -> dict:
    """A página que o download devolve: ``{"total": X-Total-Count, "jurisprudencias": corpo}``.

    Sem o cabeçalho, ou com ele fora de um número, a página sai sem ``total``,
    e a contagem ausente levanta ``PaginaInesperadaError`` na coleta.

    Raises:
        InvalidJSONResponseError: O corpo não é uma lista JSON.
    """
    pagina: dict = {"jurisprudencias": exigir_json(resposta, list)}
    total = resposta.headers.get("X-Total-Count", "").strip()
    if total.isdigit():
        pagina["total"] = int(total)
    return pagina


def remontar_pagina(
    pedir_decisao: Callable[[int], dict],
    pagina: int,
    falha: RetryExhaustedError,
    *,
    sleep_time: float,
    janela: str = "",
) -> dict:
    """A página de :data:`RESULTS_PER_PAGE` que deu HTTP 500, pedida uma decisão por vez, sem a que a API não serve.

    Toda página com uma decisão assim responde HTTP 500, também com ``size=1``
    (``docs/_dev/tjpe.md``). A decisão que falha fica de fora, com
    ``UserWarning``, e entra em :data:`_PULADAS`, que :class:`_BuscaTJPE`
    conta como decisão da página.

    Args:
        pedir_decisao: Pede a decisão da posição (1-based) na busca e devolve
            a página de :func:`pagina_da_resposta`.
        pagina: A página que falhou, 1-based.
        falha: O erro da página.
        sleep_time: Pausa mínima, em segundos, entre os pedidos.
        janela: A janela de datas da busca, para o aviso.

    Returns:
        A página, com as decisões que vieram, o ``total`` da última delas e a posição pulada.

    Raises:
        RetryExhaustedError: Uma segunda decisão da página falha (a API fora
            do ar, e não uma decisão), uma decisão falha fora de HTTP 500, ou
            nenhuma falha (``falha``, que então não se explica por uma decisão).
    """
    remontada: dict = {"jurisprudencias": []}
    pulada: int | None = None
    intervalo = IntervaloEntrePedidos()
    intervalo.marcar_pedido()
    inicio = (pagina - 1) * RESULTS_PER_PAGE + 1
    for posicao in range(inicio, inicio + RESULTS_PER_PAGE):
        try:
            with intervalo.pedido(sleep_time):
                avulsa = pedir_decisao(posicao)
        except RetryExhaustedError as exc:
            if exc.status_code != 500 or pulada is not None:
                raise
            pulada = posicao
            continue
        if "total" in avulsa:
            remontada["total"] = avulsa["total"]
        if not avulsa["jurisprudencias"]:
            break
        remontada["jurisprudencias"] += avulsa["jurisprudencias"]
    if pulada is None:
        raise falha
    remontada[_PULADAS] = [pulada]
    n_outras = len(remontada["jurisprudencias"])
    outras = (
        f"as outras {n_outras} decisões da página vieram uma por vez"
        if n_outras
        else "a página não tinha outras decisões"
    )
    avisar(
        f"TJPE cjsg: a API não serve a decisão {pulada} da busca{janela} (página {pagina}): toda página que a "
        f'contém responde HTTP 500 ("Erro ao processar a consulta."), também pedida sozinha. Ela ficou de fora, '
        f"e {outras}."
    )
    return remontada


class _BuscaTJPE(BuscaComTeto[dict]):
    """A busca do TJPE: a decisão pulada na página remontada conta como decisão da página.

    Senão, a página 1 remontada não viria cheia, e a página de uma decisão só,
    a pulada, viria vazia dentro do total: as duas reprovariam na conferência.
    """

    def n_itens(self, pagina: dict) -> int | None:
        """As decisões da página, com as puladas."""
        n_itens = super().n_itens(pagina)
        return None if n_itens is None else n_itens + len(pagina.get(_PULADAS, ()))

    def itens_da_pagina(self, pagina: dict) -> tuple[int, list[Hashable]] | None:
        """As decisões da página, com as puladas, e as chaves das que vieram."""
        lidos = super().itens_da_pagina(pagina)
        return None if lidos is None else (lidos[0] + len(pagina.get(_PULADAS, ())), lidos[1])


def _ler_catalogo(request_fn: RequestFn, filtro: str, url: str, campo: str, nome: str) -> Opcoes[str]:
    """A lista de opções de ``filtro`` no formulário, com o valor de ``campo`` de cada opção.

    Raises:
        PaginaInesperadaError: Uma lista que não é de objetos ou que não traz
            opção nenhuma.
    """
    opcoes = exigir_json(request_fn("GET", url, perfil="cjsg"), list)
    if not all(isinstance(opcao, dict) for opcao in opcoes):
        raise PaginaInesperadaError(
            f"TJPE cjsg: a lista de {nome} do formulário ({url}) não é uma lista de opções.",
            tribunal="TJPE",
            etapa=f"lista de {nome}",
        )
    rotulos = [str(opcao[campo]) for opcao in opcoes if opcao.get(campo) is not None]
    # Sem opção nenhuma, a resposta é outra, e não vai para o cache da instância.
    if not rotulos:
        raise PaginaInesperadaError(
            f"TJPE cjsg: a lista de {nome} do formulário ({url}) veio sem opções.",
            tribunal="TJPE",
            etapa=f"lista de {nome}",
        )
    return Opcoes(
        [Opcao(rotulo, rotulo) for rotulo in rotulos],
        rotulo="TJPE cjsg",
        filtro=filtro,
        onde=f"na lista de {nome} do formulário ({url})",
        dica=("O valor é o código CNJ, como na lista. " if campo == "codigo" else "")
        + "A API responde zero decisões, sem erro, para valor fora dela. "
        + DICA_DA_LISTA_GUARDADA,
    )


def conferir_filtros_no_catalogo(
    inp: InputCJSGTJPE, request_fn: RequestFn, catalogos: CatalogosLidos
) -> InputCJSGTJPE:
    """Troca ``relator``, ``classe`` e ``assunto`` pelo valor da lista de opções do formulário.

    Cada filtro informado custa o ``GET`` da sua lista (:data:`_CATALOGOS`), só
    na primeira busca que a usa: a lista fica em ``catalogos``, da instância do
    raspador. O valor casa com a opção pela regra de
    :class:`~juscraper.utils.opcoes.Opcoes` e vai à busca como a lista o
    escreve; a API aceita um valor só por filtro.

    Raises:
        ValueError: Um valor fora da lista, com que a API responderia zero
            decisões sem erro (com os mais parecidos), ou que casa com mais de
            uma opção dela.
        PaginaInesperadaError: Uma lista que não é de objetos ou que não traz
            opção nenhuma.
    """
    da_lista: dict[str, str] = {}
    for filtro, url, campo, nome in _CATALOGOS:
        valor = getattr(inp, filtro)
        if valor is None:
            continue
        opcoes = catalogos.ler(filtro, functools.partial(_ler_catalogo, request_fn, filtro, url, campo, nome))
        da_lista[filtro] = opcoes.valor(str(valor))
    return inp.model_copy(update=da_lista)


def cjsg_download(
    inp: InputCJSGTJPE,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    catalogos: CatalogosLidos | None = None,
) -> list[dict]:
    """Baixa as páginas da pesquisa, divididas por data de julgamento quando a busca chega ao teto.

    Args:
        inp: Filtros validados da busca.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.
        catalogos: As listas do formulário já lidas pela instância do
            raspador; com ``None``, as listas são lidas nesta busca.

    Com ``relator``, ``classe`` ou ``assunto``, a lista do filtro é lida
    antes do primeiro pedido da busca (:func:`conferir_filtros_no_catalogo`);
    com ``retomada`` numa pasta já completa, que não pede página, ela não é lida.

    Returns:
        Uma página por requisição (:func:`pagina_da_resposta`).
    """
    recusar_alem_do_teto(inp.paginas_normalizadas, MAX_RESULTS // RESULTS_PER_PAGE, tribunal="TJPE")
    # As listas são lidas antes do primeiro pedido da busca, e não antes: a retomada completa não pede nada.
    conferido = functools.cache(lambda: conferir_filtros_no_catalogo(inp, request_fn, catalogos or CatalogosLidos()))

    def buscar(inicio: str | None, fim: str | None, pagina: int) -> dict:
        janela = conferido().model_copy(update={"data_julgamento_inicio": inicio, "data_julgamento_fim": fim})

        def pedir(numero: int, tamanho: int) -> dict:
            params = build_cjsg_params(janela, pagina=numero, tamanho=tamanho)
            return pagina_da_resposta(request_fn("GET", SEARCH_URL, params=params, perfil="cjsg"))

        try:
            return pedir(pagina, RESULTS_PER_PAGE)
        except RetryExhaustedError as falha:
            if falha.status_code != 500:
                raise
            return remontar_pagina(
                lambda posicao: pedir(posicao, 1),
                pagina,
                falha,
                sleep_time=sleep_time,
                janela=f" na janela de {inicio or 'início aberto'} a {fim or 'fim aberto'}" if inicio or fim else "",
            )

    busca = _BuscaTJPE(
        **leitores_json(_RESPOSTA),
        tribunal="TJPE",
        rotulo="data_julgamento",
        teto=MAX_RESULTS,
        por_pagina=RESULTS_PER_PAGE,
        piso=PISO_DATA_JULGAMENTO,
        buscar=buscar,
        parse=cjsg_parse,
        sleep_time=sleep_time,
        teto_da_contagem=MAX_RESULTS,
        data_do_item=data_julgamento,
        nome_dos_itens="decisões",
    )
    return baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        data_usuario_iso(inp.data_julgamento_inicio),
        data_usuario_iso(inp.data_julgamento_fim),
        auto_chunk=inp.auto_chunk,
        retomada=retomada,
    )
