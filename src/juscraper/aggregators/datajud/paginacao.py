"""Validação das páginas do cursor ``search_after`` em ``DatajudScraper.listar_processos``.

Cada verificação que falha levanta ``ColetaParcialError`` com o diagnóstico
de alias, página e registros recebidos; ``client.py`` preenche
``erro.resultado`` com as páginas já guardadas. Aqui ficam também o estado do
cursor gravado na pasta da retomada e a coleta parcial dos aliases.
"""
from __future__ import annotations

import logging
import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, NamedTuple, NoReturn, cast

import requests

from juscraper.common.sob_demanda import pd

from ...common.avisos import avisar
from ...core.exceptions import ColetaParcialError, PaginaInesperadaError, RetryExhaustedError
from ...core.failures import descrever_erro, exemplos_do_aviso, status_http
from ...utils.divisao.avisos import REQUISICOES_SEM_AVISO
from ...utils.pagination import exigir_avanco_do_cursor
from .parse import TotalDaConsulta, contagem_da_resposta, tabela_vazia

if TYPE_CHECKING:
    from ...utils.pagination.retomada import Retomada

logger = logging.getLogger(__name__)


class _FimPagina(NamedTuple):
    """Contexto mínimo para diagnosticar o término de uma página."""

    alias: str
    pagina: int
    recebidos: int
    last_page: int | None
    # Página da busca seguinte; é a mesma ``pagina`` quando ela vem em pedaços após o fallback.
    proxima_pagina: int
    # Quanto o total cresceu desde a sessão que começou a percorrer o cursor: o que pode faltar no percorrido
    # sem ser término prematuro. O processo novo antes do cursor conta no total e nunca é percorrido; o que sai
    # não deixa falta (o de antes do cursor já foi contado). A troca que entra antes e sai depois do cursor, com o
    # mesmo total, ainda passa da folga e levanta: só uma recontagem a distinguiria do corte do cursor.
    folga: int = 0


def _ultimo_sort(hits: list[dict[str, Any]]) -> list[Any] | None:
    """O ``sort`` do último hit, o cursor da busca seguinte; ``None`` sem hits ou sem ``sort`` em lista."""
    ultimo = hits[-1].get("sort") if hits else None
    return ultimo if isinstance(ultimo, list) else None


def _next_search_after(hits: list[dict[str, Any]], *, alias: str, effective_size: int) -> list[Any] | None:
    """Cursor da busca seguinte; ``None`` no fim. ``hits`` já passou por :func:`_hits_da_pagina`."""
    if not hits or len(hits) < effective_size:
        logger.info(
            "Last page reached for alias %s (less than %d results or no hits).",
            alias,
            effective_size,
        )
        return None
    search_after = _ultimo_sort(hits)
    if search_after is None:
        logger.warning(
            "Sort parameters for 'search_after' not found in last hit. "
            "Cannot continue deep pagination."
        )
        return None
    return search_after


def _size_do_pedaco(teto: int, restante: int) -> int:
    """``size`` da próxima busca: o que falta da página, dividido em pedaços iguais de até ``teto``.

    Sem fallback, ``teto`` é ``tamanho_pagina`` e a página vem numa busca só.
    Pedaços iguais evitam um último pedaço minúsculo, que ficaria abaixo do
    mínimo do fallback se levasse 504.
    """
    pedacos = math.ceil(restante / teto)
    return math.ceil(restante / pedacos)


def _teto_apos_busca(teto: int, pedido: int, efetivo: int) -> int:
    """Teto de ``size`` das buscas seguintes.

    ``call_datajud_api`` reduz ``size`` no payload quando faz o fallback de
    504/timeout; o tamanho reduzido vira o teto. Um pedido menor que o teto,
    o pedaço que fecha a página, não o rebaixa.
    """
    return efetivo if efetivo < pedido else teto


def _total_em_texto(total: TotalDaConsulta) -> str:
    """O total da consulta, com "pelo menos" quando o Elasticsearch parou de contar."""
    return str(total.value) if total.relation == "eq" else f"pelo menos {total.value}"


