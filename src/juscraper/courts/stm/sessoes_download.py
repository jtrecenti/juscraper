"""Download das sessões de julgamento do STM e das pautas, na consulta pública do eproc de 2º grau.

As duas listas são o DataTables do eproc: ``POST`` com ``draw``, ``start`` e
``length``, e a resposta JSON com ``recordsTotal`` e ``data``. O eproc
responde HTTP 200 também ao erro, com um XML (``<erros><erro
descricao="..."/></erros>``) no lugar do JSON; por isso toda resposta passa
por :func:`~juscraper.core.parse_utils.exigir_json`. A consulta pública não
pede cookie nem captcha (sondagem de 06/12/2026).
"""
from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Sequence
from typing import Any, TypeGuard

import pandas as pd
from tqdm.auto import tqdm

from ...core.avisos import avisar
from ...core.exceptions import PaginaInesperadaError
from ...core.failures import (
    MOTIVO_ENTRADA_INVALIDA,
    avisar_falhas,
    consultar_em_lote,
    consultar_processo,
    exemplos_do_aviso,
)
from ...core.parse_utils import exigir_json
from ...utils.pagination import Paginas, RespostaJson, Retomada, baixar_paginas_pedidas
from .listar_sessoes_parse import EPROC_URL, registros_da_pagina, sessoes_parse_manager
from .movimentacoes_parse import MOTIVO_RESPOSTA_VAZIA
from .pautas_parse import ConsultaDePauta, pautas_parse_manager

logger = logging.getLogger("juscraper.stm")

ACAO_SESSOES = "consulta_publica/sessao_julgamento/listar_datatables"
ACAO_PAUTA = "consulta_publica/sessao_julgamento/listar_itens_datatables"
#: Sessões ou processos pautados por pedido. O eproc aceita mais (1000 numa
#: página só, em 06/12/2026), mas 100 é o que a tela usa; a maior pauta da
#: coleta de 05/12/2026 tinha 38 processos.
RESULTADOS_POR_PAGINA = 100

_XHR = {"X-Requested-With": "XMLHttpRequest"}
_RESPOSTA = RespostaJson(("recordsTotal",), ("data",), "IdSessaoJulgamento")
# O id das sessões do eproc: 30 dígitos.
_ID_SESSAO = re.compile(r"\d{30}")


def build_sessoes_data(pagina: int, data_inicio: str | None, data_fim: str | None) -> dict[str, Any]:
    """O formulário de uma página (1-based) da lista de sessões; as datas em ``DD/MM/AAAA``, vazias sem filtro."""
    return {
        "selOrgao": "",
        "txtDataInicial": data_inicio or "",
        "txtDataFinal": data_fim or "",
        "selTipoSessaoJulgamento": "",
        "hdnInfraTipoPagina": 1,
        "draw": pagina,
        "start": (pagina - 1) * RESULTADOS_POR_PAGINA,
        "length": RESULTADOS_POR_PAGINA,
    }


def build_pauta_data(id_sessao: str, inicio: int) -> dict[str, Any]:
    """O formulário de um trecho da pauta de uma sessão, a partir do processo ``inicio`` (0-based)."""
    return {"idSessao": id_sessao, "txtNumProcesso": "", "draw": 1, "start": inicio, "length": RESULTADOS_POR_PAGINA}


def pedir_datatables(request_fn: Callable[..., Any], acao: str, dados: dict[str, Any]) -> dict[str, Any]:
    """O JSON de um pedido ao DataTables do eproc.

    Raises:
        InvalidJSONResponseError: A resposta não é JSON (o XML de erro do eproc).
    """
    resp = request_fn("POST", EPROC_URL, params={"acao": acao}, data=dados, headers=_XHR, perfil="sessoes")
    return exigir_json(resp, dict)


