"""``tabela_resultados``: o resultado do julgamento de cada registro, pelos movimentos (#1572)."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

import juscraper as jus
from juscraper.aggregators.datajud.movimentos import MOVIMENTOS_DE_JULGAMENTO
from juscraper.aggregators.datajud.parse import tabela_vazia
from juscraper.aggregators.datajud.resultados import RESULTADOS, SEM_RESULTADO_PROPRIO, resultado_do_movimento
from juscraper.aggregators.datajud.tabelas import COLUNAS_RESULTADOS


def _resultados(*registros: list[tuple[str, int]]) -> pd.DataFrame:
    """A tabela de um registro por lista de ``(dia, código)``."""
    processos = pd.DataFrame([
        {
            "id": f"r{n}", "tribunal": "TJES", "grau": "G1", "processo": f"p{n}",
            "movimentos": [{"codigo": codigo, "dataHora": f"{dia}T10:00:00.000Z"} for dia, codigo in registro],
        }
        for n, registro in enumerate(registros)
    ])
    return jus.scraper("datajud").tabela_resultados(processos)


@pytest.mark.parametrize(("codigo", "resultado"), [
    (219, "procedente"),
    (221, "procedente_em_parte"),
    (220, "improcedente"),
    (466, "acordo"),
    (463, "sem_resolucao_do_merito"),  # Desistência, abaixo de Extinção
    (473, "sem_resolucao_do_merito"),  # Ausência do Reclamante, abaixo de Arquivamento
    (446, "denegado"),  # Segurança, abaixo de Denegação
    (442, "concedido"),  # Segurança, abaixo de Concessão
    (11878, "extincao_da_punibilidade"),
    (239, "nao_provido"),
    (12440, "nao_provido"),
    (235, "nao_conhecido"),
    (218, "sem_resolucao_do_merito"),
    (11373, None),  # Anulação de sentença/acórdão, abaixo de Sem Resolução de Mérito
    (12617, "renuncia"),  # Renúncia, inativo, abaixo de Extinção
    (202, None),  # Decretação de falência
    (26, None),  # Distribuição, fora do ramo
])
def test_categoria_sai_do_codigo_ou_do_ramo_acima_dele(codigo, resultado):
    assert resultado_do_movimento(codigo) == resultado


def test_vale_o_primeiro_julgamento_e_os_outros_ficam_a_vista():
    tabela = _resultados([("2025-05-01", 196), ("2024-01-01", 26), ("2024-03-01", 219), ("2024-04-01", 200)])
    linha = tabela.iloc[0]
    assert (linha["resultado"], linha["codigo"], linha["data"]) == ("procedente", 219, date(2024, 3, 1))
    assert linha["movimento"] == "Procedência"
    assert linha["demais_resultados"] == (
        "2024-04-01 Não-Acolhimento de Embargos de Declaração (200); "
        "2025-05-01 Extinção da execução ou do cumprimento da sentença (196)"
    )


def test_sem_julgamento_sai_vazio_e_nao_improcedente():
    tabela = _resultados([("2024-01-01", 26)], [])
    assert tabela["processo"].tolist() == ["p0", "p1"]
    assert tabela.drop(columns=["processo", "tribunal", "grau", "id"]).isna().all(axis=None)


@pytest.mark.parametrize("codigo", sorted(SEM_RESULTADO_PROPRIO))
def test_o_que_nao_diz_o_resultado_so_aparece_nos_demais(codigo):
    tabela = _resultados([("2024-01-01", codigo), ("2024-01-02", 220)], [("2024-01-01", codigo)])
    assert tabela["codigo"].tolist() == [220, pd.NA]
    assert tabela.loc[0, "resultado"] == "improcedente"
    assert tabela["demais_resultados"].str.endswith(f"({codigo})").all()


def test_primeiro_julgamento_sem_categoria_nao_cede_o_lugar():
    linha = _resultados([("2018-01-01", 202), ("2024-01-01", 196)]).iloc[0]
    assert (linha["resultado"], linha["codigo"], linha["data"]) == (None, 202, date(2018, 1, 1))
    assert linha["demais_resultados"].startswith("2024-01-01 Extinção da execução")


def test_tabela_vazia_sai_vazia_com_as_colunas():
    tabela = jus.scraper("datajud").tabela_resultados(tabela_vazia())
    assert tabela.empty
    assert tuple(tabela.columns) == COLUNAS_RESULTADOS


def test_cada_codigo_das_categorias_e_do_ramo_julgamento_e_aparece_uma_vez():
    codigos = [codigo for grupo in RESULTADOS.values() for codigo in grupo]
    assert len(codigos) == len(set(codigos))
    assert {*codigos, *SEM_RESULTADO_PROPRIO} <= MOVIMENTOS_DE_JULGAMENTO.keys()
    assert SEM_RESULTADO_PROPRIO.isdisjoint(codigos)
