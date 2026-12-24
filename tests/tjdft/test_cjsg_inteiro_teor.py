"""O ``inteiro_teor`` do ``cjsg`` do TJDFT: o texto dos acórdãos e das monocráticas, até o fim (#1329).

Sem ``retornaInteiroTeor`` no pedido, a API mandava os acórdãos só com a ementa
e a linha do resultado, e o texto das monocráticas saía na coluna crua
``inteiroTeor``. Os ``inteiro_teor_completo_*`` trazem uma decisão cada, sem
cortes; as demais amostras foram gravadas sem o texto dos acórdãos.
"""
import json
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts.tjdft.download import build_cjsg_payload
from juscraper.courts.tjdft.parse import cjsg_parse, cjsg_tabela
from juscraper.courts.tjdft.schemas import InputCJSGTJDFT
from tests._helpers import load_sample
from tests.tjdft._cjsg_contract import _add_page

AMOSTRAS = [
    "results_normal_page_01.json",
    "results_normal_page_02.json",
    "single_page.json",
    "todas_paginas_page_01.json",
    "todas_paginas_page_02.json",
    "com_decisoes_monocraticas.json",
    "no_results.json",
    "inteiro_teor_completo_acordao.json",
    "inteiro_teor_completo_monocratica.json",
]


def _resposta(sample: str) -> dict[str, Any]:
    resposta: dict[str, Any] = json.loads(load_sample("tjdft", f"cjsg/{sample}"))
    return resposta


def test_payload_pede_o_inteiro_teor():
    assert build_cjsg_payload(InputCJSGTJDFT(pesquisa="dano moral"), 0)["retornaInteiroTeor"] is True


@pytest.mark.parametrize(
    ("tipo", "fim"),
    [
        ("acordao", "\nÉ como voto.\n"),
        ("monocratica", "Brasília/DF, 14 de dezembro de 2026 às 12:57:26. Desembargadora Carmen Bittencourt Relatora"),
    ],
)
@responses.activate
def test_cjsg_traz_o_inteiro_teor_ate_o_fim(mocker, tipo, fim):
    """``inteiro_teor`` traz o texto todo, um parágrafo por linha, sem as linhas vazias da API.

    Fora os espaços e as quebras de linha, é o ``inteiroTeor`` da API, letra a letra.
    O acórdão termina com os votos dos vogais e o resultado, depois de "É como voto.".
    """
    mocker.patch("time.sleep")
    sample = f"inteiro_teor_completo_{tipo}.json"
    bruto = _resposta(sample)["registros"][0]
    pesquisa = f'"{bruto["processo"]}"'
    _add_page(pesquisa, 1, f"cjsg/{sample}")

    df = jus.scraper("tjdft").cjsg(pesquisa, paginas=1)

    texto = df["inteiro_teor"].iloc[0]
    assert texto.startswith("Poder Judiciário da União TRIBUNAL DE JUSTIÇA DO DISTRITO FEDERAL E DOS TERRITÓRIOS")
    assert fim in texto[-400:]
    assert "".join(texto.split()) == "".join(bruto["inteiroTeor"].split())
    assert "\n\n" not in texto
    assert "  " not in texto
    assert "inteiroTeor" not in df.columns


@responses.activate
def test_cjsg_acordao_mantem_ementa_e_decisao(mocker):
    """No acórdão, ``ementa`` e ``decisao`` seguem a ementa e a linha do resultado; o texto vai em ``inteiro_teor``."""
    mocker.patch("time.sleep")
    pesquisa = '"0756598-10.2023.8.07.0016"'
    _add_page(pesquisa, 1, "cjsg/inteiro_teor_completo_acordao.json")

    linha = jus.scraper("tjdft").cjsg(pesquisa, paginas=1).iloc[0]

    assert linha["ementa"].startswith("Ementa: DIREITO TRIBUTÁRIO. APELAÇÃO CÍVEL. EMBARGOS À EXECUÇÃO FISCAL. IPVA.")
    assert linha["decisao"] == "CONHECER E NEGAR PROVIMENTO, UNÂNIME"
    assert "\nRELATÓRIO\n" in linha["inteiro_teor"]
    assert linha["inteiro_teor"].endswith("\nDECISÃO\nCONHECER E NEGAR PROVIMENTO, UNÂNIME")
    assert "RELATÓRIO" not in linha["ementa"]


@pytest.mark.parametrize("sample", AMOSTRAS)
def test_coluna_crua_inteiro_teor_nao_sai_na_tabela(sample):
    """Toda tabela tem ``inteiro_teor``, e nenhuma a crua ``inteiroTeor``, que o parser repassaria com as demais chaves.

    ``inteiro_teor`` fica vazio no registro sem ``inteiroTeor``, como o acórdão
    com ``possuiInteiroTeor=False`` ou os das amostras gravadas sem o texto.
    """
    registros = _resposta(sample)["registros"]

    df = cjsg_tabela(registros)

    assert "inteiro_teor" in df.columns
    assert "inteiroTeor" not in df.columns
    for bruto, texto in zip(registros, df["inteiro_teor"], strict=True):
        assert pd.isna(texto) == (not bruto.get("inteiroTeor")), bruto["uuid"]


def test_acordao_sem_inteiro_teor_sai_com_a_coluna_vazia():
    """O acórdão que a API marca com ``possuiInteiroTeor=False`` vem sem a chave ``inteiroTeor``."""
    registro = _resposta("inteiro_teor_completo_acordao.json")["registros"][0]
    registro = {chave: valor for chave, valor in registro.items() if chave != "inteiroTeor"}

    linha = cjsg_parse([{**registro, "possuiInteiroTeor": False}])[0]

    assert linha["inteiro_teor"] is None
    assert "inteiroTeor" not in linha


_PARECE_HTML = "Em <https://www.tjdft.jus.br/x>. Art. 1&sect; e x<y e z>w"


@pytest.mark.parametrize(
    ("bruto", "esperado"),
    [
        ("A\n \n    \nB  C\r\nD\xa0E", "A\nB C\nD E"),
        # Texto puro: o que parece tag ou entidade fica como veio.
        (_PARECE_HTML, _PARECE_HTML),
        ("  \n ", None),
        ("", None),
    ],
)
def test_inteiro_teor_le_texto_puro(bruto, esperado):
    linha = cjsg_parse([{"processo": "1", "inteiroTeor": bruto}])[0]

    assert linha["inteiro_teor"] == esperado
