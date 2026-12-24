"""O formato comum de ``jus.cpopg`` e ``jus.cposg`` sobre as saídas reais, lidas dos samples de cada raspador.

Cada classe declara em ``PADRAO_DA_CONSULTA`` a função que leva a saída do método ao formato comum
(:mod:`juscraper.utils.consulta_padrao`); aqui ela roda sobre o que o parser do endpoint lê de cada sample.
O roteamento entre tribunais, com raspadores falsos, fica em ``tests/test_processos_varios_tribunais.py``.
"""
from __future__ import annotations

import pandas as pd
import pytest

from juscraper.common.cnj import CNJ_FORMATADO_RE
from juscraper.utils.consulta_padrao import (
    COLUNAS_DAS_TABELAS,
    participante_do_pje,
)
from tests._helpers import classe_da_sigla
from tests.schemas._output_columns import LEITURAS, resultados_lidos

CONSULTAS = [
    pytest.param(sigla, metodo, id=f"{sigla}.{metodo}")
    for sigla, metodo in LEITURAS
    if metodo in {"cpopg", "cposg"} and sigla not in {"jusbr", "pdpj"}
]


def _padronizadas(sigla: str, metodo: str) -> dict[str, dict[str, pd.DataFrame]]:
    padronizar = getattr(classe_da_sigla(sigla), "PADRAO_DA_CONSULTA", {})[metodo]
    return {arquivo: padronizar(saida) for arquivo, saida in resultados_lidos(sigla, metodo).items()}


@pytest.mark.parametrize(("sigla", "metodo"), CONSULTAS)
def test_tabelas_comuns_com_as_colunas_da_frente(sigla, metodo):
    for arquivo, tabelas in _padronizadas(sigla, metodo).items():
        assert list(tabelas)[:3] == list(COLUNAS_DAS_TABELAS), arquivo
        for nome, tabela in tabelas.items():
            assert list(tabela.columns[:2]) == ["id_cnj", "processo"], (arquivo, nome)
            assert "file_path" not in tabela, (arquivo, nome)
        # As listas que viraram tabela saem de ``processos``.
        processos = tabelas["processos"]
        assert not {"partes", "polo_ativo", "polo_passivo", "movimentacoes", "documentos"} & set(processos), arquivo
        assert processos["id_cnj"].map(lambda n: n is None or bool(CNJ_FORMATADO_RE.fullmatch(n))).all(), arquivo


# As partes do TJMG vêm de outra página, que a leitura dos samples não junta: ver o teste do TJMG abaixo.
@pytest.mark.parametrize(("sigla", "metodo"), [c for c in CONSULTAS if c.id != "tjmg.cposg"])
def test_partes_com_advogados_em_nome_e_oab(sigla, metodo):
    partes = pd.concat([t["partes"] for t in _padronizadas(sigla, metodo).values()], ignore_index=True)
    assert not partes.empty
    assert {"polo", "tipo", "nome", "advogados"} <= set(partes)
    assert partes["nome"].notna().all()
    for advogados in partes["advogados"]:
        assert isinstance(advogados, list)
        assert all(set(advogado) == {"nome", "oab"} for advogado in advogados)


@pytest.mark.parametrize(("sigla", "metodo"), [c for c in CONSULTAS if c.id != "tjmg.cposg"])
def test_movimentacoes_com_o_andamento_em_movimento(sigla, metodo):
    movimentacoes = pd.concat([t["movimentacoes"] for t in _padronizadas(sigla, metodo).values()], ignore_index=True)
    assert not movimentacoes.empty
    assert "descricao" not in movimentacoes
    assert movimentacoes["movimento"].notna().any()
    assert movimentacoes["data"].notna().any()


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        (
            "Parte Ficticia 1 - CPF: 000.000.000-00 (RECLAMADO)",
            {"nome": "Parte Ficticia 1", "oab": None, "documento": "000.000.000-00", "tipo": "RECLAMADO",
             "procuradoria": None},
        ),
        (
            "Advogado Ficticio 1 - OAB AL00000 - CPF: 000.000.000-00 (ADVOGADO)",
            {"nome": "Advogado Ficticio 1", "oab": "AL00000", "documento": "000.000.000-00", "tipo": "ADVOGADO",
             "procuradoria": None},
        ),
        (
            "PANIFICADORA OLIVEIRA LTDA - ME - CNPJ: 10.249.263/0001-92 (EXECUTADO(A))",
            {"nome": "PANIFICADORA OLIVEIRA LTDA - ME", "oab": None, "documento": "10.249.263/0001-92",
             "tipo": "EXECUTADO(A)", "procuradoria": None},
        ),
        (
            "AGENCIA NACIONAL DO PETROLEO - CNPJ: 02.313.673/0001-27 (EXEQUENTE) Procuradoria Geral Federal (PGF/AGU)",
            {"nome": "AGENCIA NACIONAL DO PETROLEO", "oab": None, "documento": "02.313.673/0001-27",
             "tipo": "EXEQUENTE", "procuradoria": "Procuradoria Geral Federal (PGF/AGU)"},
        ),
        (
            "CONSELHO REGIONAL DE ODONTOLOGIA (RECLAMANTE)",
            {"nome": "CONSELHO REGIONAL DE ODONTOLOGIA", "oab": None, "documento": None, "tipo": "RECLAMANTE",
             "procuradoria": None},
        ),
        (
            "MINISTERIO PUBLICO FEDERAL - CNPJ: 26.9XX.XXX/XXXX-XX (FISCAL DA LEI)",
            {"nome": "MINISTERIO PUBLICO FEDERAL", "oab": None, "documento": "26.9XX.XXX/XXXX-XX",
             "tipo": "FISCAL DA LEI", "procuradoria": None},
        ),
        ("Texto fora do formato", {"nome": "Texto fora do formato", "oab": None, "documento": None, "tipo": None,
                                   "procuradoria": None}),
    ],
)
def test_participante_do_pje(texto, esperado):
    assert participante_do_pje(texto) == esperado


