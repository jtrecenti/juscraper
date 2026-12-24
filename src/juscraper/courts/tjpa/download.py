"""Baixa as respostas da pesquisa de jurisprudência do TJPA."""
import functools
import json
from collections.abc import Callable
from datetime import date

import requests

from juscraper.common.datas import ler_data_iso
from juscraper.common.opcoes import CatalogosLidos, Opcao, Opcoes
from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.utils.divisao import (
    BuscaComTeto,
    JanelaDaColeta,
    ListasDaJanela,
    OpcoesDaColeta,
    baixar_com_teto,
    leitores_json,
)
from juscraper.utils.pagination import Retomada, paginas_declaradas_json

from .parse import RESPOSTA as _RESPOSTA
from .parse import cjsg_parse_manager
from .schemas import ORIGENS, TIPOS, InputCJSGTJPA
from .subdivisao import subdivisor

BASE_URL = "https://jurisprudencia.tjpa.jus.br/bff/api/decisoes/buscar"
#: O catálogo de filtros que o formulário do portal lê: relatores, órgãos, classes, assuntos, tipos e origens,
#: cada valor com a contagem de decisões.
FILTROS_URL = "https://jurisprudencia.tjpa.jus.br/bff/api/decisoes/filtros"
SITE_URL = "https://jurisprudencia.tjpa.jus.br"
#: Decisões por página. O BFF dá o mesmo teto e a mesma ordem com qualquer
#: ``size``; a página de 100 leva cerca de 11 s, e a de 500, 48 s, perto do
#: ``timeout`` de 30 s do ``cjsg`` (22/12/2026, #1169).
RESULTS_PER_PAGE = 100
#: Quantos resultados o BFF entrega de uma busca. Acima disso, ``totalElements``
#: para nesse número e a resposta traz ``excedeuLimiteTecnico: true`` e
#: ``limiteMaximo`` (01/12/2026).
MAX_RESULTS = 10_000
#: Início das janelas de data de julgamento quando a busca não tem data inicial.
#: O índice tem decisões com o ano errado, como 0015 e 1015 (01/12/2026): o
#: piso no ano 1 as alcança, ao custo de poucas janelas vazias.
PISO_DATA_JULGAMENTO = date(1, 1, 1)

CJSG_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
    "Referer": SITE_URL + "/",
    "Origin": SITE_URL,
}


def build_cjsg_payload(inp: InputCJSGTJPA, pagina_0based: int) -> dict:
    """Monta o corpo JSON da busca de jurisprudência do TJPA.

    As datas vão ao corpo como recebidas: o BFF, que em 15/11/2026 deslocava
    o filtro de julgamento em um dia (#508), já não desloca em 26/11/2026.

    Args:
        inp: Filtros validados da busca; os vazios ficam fora do corpo.
        pagina_0based: Página pedida ao BFF, contada a partir de 0.

    Returns:
        O corpo JSON do ``POST`` de :data:`BASE_URL`.
    """
    origem = inp.origem if inp.origem is not None else [ORIGENS[0]]
    tipo = inp.tipo if inp.tipo is not None else list(TIPOS)

    payload = {
        "query": inp.pesquisa,
        # O servidor ignora ``queryType`` e ``queryScope``: qualquer valor, até
        # lixo, dá o mesmo total, e o termo é procurado na ementa e no inteiro
        # teor (26/11 e 17/12/2026). Vão com os valores padrão do front.
        "queryType": "free",
        "queryScope": "ementa",
        "origem": origem,
        "tipo": tipo,
        "page": pagina_0based,
        "size": RESULTS_PER_PAGE,
        "sortBy": inp.sort_by,
        "sortOrder": inp.sort_order,
    }

    if inp.relator:
        payload["relator"] = inp.relator
    if inp.orgao_julgador_colegiado:
        payload["orgaoJulgadorColegiado"] = inp.orgao_julgador_colegiado
    if inp.classe:
        payload["classe"] = inp.classe
    if inp.assunto:
        payload["assunto"] = inp.assunto
    if inp.data_julgamento_inicio:
        payload["dataJulgamentoInicio"] = inp.data_julgamento_inicio
    if inp.data_julgamento_fim:
        payload["dataJulgamentoFim"] = inp.data_julgamento_fim
    if inp.data_publicacao_inicio:
        payload["dataPublicacaoInicio"] = inp.data_publicacao_inicio
    if inp.data_publicacao_fim:
        payload["dataPublicacaoFim"] = inp.data_publicacao_fim

    return payload


