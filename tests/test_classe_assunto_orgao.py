"""Classe, assunto e órgão julgador nos nomes das buscas dos tribunais (#12).

Quem junta tabelas de tribunais e agregadores compara a classe, o assunto e o
órgão julgador sem renomear colunas. Aqui, os samples de todo endpoint de
:data:`~tests.schemas._output_columns.LEITURAS` passam pelo parser público, e a
tabela que traz a informação com outro nome (:data:`SINONIMOS`) tem de trazer
também a coluna canônica. Onde a fonte dá só um texto que não se separa sem
adivinhar (o ``classe_assunto`` do eSAJ em que a lista de classes não resolve), a coluna
canônica existe e fica vazia na linha.
"""
from __future__ import annotations

import pandas as pd
import pytest

from tests.schemas._output_columns import LEITURAS, resultados_lidos, tabelas_do_resultado

#: Coluna com outro nome -> a coluna canônica que tem de vir junto. Estas ficam de propósito: o campo
#: bruto da fonte (``orgaoJulgador`` do Falcão), o texto inteiro (``classe_assunto`` do eSAJ) e ``vara``,
#: nome do filtro de vara no Input, que por isso não entra em ``DEPRECATED_SYNONYMS``. Os nomes que não
#: podem voltar (``serventia``, ``nomeOrgao``, ``nomeClasse``) estão em ``DEPRECATED_SYNONYMS``
#: (``tests/schemas/_canonical_types.py``), conferido nas colunas entregues por ``test_output_columns``.
SINONIMOS: dict[str, str] = {
    "vara": "orgao_julgador",
    "orgaoJulgador": "orgao_julgador",
    "classe_assunto": "classe",
}

CASOS = [
    pytest.param(tribunal, endpoint, id=f"{tribunal}.{endpoint}")
    for tribunal, endpoint in sorted(LEITURAS)
]


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_quem_traz_o_sinonimo_traz_a_coluna_canonica(tribunal, endpoint):
    faltando = sorted(
        {
            (arquivo, sinonimo, canonica)
            for arquivo, resultado in resultados_lidos(tribunal, endpoint).items()
            for tabela in tabelas_do_resultado(resultado).values()
            for sinonimo, canonica in SINONIMOS.items()
            if sinonimo in tabela.columns and canonica not in tabela.columns
        }
    )
    assert not faltando, f"{tribunal}.{endpoint}: coluna sem a canônica ao lado, como {faltando[:3]}"


@pytest.mark.parametrize("tribunal", ["tjac", "tjal", "tjam", "tjce", "tjms", "tjsp"])
def test_classe_assunto_do_esaj_se_separa_em_toda_linha(tribunal):
    """``classe`` e ``assunto`` reconstroem o texto, e a classe não leva pedaço do assunto (#1466)."""
    tabela = pd.concat(
        [
            tabela
            for resultado in resultados_lidos(tribunal, "cjsg").values()
            for tabela in tabelas_do_resultado(resultado).values()
        ],
        ignore_index=True,
    )
    com_texto = tabela[tabela["classe_assunto"].notna()]

    assert (com_texto["classe"] + " / " + com_texto["assunto"]).tolist() == com_texto["classe_assunto"].tolist()
    # Nenhum sample traz classe com barra; as que existem estão em ``tests/_esaj/test_classes.py``.
    assert not com_texto["classe"].str.contains(" / ").any()
    assert com_texto["classe_assunto"].str.count(" / ").max() > 1