def test_advogado_do_pje_entra_na_parte_que_ele_segue():
    partes = pd.concat(
        [t["partes"] for t in _padronizadas("trf5", "cpopg").values()], ignore_index=True
    )
    conselho = partes[partes["nome"] == "CONSELHO REGIONAL DE ODONTOLOGIA"].iloc[0]
    assert conselho["polo"] == "ativo"
    assert conselho["tipo"] == "RECLAMANTE"
    assert conselho["advogados"] == [{"nome": "Advogado Ficticio 1", "oab": "AL00000"}]
    assert not partes["tipo"].str.upper().str.startswith("ADVOGAD").any()


def test_partes_do_eproc_do_trf6_com_documento_e_advogados():
    partes = pd.concat([t["partes"] for t in _padronizadas("trf6", "cpopg").values()], ignore_index=True)
    parte = partes[partes["nome"] == "Parte Ficticia 1"].iloc[0]
    assert parte["polo"] == "ativo"
    assert parte["documento"] == "000.**********"
    assert parte["advogados"] == [{"nome": "Advogado Ficticio 1", "oab": "MG000000"}]
    assert set(partes["polo"]) <= {"ativo", "passivo", "mpf", "perito"}


def test_assunto_principal_do_trf6():
    tabelas = next(iter(_padronizadas("trf6", "cpopg").values()))
    assert tabelas["processos"]["assunto"].notna().any()
    assert {"codigo", "descricao", "principal"} <= set(tabelas["assuntos"])


def test_cposg_do_tjsp_com_os_nomes_do_cpopg_do_esaj():
    tabelas = pd.concat(
        [t["processos"] for t in _padronizadas("tjsp", "cposg").values()], ignore_index=True
    )
    assert {"situacao", "valor_acao"} <= set(tabelas)
    assert not {"status", "valor_da_acao", "id_original"} & set(tabelas)
    partes = pd.concat([t["partes"] for t in _padronizadas("tjsp", "cposg").values()], ignore_index=True)
    apelante = partes[partes["nome"] == "Fulano de Tal Apelante"].iloc[0]
    assert apelante["advogados"] == [{"nome": "Advogado Ficticio Um", "oab": None}]
    assert "Advogado Ficticio Um" not in set(partes["nome"])


def test_cposg_do_tjmg_uma_linha_por_recurso_com_o_numero_pedido():
    processos = pd.concat([t["processos"] for t in _padronizadas("tjmg", "cposg").values()], ignore_index=True)
    assert "partes" not in processos
    lidos = processos[processos["motivo_falha"].isna()]
    assert lidos["processo_interno"].notna().all()
    # O número pedido (id_cnj) não é o do recurso (processo).
    assert (lidos["id_cnj"] != lidos["processo"]).all()


def test_partes_do_tjmg_com_os_advogados_em_nome_e_oab():
    padronizar = getattr(classe_da_sigla("tjmg"), "PADRAO_DA_CONSULTA", {})["cposg"]
    saida = pd.DataFrame(
        {
            "id_cnj": ["50003445720258130461", "50003445720258130461"],
            "processo": ["1000000-00.2025.8.13.0000", "1000001-00.2025.8.13.0000"],
            "partes": [
                [{"tipo": "Apelante", "nome": "Fulano", "baixa": None,
                  "advogados": [{"oab": "MG 1234", "nome": "Advogada Um"}, {"oab": None, "nome": "Advogado Dois"}]}],
                None,  # a página de partes falhou
            ],
        }
    )

    tabelas = padronizar(saida)

    assert tabelas["processos"]["id_cnj"].tolist() == ["5000344-57.2025.8.13.0461"] * 2
    partes = tabelas["partes"]
    assert partes[["processo", "tipo", "nome"]].to_dict("records") == [
        {"processo": "1000000-00.2025.8.13.0000", "tipo": "Apelante", "nome": "Fulano"}
    ]
    assert partes["advogados"].tolist() == [
        [{"nome": "Advogada Um", "oab": "MG 1234"}, {"nome": "Advogado Dois", "oab": None}]
    ]
