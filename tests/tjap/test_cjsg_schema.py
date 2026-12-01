"""Regras do schema ``InputCJSGTJAP`` que valem so para o TJAP."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.courts.tjap.schemas import InputCJSGTJAP


@pytest.mark.parametrize(
    "criterio",
    [
        {"pesquisa": "dano moral"},
        {"numero_processo": "0001234-56.2020.8.03.0001"},
        {"numero_acordao": "12345"},
        {"numero_ano": "001858/1999"},
        {"relator": "CARMO ANTONIO"},
        {"secretaria": "CÂMARA ÚNICA"},
        {"classe": "APELAÇÃO"},
        {"origem": "MACAPÁ"},
        {"votacao": "Maioria"},
    ],
    ids=lambda criterio: next(iter(criterio)),
)
def test_tjap_aceita_cada_criterio_sozinho(criterio):
    """Cada um, sozinho, passou da checagem de parâmetros do portal (01/12/2026)."""
    InputCJSGTJAP(**{"pesquisa": "", **criterio})


@pytest.mark.parametrize(
    "kwargs",
    [{}, {"pesquisa": "   "}, {"orgao": "tj"}, {"orgao": "recursal"}, {"palavras_exatas": True}, {"votacao": "0"}],
    ids=["nada", "espacos", "orgao-tj", "orgao-recursal", "palavras-exatas", "votacao-todas"],
)
def test_tjap_recusa_a_busca_sem_criterio(kwargs):
    """O portal responde "Parametros insuficientes para a consulta." a cada um destes (01/12/2026)."""
    with pytest.raises(ValidationError, match="Parametros insuficientes para a consulta"):
        InputCJSGTJAP(**{"pesquisa": "", **kwargs})
