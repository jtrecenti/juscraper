"""Regras entre campos do schema ``InputListarDecisoesFalcao``.

A recusa pelo método público, sem rede, fica em ``test_falcao_contract.py`` e
``test_falcao_checkpoint_contract.py``.
"""
from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from juscraper.aggregators.falcao.download import ler_listas
from juscraper.aggregators.falcao.schemas import InputListarDecisoesFalcao
from tests._helpers import load_sample_bytes


def test_retomada_e_campo_do_schema(tmp_path):
    assert InputListarDecisoesFalcao(pesquisa="dano moral", retomada=tmp_path).retomada == tmp_path


@pytest.mark.parametrize("antigo", ["checkpoint_dir", "resume"])
def test_nomes_antigos_nao_sao_campos_do_schema(antigo):
    """O client os resolve antes do schema (``resolver_checkpoint_deprecado``)."""
    with pytest.raises(ValidationError, match=antigo):
        InputListarDecisoesFalcao.model_validate({"pesquisa": "dano moral", antigo: True})


def test_fim_sozinho_antes_do_piso_e_recusado():
    with pytest.raises(ValidationError, match=r"'data_juntada_fim' \(1899-12-31\) é anterior a 1900-01-01"):
        InputListarDecisoesFalcao(pesquisa="dano moral", data_juntada_fim="1899-12-31")


@pytest.mark.parametrize(
    "datas",
    [
        {"data_juntada_fim": "1900-01-01"},
        {"data_juntada_inicio": "1850-01-01", "data_juntada_fim": "1899-12-31"},
    ],
    ids=["fim-no-piso", "fim-antigo-com-inicio"],
)
def test_fim_no_piso_ou_com_inicio_passa(datas):
    InputListarDecisoesFalcao(pesquisa="dano moral", **datas)


_FILTROS_CSV = ["tribunais", "relator", "orgao_julgador", "classe", "fase_processual", "prioridade"]


@pytest.mark.parametrize("campo", _FILTROS_CSV)
@pytest.mark.parametrize("valor", [["", "TRT1"], ["TRT1", " "], ["TRT1", None], ",TRT1", "TRT1,,TRT2", ["TRT1,"]])
def test_filtro_csv_recusa_valor_vazio(campo, valor):
    """Antes, ``tribunais=["", "TRT1"]`` ia ao backend como ``",TRT1"``."""
    with pytest.raises(ValidationError, match=f"{campo} não aceita (item|valor) vazio"):
        InputListarDecisoesFalcao(pesquisa="x", **{campo: valor})


@pytest.mark.parametrize("campo", _FILTROS_CSV)
@pytest.mark.parametrize("valor", ["", " ", []])
def test_filtro_csv_em_branco_e_sem_filtro(campo, valor):
    assert getattr(InputListarDecisoesFalcao(pesquisa="x", **{campo: valor}), campo) is None


@pytest.mark.parametrize(
    ("digitado", "esperado"),
    [
        ("trt1", "TRT1"),
        (["trt1", "TST"], ["TRT1", "TST"]),
        # O que já está na grafia do site fica como veio: é a identidade das pastas de ``retomada`` já gravadas.
        ("TRT2, TRT1", "TRT2, TRT1"),
        (["TST"], ["TST"]),
    ],
)
def test_tribunais_na_grafia_do_site(digitado, esperado):
    assert InputListarDecisoesFalcao(pesquisa="x", tribunais=digitado).tribunais == esperado


def test_tribunal_e_fase_que_nao_existem_sao_recusados():
    with pytest.raises(ValidationError, match="tribunais 'TRT99' não está entre as siglas do site"):
        InputListarDecisoesFalcao(pesquisa="x", tribunais="TRT99")
    with pytest.raises(ValidationError, match="fase_processual 'Recursal' não está entre as fases do site"):
        InputListarDecisoesFalcao(pesquisa="x", colecao="sentencas", fase_processual="Recursal")


@pytest.mark.parametrize(
    ("colecao", "filtros"),
    [
        ("acordaos", {"fase_processual": "CO"}),
        ("precedentes", {"classe": "ROT"}),
        ("precedentes", {"prioridade": "Idoso"}),
        ("sentencas", {"tem_ementa": True}),
        ("recursorevista", {"somente_ementa": True}),
    ],
)
def test_filtro_que_a_colecao_ignora_e_recusado(colecao, filtros):
    """O backend devolvia a busca inteira, como se o filtro valesse (26/12/2026)."""
    with pytest.raises(ValidationError, match=f"não vale em colecao='{colecao}'"):
        InputListarDecisoesFalcao(pesquisa="x", colecao=colecao, **filtros)


def test_sem_ementa_passa_onde_nao_ha_ementa():
    InputListarDecisoesFalcao(pesquisa="x", colecao="sentencas", tem_ementa=False, somente_ementa=False)


def test_lista_que_nao_soma_a_colecao_nao_e_completa():
    """Em ``decisoesmonocraticas``, as listas não têm os nomes do TST: as contagens somam 5 dos 9 milhões."""
    def _dados(total):
        listas = {"colecao": [("acordaos", total)], "ds_classe_judicial_sigla": [("ROT", 2), ("AP", 1)]}
        return {"filtrosDisponiveis": [
            {"nomeDoFiltro": nome, "valoresFiltro": [{"valor": v, "quantidade": q} for v, q in itens]}
            for nome, itens in listas.items()
        ]}

    assert ler_listas(_dados(3), "acordaos")["classe"].completa
    assert not ler_listas(_dados(4), "acordaos")["classe"].completa
    assert not ler_listas(_dados(0), "acordaos")["classe"].completa


@pytest.mark.parametrize(
    ("digitado", "grafias"),
    [
        ("5ª Turma", ["5ª Turma", "05ª Turma"]),
        ("5ª turma", ["5ª Turma", "05ª Turma"]),
        ("05ª Turma", ["05ª Turma"]),
        # A caixa do TRT18, que é o nome exato de uma opção.
        ("1ª TURMA", ["1ª TURMA", "01ª Turma"]),
        ("10ª Turma", ["10ª Turma"]),
    ],
)
def test_turma_numerada_leva_a_grafia_com_zero_do_trt3(digitado, grafias):
    """``tribunais="TRT3"`` com ``"5ª Turma"`` dava zero: só o TRT3 escreve ``"05ª Turma"`` (26/12/2026)."""
    dados = json.loads(load_sample_bytes("falcao", "pesquisa/opcoes_acordaos.json"))
    orgaos = ler_listas(dados, "acordaos")["orgao_julgador"]
    assert orgaos.completa
    assert orgaos.grafias(digitado) == grafias