def post_cjsg(request_fn: RequestFn, payload: dict) -> requests.Response:
    """Faz o ``POST`` da busca, com o corpo em UTF-8 (``ensure_ascii=False``).

    O download e o script de captura (``tests/fixtures/capture/tjpa.py``) usam
    este helper, para que o formato do pedido não divirja entre os dois.
    """
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return request_fn("POST", BASE_URL, data=body, headers=CJSG_HEADERS, perfil="cjsg")


#: Os filtros que a busca compara pelo valor exato do catálogo: ``(filtro, lista do catálogo, nome da lista)``.
#: Medido em 24/12/2026: o valor com outra caixa, sem acento, com espaço a mais ou cortado devolvia 0
#: resultados, sem erro (a classe aceita outra caixa, mas não outro acento); e cada lista é completa, porque as
#: contagens das classes e dos órgãos somam as 668.697 decisões do portal, e as dos relatores, 666.528. O
#: ``assunto`` fica de fora: a lista traz só os 250 primeiros em ordem alfabética, e o portal filtra também
#: pelos que ficam fora dela.
_CATALOGOS = (
    ("relator", "relatores", "relatores"),
    ("orgao_julgador_colegiado", "orgaosJulgadoresColegiados", "órgãos julgadores colegiados"),
    ("classe", "classes", "classes"),
)


def _ler_catalogo(request_fn: RequestFn) -> dict:
    """O ``data`` do catálogo de filtros do portal (:data:`FILTROS_URL`).

    Raises:
        PaginaInesperadaError: Uma resposta sem o objeto ``data``.
    """
    resposta = exigir_json(request_fn("GET", FILTROS_URL, headers=CJSG_HEADERS, perfil="cjsg"), dict)
    dados = resposta.get("data")
    if not isinstance(dados, dict):
        raise PaginaInesperadaError(
            f"TJPA cjsg: o catálogo de filtros do portal ({FILTROS_URL}) veio sem ``data``: {str(resposta)[:300]}",
            tribunal="TJPA",
            etapa="catálogo de filtros",
        )
    return dados


def _opcoes_do_catalogo(ler: Callable[[], dict], filtro: str, lista: str, nome: str) -> Opcoes[str]:
    """As opções de ``filtro`` na ``lista`` do catálogo, com o valor como o catálogo o escreve.

    O catálogo escreve o mesmo nome de dois jeitos (``"EVA DO AMARAL COELHO"`` e
    ``"EVA DO AMARAL COELHO "``, ``"apelação cível"`` e ``"apelacao civel"``), e
    a busca dá decisões diferentes para cada um: as duas opções ficam.

    Raises:
        PaginaInesperadaError: Uma lista sem opção nenhuma.
    """
    itens = ler().get(lista)
    valores = [item["id"] for item in itens or [] if isinstance(item, dict) and isinstance(item.get("id"), str)]
    if not valores:
        raise PaginaInesperadaError(
            f"TJPA cjsg: o catálogo de filtros do portal ({FILTROS_URL}) veio sem a lista de {nome}.",
            tribunal="TJPA",
            etapa="catálogo de filtros",
        )
    return Opcoes(
        [Opcao(valor, valor) for valor in dict.fromkeys(valores)],
        rotulo="TJPA cjsg",
        filtro=filtro,
        onde=f"na lista de {nome} do catálogo de filtros do portal",
        dica="O portal compara o valor exato e devolve 0 resultados, sem erro, para valor fora dela.",
    )


def conferir_filtros_no_catalogo(
    inp: InputCJSGTJPA, request_fn: RequestFn, catalogos: CatalogosLidos
) -> InputCJSGTJPA:
    """Troca ``relator``, ``orgao_julgador_colegiado`` e ``classe`` pelo valor do catálogo de filtros do portal.

    O valor casa com a opção pela regra de :class:`~juscraper.common.opcoes.Opcoes`
    e vai à busca como o catálogo o escreve; a busca aceita um valor só por
    filtro (a lista dá HTTP 400). O catálogo custa um ``GET``, só quando um
    desses filtros vem, e só na primeira busca que usa cada lista: ela fica em
    ``catalogos``, da instância do raspador.

    Raises:
        ValueError: Um valor fora da lista, com os mais parecidos, ou que casa
            com mais de uma opção dela.
        PaginaInesperadaError: O catálogo sem ``data`` ou sem a lista.
    """
    ler = functools.cache(lambda: _ler_catalogo(request_fn))
    do_catalogo: dict[str, str] = {}
    for filtro, lista, nome in _CATALOGOS:
        valor = getattr(inp, filtro)
        if not valor:
            continue
        opcoes = catalogos.ler(filtro, functools.partial(_opcoes_do_catalogo, ler, filtro, lista, nome))
        do_catalogo[filtro] = opcoes.valor(valor)
    return inp.model_copy(update=do_catalogo)


