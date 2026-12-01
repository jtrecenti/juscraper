"""Regras do schema ``InputCJSGTJPE`` que valem so para o TJPE."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.courts.tjpe.schemas import InputCJSGTJPE


@pytest.mark.parametrize(
    "criterio",
    [
        {"pesquisa": "dano moral"},
        {"classe": "198"},
        {"relator": "Fulano"},
        {"assunto": "10433"},
        {"meio_tramitacao": "Eletrônico"},
        {"data_julgamento_inicio": "01/01/2025"},
        {"data_julgamento_fim": "31/01/2025"},
    ],
    ids=lambda criterio: next(iter(criterio)),
)
def test_tjpe_aceita_cada_criterio_sozinho(criterio):
    """Só com ``classe="198"`` o portal trouxe acórdãos (01/12/2026); os demais contam sem medição contrária."""
    InputCJSGTJPE(**{"pesquisa": "", **criterio})


@pytest.mark.parametrize(
    "kwargs", [{}, {"pesquisa": "   "}, {"tipo_decisao": "todos"}], ids=["nada", "espacos", "tipo"]
)
def test_tjpe_recusa_a_busca_sem_criterio(kwargs):
    """Sem termo nem filtro, o portal responde "Nenhum documento encontrado" (30/11 e 01/12/2026)."""
    with pytest.raises(ValidationError, match="TJPE cjsg: informe ao menos um de"):
        InputCJSGTJPE(**{"pesquisa": "", **kwargs})
