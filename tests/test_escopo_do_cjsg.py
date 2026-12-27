"""O escopo padrão de cada ``cjsg`` (``ESCOPO_CJSG``), contra o schema e a docstring (#1463, #1464, #1465).

O escopo é a fonte do aviso de ``jus.cjsg`` e da tabela de ``docs/varios-tribunais.md``. Aqui se confere que ele
supõe os valores padrão que o schema tem, e que a docstring diz, na primeira frase, o que o padrão deixa de fora.
"""
from __future__ import annotations

import inspect
import re
import warnings
from typing import Any

import pandas as pd
import pytest

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.common.exceptions import EscoposDiferentesWarning
from juscraper.schemas.cjsg import EscopoDoCjsg
from tests._helpers import classe_da_sigla, falsificar_metodo, gerador_docs

SIGLAS = sorted(sigla for sigla in _SCRAPERS if callable(getattr(classe_da_sigla(sigla), "cjsg", None)))


def _escopo(sigla: str) -> EscopoDoCjsg:
    escopo = classe_da_sigla(sigla).ESCOPO_CJSG
    assert isinstance(escopo, EscopoDoCjsg)
    return escopo


def _docstring(sigla: str) -> str:
    return inspect.getdoc(classe_da_sigla(sigla).cjsg) or ""


@pytest.mark.parametrize("sigla", SIGLAS)
def test_o_escopo_supoe_o_padrao_do_schema(sigla):
    campos = classe_da_sigla(sigla).INPUT_CJSG.model_fields
    padrao = _escopo(sigla).padrao

    assert {nome: campos[nome].get_default(call_default_factory=True) for nome in padrao} == dict(padrao)


@pytest.mark.parametrize("sigla", SIGLAS)
def test_a_primeira_frase_diz_o_que_o_padrao_deixa_de_fora(sigla):
    escopo = _escopo(sigla)
    frase = _docstring(sigla).split("\n\n", 1)[0]

    assert [nome for nome in escopo.padrao if f"``{nome}" not in frase] == []
    if escopo.monocraticas is not None:
        assert "monocráticas" in frase
    if escopo.turmas_recursais is False:
        assert "turmas recursais" in frase


@pytest.mark.parametrize("sigla", SIGLAS)
def test_a_docstring_diz_como_as_palavras_se_juntam(sigla):
    pesquisa = re.search(r"    pesquisa: (.*?)\n    \w+: ", _docstring(sigla), re.DOTALL)
    assert pesquisa is not None
    texto = " ".join(pesquisa.group(1).split())
    esperado = {"todas": "com todas elas", "qualquer": "com qualquer uma delas", None: ""}[_escopo(sigla).palavras]

    assert esperado in texto


def test_a_tabela_da_documentacao_traz_todo_tribunal_com_cjsg():
    tabela = gerador_docs().corpo_escopos()
    siglas = {sigla for linha in tabela.splitlines()[2:] for sigla in linha.split("|")[1].strip().split(", ")}

    assert siglas == {sigla.upper() for sigla in SIGLAS}


def _buscar(mocker, siglas: list[str], pesquisa: str = "dano moral", **filtros: Any) -> list[str]:
    """As mensagens de ``EscoposDiferentesWarning`` de um ``jus.cjsg`` com o ``cjsg`` dos tribunais trocado."""
    falsificar_metodo(mocker, "cjsg", dict.fromkeys(siglas, lambda *_, **__: pd.DataFrame({"processo": ["1"]})))
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        jus.cjsg(siglas, pesquisa, **filtros)
    return [str(aviso.message) for aviso in avisos if aviso.category is EscoposDiferentesWarning]


def test_jus_cjsg_avisa_uma_vez_com_os_tribunais_agrupados(mocker):
    (aviso,) = _buscar(mocker, ["tjsp", "tjpr", "tjrs", "tjmg", "tse", "tjba"])

    assert "não são comparáveis" in aviso
    assert "Monocráticas: entram em TJPR, TJRS; ficam de fora em TJSP, TJMG, TSE, TJBA." in aviso
    assert "Turmas recursais: entram em TJSP, TJPR, TJRS, TJBA; ficam de fora em TJMG; não existem em TSE." in aviso
    assert "na ementa em TJPR, TJRS, TJMG, TSE; no inteiro teor em TJSP; não se sabe em TJBA." in aviso
    assert "exige: todas em TJSP, TJPR, TJRS, TJMG, TSE; qualquer uma em TJBA." in aviso


def test_jus_cjsg_so_diz_o_que_muda(mocker):
    (aviso,) = _buscar(mocker, ["tjrr", "tjrn"])

    assert "Monocráticas" in aviso
    assert "Turmas recursais" not in aviso
    assert "O termo é procurado" not in aviso


@pytest.mark.parametrize("siglas", [["tjsp"], ["tjac", "tjal"], ["tjrr", "tjrs"]])
def test_jus_cjsg_nao_avisa_sem_diferenca_de_escopo(mocker, siglas):
    assert _buscar(mocker, siglas) == []


_EM_MARCO = {"data_julgamento_inicio": "01/03/2025", "data_julgamento_fim": "31/03/2025"}


@pytest.mark.parametrize(
    ("outro", "monocraticas"),
    [("tjsp", []), ("tjrr", ["Monocráticas: entram em TJRR; ficam de fora em TJDFT."])],
)
def test_jus_cjsg_conta_o_tjdft_so_com_acordaos_na_busca_por_data_de_julgamento(mocker, outro, monocraticas):
    (aviso,) = _buscar(mocker, ["tjdft", outro], **_EM_MARCO)

    assert re.findall(r"Monocráticas: [^.]*\.", aviso) == monocraticas


def test_jus_cjsg_sem_termo_nao_fala_do_termo_e_conta_as_monocraticas(mocker):
    """Sem termo, o TJRN e o TJSC trazem as monocráticas, que não têm a ementa em que ele seria procurado."""
    assert _buscar(mocker, ["tjrn", "tjrr", "tjsc"], "", **_EM_MARCO) == []


def test_jus_cjsg_avisa_da_decisao_em_duas_linhas(mocker):
    (aviso,) = _buscar(mocker, ["tjro", "tjes"])

    assert "A mesma decisão: sai numa linha só em TJES; pode sair em duas linhas em TJRO." in aviso