def _mensagem_falha_parcial(
    alias: str,
    pagina: int,
    recebidos: int,
    total_info: TotalDaConsulta | None,
) -> str:
    """Mensagem do ``ColetaParcialError``: quanto veio e quanto a consulta achou.

    ``total_info`` é o ``hits.total`` da página 1 (``None`` se a falha foi nela);
    com ``relation == "gte"``, o texto diz "pelo menos".
    """
    inicio = f"DataJud: falha ao consultar alias {alias!r} na página {pagina}."
    if total_info is None:
        return f"{inicio} Resultados parciais em erro.resultado: nenhum registro recebido."
    recebidos_txt = f"{inicio} Resultados parciais em erro.resultado: {recebidos} registro(s) recebido(s)"
    return f"{recebidos_txt} de {_total_em_texto(total_info)} encontrado(s) pela consulta."


def _falha_pagina(mensagem: str, causa: Exception) -> NoReturn:
    """Propaga falha de página com a causa original preservada."""
    raise ColetaParcialError(
        mensagem,
        resultado=pd.DataFrame(),
        falhas=[(None, None, causa)],
    ) from causa


def _total_primeira_pagina(api_response: dict[str, Any], alias: str, pagina: int) -> TotalDaConsulta:
    """Valida o total da primeira página com a mesma regra de ``contar_processos``."""
    try:
        total = contagem_da_resposta(api_response)
    except TypeError as causa:
        partes = (
            _mensagem_falha_parcial(alias, pagina, 0, None),
            _descrever_resposta_parcial(api_response),
            f"Resposta inválida: {descrever_erro(causa)}.",
        )
        _falha_pagina(" ".join(filter(None, partes)), causa)
    logger.info("Total de processos encontrados para %s: %s (%s)", alias, total.value, total.relation)
    return total


def _avisar_coleta_grande(
    api_response: dict[str, Any], alias: str, total: TotalDaConsulta, pedidos: int, last_page: int | None
) -> None:
    """Avisa, na primeira busca sem ``paginas``, que a coleta passa de :data:`REQUISICOES_SEM_AVISO` pedidos.

    ``pedidos`` já desconta o que a pasta da retomada tem e conta pelo ``size`` efetivo, que o fallback de 504
    reduz. A resposta parcial não avisa: o total dela não vale, e a coleta para nela.
    """
    if last_page is not None or pedidos <= REQUISICOES_SEM_AVISO or _descrever_resposta_parcial(api_response):
        return
    avisar(
        f"DataJud: a consulta em {alias} achou {_total_em_texto(total)} processos, e esta coleta faz {pedidos} "
        "pedidos. Para limitá-la, interrompa e use filtros ou 'paginas' (contar_processos dá o total sem baixar "
        "nada); para poder continuá-la depois, use 'retomada'.",
    )


def _hits_da_pagina(
    api_response: object,
    alias: str,
    pagina: int,
    recebidos: int,
    total_info: TotalDaConsulta | None,
) -> list[dict[str, Any]]:
    """Valida a estrutura dos resultados antes do uso do cursor."""
    diagnostico = _mensagem_falha_parcial(alias, pagina, recebidos, total_info)
    hits_obj = api_response.get("hits") if isinstance(api_response, dict) else None
    if not isinstance(hits_obj, dict):
        causa: Exception = TypeError("Campo 'hits' da resposta DataJud deve ser um objeto.")
        _falha_pagina(f"{diagnostico} Resposta inválida: campo 'hits' deve ser um objeto.", causa)
    if "hits" not in hits_obj:
        causa = ValueError("Campo obrigatório 'hits.hits' ausente na resposta DataJud.")
        _falha_pagina(f"{diagnostico} Resposta inválida: campo 'hits.hits' ausente.", causa)
    hits = hits_obj["hits"]
    if not isinstance(hits, list):
        causa = ValueError("Campo 'hits.hits' da resposta DataJud deve ser uma lista.")
        _falha_pagina(f"{diagnostico} Resposta inválida: campo 'hits.hits' deve ser uma lista.", causa)
    if any(not isinstance(hit, dict) for hit in hits):
        causa = TypeError("Cada elemento de 'hits.hits' da resposta DataJud deve ser um objeto.")
        _falha_pagina(f"{diagnostico} Resposta inválida: cada hit deve ser um objeto.", causa)
    return hits


