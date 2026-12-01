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
        {"data_julgamento_inicio": "01/01/2025"},
        {"data_julgamento_fim": "31/01/2025"},
    ],
    ids=lambda criterio: next(iter(criterio)),
)
def test_tjpe_aceita_cada_criterio_sozinho(criterio):
    """Cada critério sozinho trouxe acórdãos no portal (01/12/2026; ``relator`` e ``assunto`` com valores do dropdown).

    Uma data só basta ao schema: o pipeline completa a outra antes da requisição.
    """
    InputCJSGTJPE(**{"pesquisa": "", **criterio})


@pytest.mark.parametrize(
    "kwargs",
    [{}, {"pesquisa": "   "}, {"tipo_decisao": "todos"}, {"meio_tramitacao": "ELETRONICO"}],
    ids=["nada", "espacos", "tipo", "meio_tramitacao"],
)
def test_tjpe_recusa_a_busca_sem_criterio(kwargs):
    """Sem termo nem filtro, ou só com o meio de tramitação, o portal responde "Nenhum documento encontrado".

    Medido em 30/11 e 01/12/2026; o meio de tramitação sozinho, também no navegador.
    """
    with pytest.raises(ValidationError, match="TJPE cjsg: informe ao menos um de"):
        InputCJSGTJPE(**{"pesquisa": "", **kwargs})
