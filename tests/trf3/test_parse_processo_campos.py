"""Campos do registro do ``cpopg_parse`` do TRF3 lidos dos envelopes reais."""

from __future__ import annotations

from typing import Any

import pandas as pd

import juscraper as jus
from tests.trf3._api import bruto_do_cenario, envelope_paginado, itens_do_cenario, numero_do_cenario


def _registro(cenario: str, bruto: dict[str, Any] | None = None) -> pd.Series:
    """A linha que o ``cpopg_parse`` público devolve para o bruto do cenário."""
    bruto = bruto_do_cenario(cenario) if bruto is None else bruto
    return jus.scraper("trf3").cpopg_parse([bruto], [numero_do_cenario("cpopg", cenario)]).iloc[0]


def test_assunto_com_mais_de_um_assunto_fica_um_por_linha() -> None:
    """Processo com dois assuntos: um por linha, sem o espaço que a API deixa antes da quebra."""
    registro = _registro("erro_recurso")

    assert registro["assunto"] == (
        "DIREITO ADMINISTRATIVO E OUTRAS MATÉRIAS DE DIREITO PÚBLICO (9985) - Atos Administrativos (9997) - "
        "Inquérito / Processo / Recurso Administrativo (10009)\n"
        "DIREITO ADMINISTRATIVO E OUTRAS MATÉRIAS DE DIREITO PÚBLICO (9985) - Dívida Ativa não-tributária "
        "(10394) - Cadastro de Indadimplentes - CADIN (14913)"
    )


def test_descricao_da_movimentacao_vem_do_movimento() -> None:
    """``descricao`` de cada movimentação é o texto do ``movimento``, em todas as páginas e na ordem da API."""
    registro = _registro("paginado")

    itens = itens_do_cenario("cpopg", "paginado", "movimentacoes")
    assert len(registro["movimentacoes"]) == 70
    assert [m["descricao"] for m in registro["movimentacoes"]] == [i["movimento"] for i in itens]
    assert registro["movimentacoes"][0]["descricao"] == "Juntada de Petição de recurso inominado"


def test_documento_sem_data_na_descricao_sai_com_data_none() -> None:
    """Descrição sem o prefixo ``dd/mm/aaaa hh:mm:ss -`` fica inteira, e ``data`` sai ``None``, não ``""``."""
    itens = itens_do_cenario("cpopg", "paginado", "documentos")
    assert itens[0]["descricao"] == "22/09/2026 13:33:36 - SENTENÇA (SENTENÇA)"
    itens[0] = {**itens[0], "descricao": "SENTENÇA (SENTENÇA)"}
    bruto = bruto_do_cenario("paginado")
    bruto["documentos"] = envelope_paginado(itens)

    documentos = _registro("paginado", bruto)["documentos"]

    assert documentos[0]["data"] is None
    assert documentos[0]["descricao"] == "SENTENÇA (SENTENÇA)"
    assert documentos[1]["data"] is not None