def _verificar_avanco(
    search_after: list[Any] | None,
    hits: list[dict[str, Any]],
    pagina: int,
    diagnostico: Callable[[], str],
) -> None:
    """:func:`~juscraper.utils.pagination.exigir_avanco_do_cursor` em cada busca, inclusive nos pedaços do fallback.

    O payload ordena por ``id.keyword`` crescente, daí ``crescente``. A falha
    vira ``ColetaParcialError`` com ``diagnostico()`` no começo da mensagem.
    """
    try:
        exigir_avanco_do_cursor(search_after, _ultimo_sort(hits), tribunal="DataJud", pagina=pagina, crescente=True)
    except PaginaInesperadaError as causa:
        _falha_pagina(f"{diagnostico()} {descrever_erro(causa)}.", causa)


def _verificar_termino_prematuro(
    hits: list[dict[str, Any]],
    effective_size: int,
    total_info: TotalDaConsulta | None,
    percorridos: int,
    contexto: _FimPagina,
) -> None:
    """Sinaliza página vazia ou curta antes do total exato.

    Vale com e sem ``paginas``: ``percorridos`` conta todas as páginas
    percorridas pelo cursor, inclusive as que ``paginas`` descarta, então
    uma página curta antes do total é falha mesmo quando a última página
    pedida ainda não chegou. Na retomada, falta no percorrido até
    ``contexto.folga`` sem falha (ver :class:`_FimPagina`); sem ela, a
    retomada cujo total cresceu pararia ali em toda sessão.
    """
    total_exato = _total_exato(total_info)
    if total_exato is None or percorridos >= total_exato - contexto.folga:
        return
    if not hits:
        causa = RuntimeError("Página vazia antes de alcançar o total exato da consulta.")
    elif len(hits) < effective_size:
        causa = RuntimeError("Página curta antes de alcançar o total exato da consulta.")
    else:
        return
    diagnostico = _mensagem_falha_parcial(contexto.alias, contexto.pagina, contexto.recebidos, total_info)
    _falha_pagina(f"{diagnostico} Paginação encerrada prematuramente: {descrever_erro(causa)}.", causa)


def _total_exato(total_info: TotalDaConsulta | None) -> int | None:
    """Total informado pela consulta quando exato (``relation == "eq"``); ``None`` nos outros casos."""
    return total_info.value if total_info is not None and total_info.relation == "eq" else None


def _verificar_fim_pagina(
    hits: list[dict[str, Any]],
    effective_size: int,
    total_info: TotalDaConsulta | None,
    percorridos: int,
    contexto: _FimPagina,
) -> None:
    """Verifica cursor pendente e término prematuro após consumir a página."""
    total_exato = _total_exato(total_info)
    cursor_ausente = len(hits) >= effective_size and _ultimo_sort(hits) is None
    pagina_pendente = contexto.last_page is None or contexto.proxima_pagina <= contexto.last_page
    total_esgotado = total_exato is not None and percorridos >= total_exato - contexto.folga
    if cursor_ausente and pagina_pendente and not total_esgotado:
        mensagem = (
            f"DataJud: cursor search_after ausente no alias {contexto.alias!r} "
            f"após a página {contexto.pagina}; não foi possível consultar a próxima página."
        )
        _falha_pagina(mensagem, RuntimeError(mensagem))
    _verificar_termino_prematuro(hits, effective_size, total_info, percorridos, contexto)


LIMITE_DO_MOTIVO = 120
"""Caracteres do texto de cada ``reason`` citados na mensagem; o resto vira ``"…"``."""


def _motivo_do_shard(falha: object) -> tuple[str, str] | None:
    """``(chave, texto)`` do ``reason`` de um item de ``_shards.failures``; ``None`` sem motivo.

    A chave é o ``type``, quando há: o texto do mesmo erro muda de shard para
    shard (nó, endereço, horário), e agrupar por ele repetiria o motivo.
    """
    razao = falha.get("reason") if isinstance(falha, dict) else None
    if isinstance(razao, str):
        razao = {"reason": razao}
    if not isinstance(razao, dict):
        return None
    tipo, texto = razao.get("type"), razao.get("reason")
    if isinstance(texto, str) and len(texto) > LIMITE_DO_MOTIVO:
        texto = texto[:LIMITE_DO_MOTIVO].rstrip() + "…"
    partes = [str(parte) for parte in (tipo, texto) if parte]
    return (partes[0], ": ".join(partes)) if partes else None


