"""Baixa a pesquisa de jurisprudência do TJPE (+Jurisprudência, API JSON).

Em dezembro de 2026, o TJPE trocou a consulta JSF/RichFaces
(``www.tjpe.jus.br/consultajurisprudenciaweb``) pelo +Jurisprudência
(``consultajurisprudencia.app.tjpe.jus.br``), um app Angular sobre uma API
REST. A consulta antiga continua no ar, mas responde "Nenhum documento
encontrado" a toda busca (17 e 18/12/2026, também no navegador), e a página
inicial do TJPE aponta para a nova.

A busca é um ``GET`` em :data:`SEARCH_URL`, com os filtros na query string
(``pesquisaLivre.contains``, ``relator.equals``, ``dataJulgamento.greaterThanOrEqual``
etc.) e a página em ``page`` (0-based) e ``size``. O corpo é a lista de
decisões, e a contagem vem no cabeçalho ``X-Total-Count``.
"""
from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json, ler_data_iso
from juscraper.utils.divisao_por_data import BuscaComTeto, baixar_com_teto, leitores_json
from juscraper.utils.pagination import RespostaJson, recusar_alem_do_teto
from juscraper.utils.params import data_usuario_iso, informado
from juscraper.utils.texto import chave_de_comparacao

from .parse import cjsg_parse
from .schemas import InputCJSGTJPE

if TYPE_CHECKING:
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


def build_cjsg_params(inp: InputCJSGTJPE, *, pagina: int) -> dict[str, str]:
    """A query string do ``GET`` de :data:`SEARCH_URL`.

    Args:
        inp: Filtros validados da busca. As datas de julgamento chegam em
            ``AAAA-MM-DD`` (a janela da divisão) e vão assim, com os dois
            limites inclusivos: ``lessThanOrEqual=2025-03-31`` traz as decisões
            das 20h56 do dia 31 (18/12/2026). O filtro ausente fica fora da query.
        pagina: Página pedida, a partir de 1.

    Returns:
        Os parâmetros, com ``page`` 0-based.
    """
    params = {
        "page": str(pagina - 1),
        "size": str(RESULTS_PER_PAGE),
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
    params.update({nome: valor.strip() for nome, valor in filtros.items() if valor is not None and informado(valor)})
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


def conferir_filtros_no_catalogo(inp: InputCJSGTJPE, request_fn: RequestFn) -> InputCJSGTJPE:
    """Confere ``relator``, ``classe`` e ``assunto`` nas listas de opções do formulário.

    Cada filtro informado custa o ``GET`` da sua lista (:data:`_CATALOGOS`).
    O valor casa com a opção por :func:`~juscraper.utils.texto.chave_de_comparacao`,
    e o que vai à busca é o da lista (o nome do relator como o formulário o
    escreve, o código sem zeros ou espaços a mais).

    Returns:
        ``inp`` com cada filtro informado trocado pelo valor da lista.

    Raises:
        ValueError: Um valor fora da lista, com que a API responderia zero
            decisões sem erro.
        PaginaInesperadaError: Uma lista que não é de objetos.
    """
    da_lista: dict[str, str] = {}
    for filtro, url, campo, nome in _CATALOGOS:
        valor = getattr(inp, filtro)
        if valor is None or not informado(valor):
            continue
        opcoes = exigir_json(request_fn("GET", url, perfil="cjsg"), list)
        if not all(isinstance(opcao, dict) for opcao in opcoes):
            raise PaginaInesperadaError(
                f"TJPE cjsg: a lista de {nome} do formulário ({url}) não é uma lista de opções.",
                tribunal="TJPE",
                etapa=f"lista de {nome}",
            )
        chave = chave_de_comparacao(str(valor))
        achado = next((opcao[campo] for opcao in opcoes if chave_de_comparacao(str(opcao.get(campo))) == chave), None)
        if achado is None:
            raise ValueError(
                f"TJPE cjsg: {filtro}={valor!r} não está na lista de {nome} do formulário ({url}), "
                "e a busca voltaria sem decisões. "
                + ("Use o nome como na lista." if filtro == "relator" else "Use o código CNJ, como na lista.")
            )
        da_lista[filtro] = str(achado)
    return inp.model_copy(update=da_lista)


def _data_julgamento(item: dict) -> date | None:
    """A data de julgamento de uma decisão (``dataJulgamentoString``, ``AAAA-MM-DD`` com ou sem a hora)."""
    valor = item.get("dataJulgamentoString")
    return ler_data_iso(valor[:10]) if isinstance(valor, str) else None


def cjsg_download(
    inp: InputCJSGTJPE, *, request_fn: RequestFn, sleep_time: float = 1.0, retomada: Retomada | None = None
) -> list[dict]:
    """Baixa as páginas da pesquisa de jurisprudência do TJPE.

    Args:
        inp: Filtros validados da busca (:func:`build_cjsg_params`).
            ``inp.paginas_normalizadas`` diz as páginas (1-based). Com
            ``inp.auto_chunk`` e ``paginas=None``, a busca cuja contagem chega
            a :data:`MAX_RESULTS` é dividida por data de julgamento (ver
            :func:`juscraper.utils.divisao_por_data.baixar_com_teto`).
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.

    Returns:
        Uma página por requisição (:func:`pagina_da_resposta`).

    Raises:
        ValueError: Uma página pedida passa do teto, ou ``relator``,
            ``classe`` ou ``assunto`` fora da lista do formulário, antes da busca.
        PaginaInesperadaError: Uma página sem ``X-Total-Count``, ou dentro do
            total sem decisões, com decisões a menos ou repetindo outra.
    """
    recusar_alem_do_teto(inp.paginas_normalizadas, MAX_RESULTS // RESULTS_PER_PAGE, tribunal="TJPE")
    inp = conferir_filtros_no_catalogo(inp, request_fn)

    def buscar(inicio: str | None, fim: str | None, pagina: int) -> dict:
        janela = inp.model_copy(update={"data_julgamento_inicio": inicio, "data_julgamento_fim": fim})
        resposta = request_fn("GET", SEARCH_URL, params=build_cjsg_params(janela, pagina=pagina), perfil="cjsg")
        return pagina_da_resposta(resposta)

    busca: BuscaComTeto[dict] = BuscaComTeto(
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
        data_do_item=_data_julgamento,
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
