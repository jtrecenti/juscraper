"""O ``inteiro_teor`` do ``cjsg`` do TJDFT: o texto dos acórdãos e das monocráticas, até o fim (#1329).

Sem ``retornaInteiroTeor`` no pedido, a API mandava os acórdãos só com a ementa
e a linha do resultado, e o texto das monocráticas saía na coluna crua
``inteiroTeor``. Os ``inteiro_teor_completo_*`` trazem uma decisão cada, sem
cortes; as demais amostras foram gravadas sem o texto dos acórdãos, e
``test_cjsg_contract.py`` confere nelas que ``inteiroTeor`` não sai na tabela.
"""
import json

import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjdft.parse import cjsg_parse
from tests._helpers import load_sample
from tests.tjdft._cjsg_contract import BASE, _add_page, _payload


@pytest.mark.parametrize(
    ("tipo", "fim"),
    [
        ("acordao", "\nDECISÃO\nCONHECER E NEGAR PROVIMENTO, UNÂNIME"),
        ("monocratica", "Brasília/DF, 14 de dezembro de 2026 às 12:57:26. Desembargadora Carmen Bittencourt Relatora"),
    ],
)
@responses.activate
def test_cjsg_traz_o_inteiro_teor_ate_o_fim(mocker, tipo, fim):
    """``inteiro_teor`` traz o texto todo, um parágrafo por linha, sem as linhas vazias da API.

    Fora os espaços e as quebras de linha, é o ``inteiroTeor`` da API, letra a letra.
    """
    mocker.patch("time.sleep")
    sample = f"inteiro_teor_completo_{tipo}.json"
    bruto = json.loads(load_sample("tjdft", f"cjsg/{sample}"))["registros"][0]
    pesquisa = f'"{bruto["processo"]}"'
    _add_page(pesquisa, 1, f"cjsg/{sample}")

    df = jus.scraper("tjdft").cjsg(pesquisa, paginas=1)

    texto = df["inteiro_teor"].iloc[0]
    assert texto.startswith("Poder Judiciário da União TRIBUNAL DE JUSTIÇA DO DISTRITO FEDERAL E DOS TERRITÓRIOS")
    assert texto.endswith(fim)
    assert "".join(texto.split()) == "".join(bruto["inteiroTeor"].split())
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
    assert "\nÉ como voto.\n" in linha["inteiro_teor"]
    assert "RELATÓRIO" not in linha["ementa"]


_PARECE_HTML = "Em <https://www.tjdft.jus.br/x>. Art. 1&sect; e x<y e z>w"


@pytest.mark.parametrize(
    ("registro", "esperado"),
    [
        ({"inteiroTeor": "A\n \n    \nB  C\r\nD\xa0E"}, "A\nB C\nD E"),
        # Texto puro: o que parece tag ou entidade fica como veio.
        ({"inteiroTeor": _PARECE_HTML}, _PARECE_HTML),
        ({"inteiroTeor": "  \n "}, None),
        # O acórdão que a API marca com ``possuiInteiroTeor=False`` vem sem a chave.
        ({"possuiInteiroTeor": False}, None),
    ],
)
def test_inteiro_teor_le_texto_puro(registro, esperado):
    linha = cjsg_parse([{"processo": "1", **registro}])[0]

    assert linha["inteiro_teor"] == esperado
    assert "inteiroTeor" not in linha


@pytest.mark.parametrize("valor", [True, 1, {"texto": "x"}], ids=["bool", "numero", "objeto"])
@responses.activate
def test_inteiro_teor_que_nao_e_texto_sai_vazio_com_aviso_e_a_pagina_segue(mocker, valor):
    """O ``inteiroTeor`` que não é texto não derruba a página: só ele sai vazio, com aviso que diz o registro."""
    mocker.patch("time.sleep")
    pesquisa = '"0756598-10.2023.8.07.0016"'
    pagina = json.loads(load_sample("tjdft", "cjsg/inteiro_teor_completo_acordao.json"))
    pagina["registros"][0]["inteiroTeor"] = valor
    responses.add(responses.POST, BASE, json=pagina, match=[json_params_matcher(_payload(pesquisa, 1))])

    with pytest.warns(UserWarning, match=r"inteiroTeor do registro 0756598-10\.2023\.8\.07\.0016 veio como"):
        linha = jus.scraper("tjdft").cjsg(pesquisa, paginas=1).iloc[0]

    assert linha["inteiro_teor"] is None
    assert linha["decisao"] == "CONHECER E NEGAR PROVIMENTO, UNÂNIME"
