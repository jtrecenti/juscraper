"""Baixa as respostas da pesquisa de jurisprudência do TJPA."""
import json
from datetime import date

import requests

from juscraper.common.datas import ler_data_iso
from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.utils.divisao import BuscaComTeto, OpcoesDaColeta, baixar_com_teto, leitores_json
from juscraper.utils.pagination import Retomada, paginas_declaradas_json

from .parse import RESPOSTA as _RESPOSTA
from .parse import cjsg_parse_manager
from .schemas import ORIGENS, TIPOS, InputCJSGTJPA
from .subdivisao import subdivisor

BASE_URL = "https://jurisprudencia.tjpa.jus.br/bff/api/decisoes/buscar"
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

    Raises:
        PaginaInesperadaError: Página sem ``data.totalElements`` ou sem a lista
            ``data.content``, teto diferente de ``MAX_RESULTS``, ou página dentro
            do total vazia ou com as decisões de outra.
    """
    def _pedir_filtrada(filtros: InputCJSGTJPA, pagina_1based: int) -> dict:
        payload = build_cjsg_payload(filtros, pagina_0based=pagina_1based - 1)
        resp = post_cjsg(request_fn, payload)
        resp.encoding = "utf-8"
        return _conferir_teto(exigir_json(resp, dict), pagina_1based)

    def _get_page(inicio: str | None, fim: str | None, pagina_1based: int) -> dict:
        janela = inp.model_copy(update={"data_julgamento_inicio": inicio, "data_julgamento_fim": fim})
        return _pedir_filtrada(janela, pagina_1based)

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
        listas_da_janela=subdivisor(inp, _pedir_filtrada, MAX_RESULTS),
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
