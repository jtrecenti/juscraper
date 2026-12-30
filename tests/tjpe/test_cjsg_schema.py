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
        {"numero_processo": "0000051-51.2015.8.17.1290"},
        {"data_julgamento_inicio": "01/01/2025"},
        {"data_julgamento_fim": "31/01/2025"},
    ],
    ids=lambda criterio: next(iter(criterio)),
)
def test_tjpe_aceita_cada_criterio_sozinho(criterio):
    """Cada critério sozinho basta ao schema; os valores de ``relator``, ``classe`` e ``assunto`` o download confere.

    Uma data só basta ao schema: o pipeline completa a outra antes da requisição.
    """
    InputCJSGTJPE(**{"pesquisa": "", **criterio})


@pytest.mark.parametrize(
    "kwargs",
    [{}, {"pesquisa": "   "}, {"tipo_decisao": "todos"}, {"meio_tramitacao": "ELETRONICO"}],
    ids=["nada", "espacos", "tipo", "meio_tramitacao"],
)
def test_tjpe_recusa_a_busca_sem_criterio(kwargs):
    """Sem termo nem filtro, ou só com o tipo ou o meio, a busca traz o acervo inteiro (a contagem para no teto)."""
    with pytest.raises(ValidationError, match="TJPE cjsg: informe ao menos um de"):
        InputCJSGTJPE(**{"pesquisa": "", **kwargs})


def test_tjpe_pesquisa_de_100_caracteres_passa_e_de_101_nao():
    """A API responde HTTP 500 à pesquisa de 101 caracteres (18/12/2026)."""
    InputCJSGTJPE(pesquisa="a" * 100)
    InputCJSGTJPE(pesquisa=f" {'a' * 100} ")  # os espaços das pontas não vão à API
    with pytest.raises(ValidationError, match="até 100 caracteres"):
        InputCJSGTJPE(pesquisa="a" * 101)


def test_tjpe_meio_em_branco_e_os_dois_meios():
    assert InputCJSGTJPE.model_validate({"pesquisa": "dano", "meio_tramitacao": "  "}).meio_tramitacao is None
