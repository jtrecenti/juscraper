"""Testes granulares do parser de detalhe da família ``_trf``.

O ramo ``ID: <id> - <data> - <descrição>`` dos documentos só aparece nos
samples de ``tests/_trf/samples/cpopg/`` (PJe JSF capturado antes da troca
do TRF3 para a API). As páginas do TRF1 (JSF capturado antes de o TRF1 trocar
para a API) e do TRF5 listam os documentos sem o prefixo ``ID:``, com a data
no começo da linha, como nas movimentações.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from juscraper.courts._trf.parse import parse_detail
from tests._trf._samples import cpopg_html


def test_documentos_com_prefixo_id_separam_id_data_e_descricao() -> None:
    """Linha ``ID: 578698643 - 2026-04-29 12:37:07.255 - Despacho (Despacho)``.

    O separador entre os campos é ``-``, o mesmo caractere da data ISO; a data
    sai em ``data`` e, com a hora, em ``data_hora``, e só a descrição fica em ``descricao``.
    """
    documentos = parse_detail(cpopg_html("_trf", "detail_normal.html"))["documentos"]

    assert documentos[0] == {
        "id": "578698643",
        "data": date(2026, 4, 29),
        "data_hora": datetime.fromisoformat("2026-04-29T12:37:07.255000"),
        "descricao": "Despacho (Despacho)",
    }
    assert all(doc["id"] and doc["id"].isdigit() for doc in documentos)


def test_documentos_com_prefixo_id_e_milissegundos_curtos() -> None:
    """Na página paginada o PJe corta zeros dos milissegundos (``13:44:34.33``)."""
    documentos = parse_detail(cpopg_html("_trf", "detail_paginated.html"))["documentos"]

    assert documentos
    assert all(isinstance(doc["data_hora"], datetime) for doc in documentos)
    assert not any(re.match(r"\d", doc["descricao"] or "") for doc in documentos)


def test_documentos_sem_prefixo_id_guardam_so_a_descricao() -> None:
    """No layout do TRF1, sem ``ID:``, ``id`` fica ``None`` e a data sai do começo da linha, como nas movimentações."""
    documentos = parse_detail(cpopg_html("trf1", "detail_normal.html"))["documentos"]

    assert documentos
    assert documentos[0] == {
        "id": None,
        "data": date(2025, 10, 9),
        "data_hora": datetime.fromisoformat("2025-10-09T19:34:46"),
        "descricao": "Despacho (Despacho)",
    }