def _motivos_dos_shards(shards: dict[str, Any]) -> str:
    """Motivos distintos de ``_shards.failures``, como ``" (motivo: tipo: texto)"``; vazio sem motivo.

    Um motivo por ``type``, com o texto encurtado, e só os primeiros, por
    :func:`~juscraper.core.failures.exemplos_do_aviso`: com o DataJud
    sobrecarregado, dezenas de shards falham com o mesmo erro.
    """
    falhas = shards.get("failures")
    motivos: dict[str, str] = {}
    for falha in falhas if isinstance(falhas, list) else []:
        motivo = _motivo_do_shard(falha)
        if motivo:
            motivos.setdefault(*motivo)
    return f" (motivo: {'; '.join(exemplos_do_aviso(list(motivos.values())))})" if motivos else ""


def _descrever_shards_falhos(shards: object) -> str:
    """``"N de T shard(s) falharam"``, com os motivos; vazio sem ``_shards.failed > 0``."""
    falhos = shards.get("failed") if isinstance(shards, dict) else None
    if not isinstance(falhos, int) or isinstance(falhos, bool) or falhos <= 0:
        return ""
    shards = cast(dict[str, Any], shards)
    total = shards.get("total")
    de_total = f" de {total}" if isinstance(total, int) and not isinstance(total, bool) else ""
    return f"{falhos}{de_total} shard(s) falharam{_motivos_dos_shards(shards)}"


def _descrever_resposta_parcial(
    api_response: object,
    consequencia: str = "a página e o total podem estar incompletos",
) -> str:
    """Texto da resposta 200 incompleta do Elasticsearch; vazio na resposta completa.

    Incompleta é a busca que estourou o tempo (``timed_out: true``) ou em
    que algum shard falhou (``_shards.failed > 0``). ``_shards`` ou
    ``timed_out`` ausentes, ou resposta que não é objeto, contam como
    resposta completa.
    """
    if not isinstance(api_response, dict):
        return ""
    problemas = []
    if api_response.get("timed_out") is True:
        problemas.append("a busca excedeu o tempo limite (timed_out)")
    shards_falhos = _descrever_shards_falhos(api_response.get("_shards"))
    if shards_falhos:
        problemas.append(shards_falhos)
    if not problemas:
        return ""
    return f"Resposta parcial do Elasticsearch: {' e '.join(problemas)}; {consequencia}."


def _verificar_resposta_parcial(
    api_response: dict[str, Any],
    total_info: TotalDaConsulta | None,
    contexto: _FimPagina,
) -> None:
    """Sinaliza resposta parcial do Elasticsearch (shards falhos ou ``timed_out``), mesmo com HTTP 200.

    Com resposta parcial, a página pode vir incompleta ou vazia, e o cursor
    dela pularia os registros perdidos; por isso a coleta do alias para aqui.
    """
    falha = _descrever_resposta_parcial(api_response)
    if not falha:
        return
    diagnostico = _mensagem_falha_parcial(contexto.alias, contexto.pagina, contexto.recebidos, total_info)
    _falha_pagina(f"{diagnostico} {falha}", RuntimeError(falha))


def _verificar_pagina_vazia(
    api_response: dict[str, Any],
    effective_size: int,
    total_info: TotalDaConsulta | None,
    percorridos: int,
    contexto: _FimPagina,
) -> None:
    """Detecta página vazia inconsistente antes de entregá-la ao consumidor.

    A resposta parcial vem primeiro: sem hits, não há o que preservar da
    página, e ela passaria por fim legítimo ou por término prematuro.
    ``hits.hits`` já passou por :func:`_hits_da_pagina`.
    """
    hits = api_response["hits"]["hits"]
    if not hits:
        _verificar_resposta_parcial(api_response, total_info, contexto)
        _verificar_termino_prematuro(hits, effective_size, total_info, percorridos, contexto)


def _verificar_data_frame_vazio(
    api_response: dict[str, Any],
    alias: str,
    pagina: int,
    recebidos: int,
    total_info: TotalDaConsulta | None,
) -> None:
    """Distingue fim vazio legítimo de hits que não geraram dados úteis."""
    if not api_response["hits"]["hits"]:
        return
    causa = ValueError("A página contém hits, mas não produziu dados utilizáveis no DataFrame.")
    mensagem = (
        f"{_mensagem_falha_parcial(alias, pagina, recebidos, total_info)} "
        "A resposta continha hits, mas o parsing não produziu dados utilizáveis."
    )
    _falha_pagina(mensagem, causa)


