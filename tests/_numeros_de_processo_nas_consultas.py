"""O que outros testes usam de ``test_numeros_de_processo_nas_consultas.py``, fora dele para não os acoplar."""

from __future__ import annotations

#: ``(sigla, método, coluna do número na tabela)`` das consultas com uma linha por número.
CONSULTAS = [
    ("trf1", "cpopg", "id_cnj"),
    ("trf1", "cposg", "id_cnj"),
    ("trf3", "cpopg", "id_cnj"),
    ("trf3", "cposg", "id_cnj"),
    ("trf5", "cpopg", "id_cnj"),
    ("tjpe", "cpopg", "id_cnj"),
    ("trf6", "cpopg", "id_cnj"),
    ("pdpj", "cpopg", "processo"),
    ("pdpj", "existe", "processo"),
    ("pdpj", "documentos", "processo"),
    ("pdpj", "movimentos", "processo"),
    ("pdpj", "partes", "processo"),
]