def _conferir_teto(dados: dict, pagina: int) -> dict:
    """Devolve ``dados``; levanta se o BFF sinaliza um teto diferente de :data:`MAX_RESULTS`.

    A divisão por data conta com o teto de 10.000: com outro, a contagem
    cortada passaria por total real, e a busca viria truncada sem aviso.

    Raises:
        PaginaInesperadaError: Quando ``excedeuLimiteTecnico`` vem verdadeiro
            com ``limiteMaximo`` diferente de :data:`MAX_RESULTS`.
    """
    corpo = dados.get("data")
    if isinstance(corpo, dict) and corpo.get("excedeuLimiteTecnico") and corpo.get("limiteMaximo") != MAX_RESULTS:
        raise PaginaInesperadaError(
            f"TJPA: o portal sinaliza um teto de {corpo.get('limiteMaximo')!r} resultados por busca, e o juscraper "
            f"conta com {MAX_RESULTS}; a busca não pode ser dividida nem baixada sem truncar.",
            tribunal="TJPA",
            etapa="contagem",
            pagina=pagina,
        )
    return dados


def _data_julgamento(item: dict) -> date | None:
    """O ``datajulgamento`` (ISO) de uma decisão; ``None`` sem ele ou em outro formato."""
    return ler_data_iso(item.get("datajulgamento"))


def cjsg_download_manager(
    inp: InputCJSGTJPA,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    catalogos: CatalogosLidos | None = None,
) -> list:
    """Baixa as respostas JSON da busca, uma por página.

    O dia que sozinho chega a ``MAX_RESULTS``, como 01/01/1970, é baixado
    pelas listas de :func:`.subdivisao.subdivisor`.

    Args:
        inp: Filtros validados da busca, repassados a :func:`build_cjsg_payload`.
        request_fn: Função HTTP com retry e ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.
        catalogos: As listas do catálogo de filtros já lidas pela instância do
            raspador; com ``None``, o catálogo é lido nesta busca.

    Raises:
        ValueError: ``relator``, ``orgao_julgador_colegiado`` ou ``classe``
            fora do catálogo de filtros do portal, ou que casa com mais de uma
            opção dele, antes da busca (:func:`conferir_filtros_no_catalogo`).
        PaginaInesperadaError: Catálogo sem a lista do filtro, página sem
            ``data.totalElements`` ou sem a lista ``data.content``, teto
            diferente de ``MAX_RESULTS``, ou página dentro do total vazia ou
            com as decisões de outra.
    """
    # O catálogo é lido antes do primeiro pedido da busca, e não antes: a retomada completa não pede nada.
    conferido = functools.cache(lambda: conferir_filtros_no_catalogo(inp, request_fn, catalogos or CatalogosLidos()))

    def _pedir_filtrada(filtros: InputCJSGTJPA, pagina_1based: int) -> dict:
        payload = build_cjsg_payload(filtros, pagina_0based=pagina_1based - 1)
        resp = post_cjsg(request_fn, payload)
        resp.encoding = "utf-8"
        return _conferir_teto(exigir_json(resp, dict), pagina_1based)

    def _get_page(inicio: str | None, fim: str | None, pagina_1based: int) -> dict:
        janela = conferido().model_copy(update={"data_julgamento_inicio": inicio, "data_julgamento_fim": fim})
        return _pedir_filtrada(janela, pagina_1based)

    def _listas_da_janela(primeira: dict, janela: JanelaDaColeta[dict]) -> ListasDaJanela[dict] | None:
        return subdivisor(conferido(), _pedir_filtrada, MAX_RESULTS)(primeira, janela)

    # Acima do teto, ``totalElements`` para em ``MAX_RESULTS``: a contagem não diz o total real.
    busca: BuscaComTeto[dict] = BuscaComTeto(
        **leitores_json(_RESPOSTA),
        tribunal="TJPA",
        rotulo="data_julgamento",
        teto=MAX_RESULTS,
        por_pagina=RESULTS_PER_PAGE,
        piso=PISO_DATA_JULGAMENTO,
        buscar=_get_page,
        parse=cjsg_parse_manager,
        sleep_time=sleep_time,
        teto_da_contagem=MAX_RESULTS,
        data_do_item=_data_julgamento,
        nome_dos_itens="decisões",
        paginas_declaradas=lambda pagina: paginas_declaradas_json(pagina, "data", "totalPages"),
        listas_da_janela=_listas_da_janela,
    )
    # Acima do teto, o BFF responde à página além da última com a última, sem
    # erro; por isso o total corta as páginas pedidas antes da requisição.
    return baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        inp.data_julgamento_inicio,
        inp.data_julgamento_fim,
        OpcoesDaColeta(
            auto_chunk=inp.auto_chunk,
            retomada=retomada,
        ),
    )
