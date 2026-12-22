"""O que outros testes usam de ``test_cposg_retomada_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from tests._amostras_de_falha import levantar
from tests._helpers import LoteRetomavel, chamadas_para, params_enviados
from tests.tjsp._cposg_contract import (
    CNJ,
    CNJ_SEM_INFORMACOES,
    CPOSG_COLUNAS_ORDENADAS,
    ESAJ,
    _registrar_busca,
    _registrar_busca_sem_informacoes,
    _registrar_movimentacoes,
)
from tests.tjsp._pasta_do_composto import pastas_da_chamada

INVALIDO = "123"

IDS = [CNJ_SEM_INFORMACOES, INVALIDO, CNJ]

MOTIVOS = ["nao_encontrado", "entrada_invalida", None]


def _registrar(cnj: str, falha: BaseException | None = None) -> None:
    # A página inicial vem antes de cada busca, também da que falha.
    responses.add(responses.GET, f"{ESAJ}/cposg/open.do", body="", status=200)
    if falha is not None:
        responses.add_callback(
            responses.GET,
            f"{ESAJ}/cposg/search.do",
            callback=levantar(falha),
            match=[query_param_matcher({"dePesquisaNuUnificado": cnj}, strict_match=False)],
        )
    elif cnj == CNJ_SEM_INFORMACOES:
        _registrar_busca_sem_informacoes()
    elif cnj == CNJ:  # o número inválido não é pedido
        _registrar_busca()
        _registrar_movimentacoes()


def _consultados() -> list[str]:
    """Os CNJs pedidos à busca, na ordem."""
    return [str(params_enviados(pedido)["dePesquisaNuUnificado"]) for pedido in chamadas_para("search.do")]


def _na_ordem_de_ids(linhas: pd.DataFrame) -> pd.DataFrame:
    """As linhas na ordem de ``IDS``: a coleta sem pasta as devolve em outra."""
    ordem = {numero: posicao for posicao, numero in enumerate(IDS)}
    return linhas.sort_values("processo", key=lambda coluna: coluna.map(ordem), ignore_index=True)


def lote_retomavel(tmp_path: Path, _mocker) -> LoteRetomavel:
    """O ``cposg`` no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``)."""
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "download"), sleep_time=0)

    def conferir(lida: pd.DataFrame) -> None:
        assert list(lida.columns) == CPOSG_COLUNAS_ORDENADAS
        assert lida["motivo_falha"].tolist() == MOTIVOS
        assert lida["classe"].tolist() == [None, None, "Apelação Cível"]
        assert len(lida["movimentacoes"][2]) == 24
        assert pastas_da_chamada(tmp_path / "download", "cposg") == []

    return LoteRetomavel(
        IDS,
        _registrar,
        _consultados,
        consultar=lambda ids, pasta: tjsp.cposg(ids, retomada=pasta),
        baixar=lambda ids, pasta: tjsp.cposg_download(ids, retomada=pasta),
        ler=tjsp.cposg_parse,
        aviso="nao_encontrado",
        normalizar=_na_ordem_de_ids,
        conferir=conferir,
        chave="processo",
    )