DICA_TIMEOUT = (
    " Reduza o recorte (por exemplo, com data_ajuizamento_inicio/_fim) ou aumente "
    "o timeout com politica={'busca': {'timeout': ...}}."
)


def _e_timeout_de_leitura(exc: Exception) -> bool:
    """``Timeout`` que não é de conexão: ``ConnectTimeout`` também herda de ``ConnectionError``."""
    return isinstance(exc, requests.Timeout) and not isinstance(exc, requests.ConnectionError)


def _descrever_causa(exc: Exception) -> str:
    """Resume a falha de transporte para a mensagem do erro, com o status HTTP quando houver."""
    if isinstance(exc, RetryExhaustedError):
        return f"HTTP {exc.status_code} em todas as {exc.attempts} tentativas"
    if (status := status_http(exc)) is not None:
        return f"HTTP {status}"
    if _e_timeout_de_leitura(exc):
        return "timeout"
    return descrever_erro(exc)


def _sufixo_causa(exc: Exception) -> str:
    """Fecha a mensagem da falha de transporte com a causa e, no timeout, o que ajustar."""
    dica = DICA_TIMEOUT if _e_timeout_de_leitura(exc) else ""
    return f" Causa: {_descrever_causa(exc)}.{dica}"


def _estado_inicial(cursor: object) -> tuple[list[Any] | None, int, int, int | None]:
    """``(search_after, recebidos, percorridos, total)`` de onde o cursor do alias continua.

    ``total`` é o da sessão que começou a percorrer o cursor; ``(None, 0, 0, None)`` no começo.
    """
    anterior = cast("dict[str, Any]", cursor or {})
    return (
        anterior.get("search_after"), anterior.get("recebidos", 0), anterior.get("percorridos", 0),
        anterior.get("total"),
    )


def _estado_do_cursor(
    search_after: list[Any] | None, percorridos: int, recebidos: int, total: int | None
) -> dict[str, Any] | None:
    """O cursor gravado com a busca, de onde a sessão seguinte continua; ``None`` no fim do cursor.

    Guarda também o ``total`` da sessão que começou a percorrer o cursor, de
    onde sai a folga do término prematuro (``_FimPagina.folga``). No fim, a retomada que
    encontra a última busca gravada sem o :meth:`Retomada.concluir` (a sessão
    caiu entre os dois) conclui a parte, em vez de recomeçar o cursor do início.
    """
    if search_after is None:
        return None
    return {"search_after": search_after, "percorridos": percorridos, "recebidos": recebidos, "total": total}


def _base_e_folga(total_base: int | None, total: int) -> tuple[int, int]:
    """O total da sessão que começou o cursor (``total`` no começo) e o quanto o de agora cresceu desde ela.

    O crescimento é a folga do término prematuro (``_FimPagina.folga``): o processo que entrou antes do cursor
    não aparece no percorrido; o que saiu não deixa falta.
    """
    base = total if total_base is None else total_base
    return base, max(0, total - base)


def _conferir_busca(
    api_response: dict[str, Any],
    hits: list[dict[str, Any]],
    effective_size: int,
    total_info: TotalDaConsulta | None,
    contexto: tuple[_FimPagina, int, bool],
) -> None:
    """Conferências da busca entregue: resposta parcial e, no fim do cursor, término prematuro.

    ``contexto`` é o da página, com os processos percorridos e se o cursor acabou nela.
    """
    fim_pagina, percorridos, fim_do_cursor = contexto
    _verificar_resposta_parcial(api_response, total_info, fim_pagina)
    if fim_do_cursor:
        _verificar_fim_pagina(hits, effective_size, total_info, percorridos, fim_pagina)


def _levantar_coleta_parcial(
    diagnosticos: list[str],
    falhas: list[tuple[str | None, str | None, Exception]],
    primeiro: ColetaParcialError,
    resultado: pd.DataFrame,
    retomada: Retomada | None,
) -> NoReturn:
    """O ``ColetaParcialError`` dos aliases, ``from`` o ``primeiro`` que falhou; com a pasta, ``resultado`` é ela."""
    mensagem = "DataJud: coleta parcial. " + "; ".join(diagnosticos)
    erro = None if retomada is None else retomada.coleta_parcial(falhas[0][2], tabela_vazia, mensagem)
    if erro is None:
        erro = ColetaParcialError(mensagem, resultado=resultado, falhas=falhas)
    erro.falhas = falhas
    raise erro from primeiro
