"""Consultas autenticadas do PDPJ via ``Authorization: Bearer <token>``.

Os perfis ``listagem`` e ``documento`` de :class:`~juscraper.aggregators.pdpj.client.PdpjScraper`
definem prazos e tentativas. Os métodos propagam falhas para o cliente decidir
se interrompe o lote ou devolve uma linha com o motivo. Uma resposta 200
malformada levanta :class:`~juscraper.core.exceptions.InvalidJSONResponseError`.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial
from itertools import chain
from typing import TYPE_CHECKING, Any, cast

import requests

from juscraper.common.sob_demanda import pd

from ...core.corpo_json import exigir_json
from ...core.exceptions import ColetaParcialError, InvalidJSONResponseError
from ...core.failures import (
    MOTIVO_NAO_ENCONTRADO,
    capturar_falha_do_item,
    descrever_erro,
    falha_vira_linha,
    repetir_resolve,
)
from ...core.http import RequestFn
from ...core.intervalo import IntervaloEntrePedidos
from ...core.tabelas import tabela
from ...utils.pagination import ColetaPorCursor, Paginas, exigir_avanco_do_cursor, maior_pagina, pagina_pedida
from .._pdpj_sso.ausencia import e_processo_inexistente, e_sem_registro, motivo_do_documento
from .parse import COLUNAS_PESQUISA, parse_pesquisa_response

if TYPE_CHECKING:
    from ...utils.pagination.retomada import Retomada

logger = logging.getLogger(__name__)

# Base URL completa da API DATALAKE - API Processos.
BASE_URL = "https://api-processo-integracao.data-lake.pdpj.jus.br/processo-api/api/v1"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

PERFIL_LISTAGEM = "listagem"
PERFIL_DOCUMENTO = "documento"

STATUS_SEM_REGISTRO = 404
"""Resposta da API a processo inexistente nos endpoints por processo, e à
``pesquisa`` sem resultado ("Não foram encontrados registros")."""


# Querystring dos filtros de busca: os nomes canônicos dos schemas viram os nomes
# camelCase que a API recebe em ``GET /api/v1/processos`` e ``/processos:contar``.
# ``contar`` usa um subconjunto destas chaves (ver ``InputContarPdpj``).
_QUERY_PARAM_MAP: dict[str, str] = {
    "numero_processo": "numeroProcesso",
    "numero_processo_sintetico": "numeroProcessoSintetico",
    "id": "id",
    "id_fonte_dados_codex": "idFonteDadosCodex",
    "cpf_cnpj_parte": "cpfCnpjParte",
    "nome_parte": "nomeParte",
    "outro_nome_parte": "outroNomeParte",
    "polo_parte": "poloParte",
    "situacao_parte": "situacaoParte",
    "nome_representante": "nomeRepresentante",
    "oab_representante": "oabRepresentante",
    "cpf_representante": "cpfRepresentante",
    "href": "href",
    "id_assunto_judicial": "idAssuntoJudicial",
    "id_classe": "idClasse",
    "id_orgao_julgador": "idOrgaoJulgador",
    "instancia": "instancia",
    "fase": "fase",
    "situacao_atual": "situacaoAtual",
    "segmento_justica": "segmentoJustica",
    "tribunal": "tribunal",
    "tipo_operacao": "tipoOperacao",
    "numero_historico": "numeroHistorico",
    "data_atualizacao_inicio": "dataHoraAtualizacaoInicio",
    "data_atualizacao_fim": "dataHoraAtualizacaoFim",
    "data_primeiro_ajuizamento_inicio": "dataHoraPrimeiroAjuizamentoInicio",
    "data_primeiro_ajuizamento_fim": "dataHoraPrimeiroAjuizamentoFim",
    "campo_ordenacao": "campoOrdenacao",
}


def _to_query_params(model_data: dict[str, Any]) -> dict[str, Any]:
    """Converte um dict com nomes canonicos para querystring camelCase.

    Valores ``None`` sao ignorados; listas viram strings com itens
    separados por virgula (formato esperado pela API).
    """
    out: dict[str, Any] = {}
    for key, value in model_data.items():
        if value is None:
            continue
        api_key = _QUERY_PARAM_MAP.get(key, key)
        if isinstance(value, list):
            out[api_key] = ",".join(str(v) for v in value)
        else:
            out[api_key] = value
    return out


def fetch_processo_existe(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> bool:
    """Consulta ``/existe``. Uma resposta fora dos booleanos JSON levanta ``InvalidJSONResponseError``.

    A API nega o processo com 404, e não com ``false`` (#1393); o 404 sem a mensagem dela sobe. O processo que o
    gancho de :func:`confirmador_de_ausencia` dá por ausente também não existe.
    """
    url = f"{base_url}/processos/{numero_processo}/existe"
    try:
        response = request_fn("GET", url, perfil=PERFIL_LISTAGEM)
    except ProcessoAusenteError:
        return False
    except requests.HTTPError as exc:
        if e_processo_inexistente(exc):
            return False
        raise
    return exigir_json(response, bool)


def fetch_processo_detalhes(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> list[dict[str, Any]]:
    """Exige uma lista de tramitações. Lista vazia indica processo ausente."""
    url = f"{base_url}/processos/{numero_processo}"
    response = request_fn("GET", url, perfil=PERFIL_LISTAGEM)
    detalhes: list[dict[str, Any]] = exigir_json(response, list)
    if not all(isinstance(item, dict) for item in detalhes):
        raise InvalidJSONResponseError.fora_da_forma(response)
    return detalhes


def _fetch_objeto(request_fn: RequestFn, url: str) -> dict[str, Any]:
    response = request_fn("GET", url, perfil=PERFIL_LISTAGEM)
    return exigir_json(response, dict)


def fetch_processo_documentos(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> dict[str, Any]:
    """Recupera a lista de documentos do processo."""
    return _fetch_objeto(request_fn, f"{base_url}/processos/{numero_processo}/documentos")


def fetch_processo_movimentos(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> dict[str, Any]:
    """Recupera a lista de movimentos do processo."""
    return _fetch_objeto(request_fn, f"{base_url}/processos/{numero_processo}/movimentos")


def fetch_processo_partes(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> dict[str, Any]:
    """Recupera a lista de partes do processo."""
    return _fetch_objeto(request_fn, f"{base_url}/processos/{numero_processo}/partes")


def fetch_documento_texto(
    request_fn: RequestFn,
    numero_processo: str,
    id_documento: str,
    *,
    base_url: str = BASE_URL,
) -> str:
    """Recupera o texto bruto de um documento (UTF-8)."""
    url = f"{base_url}/processos/{numero_processo}/documentos/{id_documento}/texto"
    response = request_fn("GET", url, perfil=PERFIL_DOCUMENTO)
    try:
        return response.content.decode("utf-8")
    except UnicodeDecodeError:
        logger.warning(
            "Decodificacao UTF-8 falhou para doc %s do processo %s. Usando response.text.",
            id_documento, numero_processo,
        )
        return response.text


def fetch_documento_binario(
    request_fn: RequestFn,
    numero_processo: str,
    id_documento: str,
    *,
    base_url: str = BASE_URL,
) -> bytes:
    """Recupera o binario do documento (HTML, PDF, imagem etc)."""
    url = f"{base_url}/processos/{numero_processo}/documentos/{id_documento}/binario"
    response = request_fn("GET", url, perfil=PERFIL_DOCUMENTO)
    return response.content


def levantar_parcial_da_pesquisa(rows: list[dict[str, Any]], pagina: int, exc: Exception) -> None:
    """Guarda as linhas lidas em ``ColetaParcialError.resultado`` se repetir a consulta puder resolver.

    Nos demais casos, o chamador relança a exceção original. O cursor não informa quantas páginas faltam.
    """
    if rows and repetir_resolve(exc):
        raise ColetaParcialError(
            f"PDPJ: a página {pagina} da pesquisa falhou ({descrever_erro(exc)}), e a busca parou. "
            f"As {len(rows)} linha(s) lidas antes estão no atributo .resultado do erro; "
            f"faltam as pedidas da {pagina} em diante.",
            resultado=pd.DataFrame(rows),
            falhas=[(None, None, exc)],
        ) from exc


def fetch_pesquisa(
    request_fn: RequestFn,
    params: dict[str, Any],
    *,
    base_url: str = BASE_URL,
) -> dict[str, Any] | None:
    """Busca uma página de ``/processos``. Só o 404 com mensagem de ausência devolve ``None``.

    O cursor pode vir preenchido até na última página. Para distinguir o fim
    da coleta de uma resposta inválida, exige ``content`` como lista e aceita
    ``null`` só com ``numberOfElements`` inteiro igual a zero.
    """
    try:
        response = request_fn("GET", f"{base_url}/processos", params=params, perfil=PERFIL_LISTAGEM)
    except requests.HTTPError as exc:
        if e_sem_registro(exc):
            return None
        raise
    data: dict[str, Any] = exigir_json(response, dict)
    content = data.get("content")
    elementos = data.get("numberOfElements")
    # ``false`` e ``0.0`` também são ``== 0``, e ``bool`` herda de ``int``; a
    # chave ``content`` tem de estar presente, com ``null``.
    zero = isinstance(elementos, int) and not isinstance(elementos, bool) and elementos == 0
    if "content" in data and content is None and zero:
        return {**data, "content": []}
    if not isinstance(content, list):
        raise InvalidJSONResponseError.fora_da_forma(response)
    return data


def ler_pagina_da_pesquisa(
    request_fn: RequestFn,
    base_params: dict[str, Any],
    search_after: list[Any] | None,
    pagina: int,
    *,
    base_url: str = BASE_URL,
) -> tuple[list[dict[str, Any]], list[Any] | None, int | None] | None:
    """Linhas, cursor e total de uma página da ``pesquisa``; ``None`` no 404 sem registros.

    Raises:
        PaginaInesperadaError: Quando a página com linhas devolve o cursor
            que recebeu (:func:`~juscraper.utils.pagination.exigir_avanco_do_cursor`);
            a página vazia encerra a coleta, com qualquer cursor.
    """
    params = dict(base_params)
    if search_after is not None:
        # API espera searchAfter como string CSV: timestamp,id
        params["searchAfter"] = ",".join(str(v) for v in search_after)
    data = fetch_pesquisa(request_fn, params, base_url=base_url)
    if data is None:
        return None
    page_rows, proximo, total = parse_pesquisa_response(data)
    exigir_avanco_do_cursor(search_after, proximo if page_rows else None, tribunal="PDPJ", pagina=pagina)
    return page_rows, proximo, total


def paginar_pesquisa(
    ler_pagina: Callable[[list[Any] | None, int], tuple[list[dict[str, Any]], list[Any] | None, int | None] | None],
    permitidas: Paginas | None,
    retomada: Retomada | None = None,
    *,
    sleep_time: float = 0.0,
) -> list[dict[str, Any]]:
    """Segue ``searchAfter`` até o fim dos dados, do cursor ou das páginas pedidas.

    Lê também as páginas intermediárias, mas só guarda linhas das pedidas.
    :func:`ler_pagina_da_pesquisa` reconhece o 404 sem registros e rejeita
    cursor repetido em página com dados. Para falhas parciais, veja
    :func:`levantar_parcial_da_pesquisa`.

    Com ``retomada``, grava o cursor mesmo nas páginas intermediárias e
    continua da última página salva. Uma coleta concluída dispensa novos
    pedidos. O primeiro total de cada sessão permite avisar se ele mudou.
    As linhas ficam na pasta e a lista devolvida fica vazia.
    """
    coleta: ColetaPorCursor[list[dict[str, Any]]] = ColetaPorCursor(
        retomada, lambda linhas: tabela(linhas or [], COLUNAS_PESQUISA),
        ate=None if permitidas is None else maior_pagina(permitidas),
    )
    intervalo = IntervaloEntrePedidos()
    while coleta.por_pedir:
        pagina = coleta.unidade
        try:
            with intervalo.pedido(sleep_time):
                lida = ler_pagina(cast("list[Any] | None", coleta.cursor), pagina)
        except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
            levantar_parcial_da_pesquisa(list(chain.from_iterable(coleta.guardadas)), pagina, exc)
            raise
        if lida is None:
            break
        page_rows, search_after, total = lida
        coleta.observar(0, total)
        coleta.guardar(page_rows if pagina_pedida(permitidas, pagina) else [], search_after or None)
        if not search_after or not page_rows or not coleta.por_pedir:
            break
    coleta.concluir()
    return list(chain.from_iterable(coleta.guardadas))


# Em setembro de 2026, o data lake respondia 500, e não 404, nos endpoints por
# processo quando o processo não estava no índice dele; a ``pesquisa`` por
# ``numeroProcesso`` respondia 404 ao mesmo processo. Medido em campo nas duas
# direções: todo processo que deu 404 na ``pesquisa`` deu 500 nos endpoints, e
# nenhum que deu 200 na ``pesquisa`` ficou sem resposta. O 500 sozinho não
# distingue ausência de pane, e a ``pesquisa`` sozinha nunca marca ausência.
# Em 25/12/2026 (#1393), um CNJ inexistente deu 404 em todos os endpoints; um
# processo real fora do índice não foi medido de novo, e o 500 segue conferido.
_STATUS_A_CONFIRMAR = 500


class ProcessoAusenteError(Exception):
    """O endpoint do processo respondeu 500 e a ``pesquisa`` por número, 404."""


def pesquisa_sem_registro(request_fn: RequestFn, numero_processo: str, *, base_url: str = BASE_URL) -> bool:
    """Diz se a ``pesquisa`` por ``numeroProcesso`` responde 404, numa tentativa só.

    Uma tentativa porque a pesquisa serve só de sinal: se ela falhar por outro
    motivo, o processo segue as tentativas do próprio perfil, e retentar a
    pesquisa atrasaria esse caminho. A falha que não vira linha na matriz de
    falhas (``destino_da_falha``) sobe, para o lote do processo.
    """
    uma_tentativa = partial(request_fn, max_retries=1)
    try:
        return fetch_pesquisa(uma_tentativa, {"numeroProcesso": numero_processo}, base_url=base_url) is None
    except Exception as exc:
        if not falha_vira_linha(exc):
            raise
        return False


def confirmador_de_ausencia(
    request_fn: RequestFn,
    numero_processo: str,
    *,
    base_url: str = BASE_URL,
) -> Callable[[requests.Response], None]:
    """Gancho ``on_response`` que confirma o primeiro 500 do processo pela ``pesquisa``.

    O core chama o gancho em cada resposta, antes de decidir se retenta, e a
    exceção que ele levanta propaga sem novas tentativas. Só o primeiro 500 de
    uma chamada dispara a pesquisa; os seguintes, depois de ela não confirmar a
    ausência, seguem o perfil. ``request_fn`` faz a pesquisa e não pode levar o
    próprio gancho.

    Raises:
        ProcessoAusenteError: Quando a pesquisa responde 404.
    """
    pendente = True

    def gancho(resposta: requests.Response) -> None:
        nonlocal pendente
        if not pendente or resposta.status_code != _STATUS_A_CONFIRMAR:
            return
        pendente = False
        if pesquisa_sem_registro(request_fn, numero_processo, base_url=base_url):
            raise ProcessoAusenteError(numero_processo)

    return gancho


def _contagem(data: object) -> int | None:
    """Extrai o total das formas aceitas, ``42`` ou ``{"total": 42}``, inteiro não negativo."""
    if isinstance(data, dict):
        data = data.get("total")
    # ``bool`` herda de ``int``: ``true`` não é contagem.
    if isinstance(data, int) and not isinstance(data, bool) and data >= 0:
        return data
    return None


def fetch_contar(
    request_fn: RequestFn,
    params: dict[str, Any],
    *,
    base_url: str = BASE_URL,
) -> int:
    """Total de processos que casam com ``params`` (``/processos:contar``).

    Raises:
        InvalidJSONResponseError: Quando o corpo não é JSON, ou é JSON que não
            traz um inteiro.
    """
    response = request_fn("GET", f"{base_url}/processos:contar", params=params, perfil=PERFIL_LISTAGEM)
    total = _contagem(exigir_json(response))
    if total is None:
        raise InvalidJSONResponseError.fora_da_forma(response)
    return total


def _motivo_do_conteudo(exc: BaseException) -> str:
    """O de ``motivo_do_documento``, e ``nao_encontrado`` também no 404 que diz que o processo não existe.

    Como nos métodos por processo. No JusBR, esse 404 contradiz a listagem e fica ``http_404``; aqui a tabela
    de documentos pode ser montada por quem usa (#1393).
    """
    return MOTIVO_NAO_ENCONTRADO if e_processo_inexistente(exc) else motivo_do_documento(exc)


def buscar_conteudo(
    buscar: Callable[..., Any],
    request_fn: RequestFn,
    cnj_limpo: str,
    id_documento: str,
    base_url: str,
) -> tuple[Any, str | None]:
    """Busca texto ou binario; devolve ``(conteudo, None)`` ou ``(None, motivo)``.

    A falha sai com o motivo de ``_motivo_do_conteudo``, e o destino dela é o de
    ``destino_da_falha`` (``juscraper.core.failures``). Uma resposta 200 com
    corpo vazio chega como ``""`` ou ``b""`` e não é falha.
    """
    with capturar_falha_do_item(_motivo_do_conteudo) as falha:
        return buscar(request_fn, cnj_limpo, id_documento, base_url=base_url), None
    return None, falha.motivo