def sessoes_download_manager(
    paginas: Paginas | None,
    *,
    intervalo: tuple[str | None, str | None] = (None, None),
    request_fn: Callable[..., Any],
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list[dict[str, Any]]:
    """As páginas pedidas da lista de sessões, cada uma o JSON do DataTables.

    ``intervalo`` é ``(início, fim)`` da data da sessão em ``DD/MM/AAAA``,
    ``None`` no lado aberto.

    A primeira traz ``recordsTotal``, de onde sai o total de páginas; cada
    página dentro do total tem de trazer sessões, sem repetir as de outra, e
    a primeira de várias tem de vir cheia.

    Raises:
        PaginaInesperadaError: A primeira página sem ``recordsTotal`` e a
            lista ``data``; uma página dentro do total vazia ou repetida.
    """
    return baixar_paginas_pedidas(
        paginas,
        lambda pagina: pedir_datatables(request_fn, ACAO_SESSOES, build_sessoes_data(pagina, *intervalo)),
        lambda dados: _RESPOSTA.contagem(dados, resultados_por_pagina=RESULTADOS_POR_PAGINA, tribunal="STM"),
        tribunal="STM",
        ler_parcial=sessoes_parse_manager,
        sleep_time=sleep_time,
        itens_da_pagina=_RESPOSTA.itens_da_pagina,
        itens="sessões",
        retomada=retomada,
    )


def id_sessao_valido(id_sessao: object) -> TypeGuard[str]:
    """Se ``id_sessao`` tem a forma do id do eproc (30 dígitos), como a coluna ``id_sessao`` de ``listar_sessoes``."""
    return isinstance(id_sessao, str) and _ID_SESSAO.fullmatch(id_sessao) is not None


def baixar_pauta(request_fn: Callable[..., Any], id_sessao: str, *, sleep_time: float = 0.0) -> list[dict[str, Any]]:
    """As páginas da pauta de uma sessão, conferidas: o total de processos é o ``recordsTotal``, sem repetição.

    Raises:
        PaginaInesperadaError: Uma resposta que não é o DataTables, um trecho
            vazio antes do total, ou processos a mais, a menos ou repetidos.
    """
    paginas: list[dict[str, Any]] = []
    vistos: list[object] = []
    total = None
    while total is None or len(vistos) < total:
        if paginas:
            # Pausa entre os trechos de uma mesma pauta, como entre as páginas de uma busca.
            time.sleep(sleep_time)
        pagina = pedir_datatables(request_fn, ACAO_PAUTA, build_pauta_data(id_sessao, len(vistos)))
        total, registros = registros_da_pagina(pagina, etapa="pauta")
        if not registros:
            break
        paginas.append(pagina)
        vistos += [registro.get("IdSessaoJulgamentoItem") for registro in registros]
    if len(vistos) != total or len(set(vistos)) != len(vistos):
        raise PaginaInesperadaError(
            f"STM pauta da sessão {id_sessao}: o eproc anunciou {total} processo(s) e entregou {len(vistos)} "
            f"({len(set(vistos))} distintos).",
            tribunal="STM",
            etapa="pauta",
        )
    return paginas


def _consultar_pauta(request_fn: Callable[..., Any], id_sessao: object, sleep_time: float) -> ConsultaDePauta:
    """A consulta da pauta de uma sessão, com a falha no motivo; o id fora da forma sai sem pedido."""
    if not id_sessao_valido(id_sessao):
        return ConsultaDePauta(id_sessao, None, MOTIVO_ENTRADA_INVALIDA)
    paginas, motivo = consultar_processo(
        lambda i: baixar_pauta(request_fn, i, sleep_time=sleep_time), id_sessao, tribunal="STM", logger=logger
    )
    # A pauta vazia leva o motivo interno, como a resposta vazia das movimentações: a retomada a pede de novo.
    return ConsultaDePauta(id_sessao, paginas, MOTIVO_RESPOSTA_VAZIA if paginas == [] else motivo)


def _tabela_do_item(_id_sessao: object, consulta: ConsultaDePauta) -> pd.DataFrame:
    return pautas_parse_manager([consulta])


def pautas_download_manager(
    ids: Sequence[Any],
    *,
    request_fn: Callable[..., Any],
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    metodo: str = "STMScraper.pautas",
) -> list[ConsultaDePauta]:
    """A pauta de cada sessão, na ordem de ``ids``.

    A falha de uma sessão vai para o ``motivo`` da consulta dela, sem parar o
    lote, e as falhas saem num ``UserWarning`` ao fim. A pauta vazia sai em
    outro aviso: na coleta de 05/12/2026, todas as 304 sessões tinham
    processo pautado, e o eproc responde do mesmo jeito (``recordsTotal`` 0)
    ao id que não conhece.

    Com ``retomada`` (unidade ``item``), a pauta de cada sessão vai para a
    pasta como a sua tabela, e o retorno traz só as consultas desta sessão.
    A pauta vazia fica no índice com o motivo interno
    :data:`~juscraper.courts.stm.movimentacoes_parse.MOTIVO_RESPOSTA_VAZIA`:
    uma nova chamada com a mesma pasta a pede outra vez, porque a sessão
    marcada pode ganhar processos depois.
    """
    consultas = consultar_em_lote(
        tqdm(ids, desc="STM pautas"),
        lambda id_sessao: _consultar_pauta(request_fn, id_sessao, sleep_time),
        lambda motivo: ConsultaDePauta(None, None, motivo),
        sleep_time=sleep_time,
        retomada=retomada,
        tabela_do_item=_tabela_do_item if retomada is not None else None,
    )
    if retomada is None:
        # A sessão que o lote encerrado não pediu sai com o id da entrada, e não com ``None``.
        consultas = [c._replace(id_sessao=i) for c, i in zip(consultas, ids, strict=True)]
    falhas = [f"sessão {c.id_sessao}: {c.motivo}" for c in consultas if c.motivo and c.paginas != []]
    avisar_falhas(falhas, metodo, "consulta(s) de pauta", "Essas sessões saem numa linha com o motivo_falha.")
    vazias = [str(c.id_sessao) for c in consultas if c.paginas == []]
    if vazias:
        avisar(
            f"{metodo}: o eproc não trouxe processo pautado em {len(vazias)} sessão(ões) "
            f"({', '.join(exemplos_do_aviso(vazias))}). Ele responde igual à sessão sem pauta "
            "e ao id que não conhece; confira os ids na coluna id_sessao de listar_sessoes()."
        )
    return consultas
