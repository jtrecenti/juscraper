"""Campos do registro do ``parse_processo`` do TRF3 lidos dos envelopes reais."""

from __future__ import annotations

import json
from typing import Any

from juscraper.courts.trf3.download import RECURSOS_PAGINADOS
from juscraper.courts.trf3.parse import parse_processo
from tests.trf3._api import SAMPLES, carregar, envelope_paginado, itens_do_cenario


def _bruto(cenario: str) -> dict[str, Any]:
    bruto: dict[str, Any] = {
        "busca": carregar("cpopg", f"{cenario}_busca.json")["result"][0],
        "dados": carregar("cpopg", f"{cenario}_dados.json"),
    }
    for recurso in RECURSOS_PAGINADOS:
        arquivos = sorted(
            (SAMPLES / "cpopg").glob(f"{cenario}_{recurso}_page_*.json"),
            key=lambda p: int(p.stem.rsplit("_", 1)[1]),
        )
        bruto[recurso] = [json.loads(a.read_text(encoding="utf-8")) for a in arquivos]
    return bruto


def test_assunto_com_mais_de_um_assunto_fica_um_por_linha() -> None:
    """Processo com dois assuntos: um por linha, sem o espaço que a API deixa antes da quebra."""
    registro = parse_processo(_bruto("erro_recurso"))

    assert registro["assunto"] == (
        "DIREITO ADMINISTRATIVO E OUTRAS MATÉRIAS DE DIREITO PÚBLICO (9985) - Atos Administrativos (9997) - "
        "Inquérito / Processo / Recurso Administrativo (10009)\n"
        "DIREITO ADMINISTRATIVO E OUTRAS MATÉRIAS DE DIREITO PÚBLICO (9985) - Dívida Ativa não-tributária "
        "(10394) - Cadastro de Indadimplentes - CADIN (14913)"
    )


def test_descricao_da_movimentacao_vem_do_movimento() -> None:
    """``descricao`` de cada movimentação é o texto do ``movimento``, em todas as páginas e na ordem da API."""
    registro = parse_processo(_bruto("paginado"))

    itens = [item for n in range(5) for item in carregar("cpopg", f"paginado_movimentacoes_page_{n}.json")["result"]]
    assert len(registro["movimentacoes"]) == 70
    assert [m["descricao"] for m in registro["movimentacoes"]] == [i["movimento"] for i in itens]
    assert registro["movimentacoes"][0]["descricao"] == "Juntada de Petição de recurso inominado"


def test_documento_sem_data_na_descricao_sai_com_data_none() -> None:
    """Descrição sem o prefixo ``dd/mm/aaaa hh:mm:ss -`` fica inteira, e ``data`` sai ``None``, não ``""``."""
    itens = itens_do_cenario("cpopg", "paginado", "documentos")
    assert itens[0]["descricao"] == "22/09/2026 13:33:36 - SENTENÇA (SENTENÇA)"
    itens[0] = {**itens[0], "descricao": "SENTENÇA (SENTENÇA)"}
    bruto = _bruto("paginado")
    bruto["documentos"] = envelope_paginado(itens)

    documentos = parse_processo(bruto)["documentos"]

    assert documentos[0]["data"] is None
    assert documentos[0]["descricao"] == "SENTENÇA (SENTENÇA)"
    assert documentos[1]["data"] is not None
