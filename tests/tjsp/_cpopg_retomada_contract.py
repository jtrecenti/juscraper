"""O que outros testes usam de ``test_cpopg_retomada_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from tests._amostras_de_falha import levantar
from tests._esaj._cpopg import TABELAS
from tests._helpers import LoteRetomavel, chamadas_para, load_sample_bytes, params_enviados
from tests.tjsp._cpopg_contract import CNJ, CNJ_INCIDENTE, CNJ_INEXISTENTE, ESAJ, _registrar_busca_por_cnj
from tests.tjsp._cpopg_documentos_contract import _registrar_processo
from tests.tjsp._pasta_do_composto import pastas_da_chamada

INVALIDO = "123"

IDS = [CNJ_INEXISTENTE, INVALIDO, CNJ, CNJ_INCIDENTE]

# As linhas de cada tabela, por processo de IDS: o processo lido tem as dele; o que falhou, só a de basicos.
MOTIVOS = ["nao_encontrado", "entrada_invalida", None, None]


def _registrar(cnj: str, falha: BaseException | None = None) -> None:
    if falha is not None:
        responses.add_callback(
            responses.GET,
            f"{ESAJ}/cpopg/search.do",
            callback=levantar(falha),
            match=[query_param_matcher({"dadosConsulta.valorConsultaNuUnificado": cnj}, strict_match=False)],
        )
    elif cnj == CNJ_INEXISTENTE:
        _registrar_busca_por_cnj(
            cnj,
            body=load_sample_bytes("tjsp", "cpopg/search_sem_informacoes.html"),
            content_type="text/html;charset=UTF-8",
        )
    elif cnj == CNJ_INCIDENTE:
        _registrar_processo()
    else:
        _registrar_busca_por_cnj(
            cnj,
            body=load_sample_bytes("tjsp", "cpopg/search.html"),
            content_type="text/html; charset=utf-8",
        )


def _consultados() -> list[str]:
    """Os CNJs pedidos à busca, na ordem."""
    return [
        str(params_enviados(pedido)["dadosConsulta.valorConsultaNuUnificado"]) for pedido in chamadas_para("search.do")
    ]


def _sem_caminhos(tabelas: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """As tabelas sem ``file_path`` (a pasta temporária de cada chamada), em ordem estável."""
    return {
        nome: tabela.drop(columns="file_path").sort_values(
            [c for c in ("id_processo", "data", "movimento", "nome", "tipo") if c in tabela.columns],
            ignore_index=True,
            key=lambda coluna: coluna.astype(str),
        )
        for nome, tabela in tabelas.items()
    }


def lote_retomavel(tmp_path: Path, _mocker) -> LoteRetomavel:
    """O ``cpopg`` no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``)."""
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "download"), sleep_time=0)

    def conferir(tabelas: dict[str, pd.DataFrame]) -> None:
        assert list(tabelas) == TABELAS
        assert tabelas["basicos"]["motivo_falha"].tolist() == MOTIVOS
        assert len(tabelas["partes"]) > 0
        assert pastas_da_chamada(tmp_path / "download", "cpopg") == []
        assert not list(tmp_path.rglob("falhas_download.json"))  # o motivo fica no banco da pasta

    return LoteRetomavel(
        IDS,
        _registrar,
        _consultados,
        consultar=lambda ids, pasta: tjsp.cpopg(ids, retomada=pasta),
        baixar=lambda ids, pasta: tjsp.cpopg_download(ids, retomada=pasta),
        ler=tjsp.cpopg_parse,
        aviso="nao_encontrado",
        normalizar=_sem_caminhos,
        conferir=conferir,
        chave="id_processo",
        tabela=lambda tabelas: tabelas["basicos"],
    )
