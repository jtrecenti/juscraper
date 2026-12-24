"""``inteiro_teor`` do TJMT: o acórdão inteiro de ``documento`` e a monocrática inteira de ``conteudo`` (#1328).

Os samples usados aqui são gravados sem corte (``tests/fixtures/capture/tjmt.py``):
o texto tem de chegar ao fim, com o "É como voto" e a data da sessão, ou com a
assinatura do relator.
"""
import json

import pytest

from juscraper.courts.tjmt.parse import cjsg_parse
from tests._helpers import load_sample


def _registros(nome: str) -> list[dict]:
    return cjsg_parse([json.loads(load_sample("tjmt", f"cjsg/{nome}.json"))])


@pytest.mark.parametrize(
    ("amostra", "indice", "comeco", "fim"),
    [
        # PJe, 2025: o acórdão com o relatório e o voto.
        (
            "filtro_classe",
            0,
            "ESTADO DE MATO GROSSO\nPODER JUDICIÁRIO\nPRIMEIRA CÂMARA DE DIREITO PÚBLICO E COLETIVO",
            "É como voto.\nData da sessão: Cuiabá-MT, 19/02/2025",
        ),
        (
            "filtro_classe",
            1,
            "ESTADO DE MATO GROSSO\nPODER JUDICIÁRIO\nTERCEIRA CÂMARA DE DIREITO PRIVADO",
            "É como voto.\nData da sessão: Cuiabá-MT, 26/02/2025",
        ),
        # Proteus, 2017 e 2007: com a assinatura do relator no fim.
        ("results_normal_page_01", 0, "APELANTE(S):", "DESEMBARGADOR GUIOMAR TEODORO BORGES - RELATOR"),
        ("filtro_classe_com_virgula", 0, "EXCIPIENTE:", "DOUTOR VALMIR ALAÉRCIO DOS SANTOS - RELATOR(a)"),
    ],
)
def test_acordao_traz_o_inteiro_teor_de_documento_ate_o_fim(amostra, indice, comeco, fim):
    registro = _registros(amostra)[indice]

    assert registro["tipo"] == "Acordao"
    assert registro["inteiro_teor"].startswith(comeco)
    assert registro["inteiro_teor"].endswith(fim)
    assert "<" not in registro["inteiro_teor"]
    # A ementa continua a de ``conteudo``, mais curta, e está dentro do acórdão.
    assert len(registro["ementa"]) < len(registro["inteiro_teor"])
    assert registro["ementa"].splitlines()[0][:60] in registro["inteiro_teor"]


def test_acordao_traz_relatorio_e_voto_que_a_ementa_nao_tem():
    linhas = _registros("filtro_classe")[1]["inteiro_teor"].splitlines()
    ementa = _registros("filtro_classe")[1]["ementa"]

    assert "RELATÓRIO" in linhas
    assert "EXMA. SRA. DESA. ANTÔNIA SIQUEIRA GONÇALVES (RELATORA)" in linhas
    assert "RELATÓRIO" not in ementa
    assert "É como voto." not in ementa


def test_monocratica_traz_a_decisao_inteira_de_conteudo_tambem_em_ementa():
    """Nas monocráticas, ``conteudo`` é a decisão inteira: vai às duas colunas."""
    registro = _registros("class_sigla_unavailable")[2]

    assert registro["tipo"] == "DecisaoMonocratica"
    assert registro["origem"] == "PJe"
    assert registro["inteiro_teor"].startswith("TRIBUNAL DE JUSTIÇA DE MATO GROSSO\nPRIMEIRA CÂMARA CRIMINAL")
    assert registro["inteiro_teor"].endswith(
        "Cuiabá, 18 de janeiro de 2023.\nDesembargador ORLANDO DE ALMEIDA PERRI,\nRelator."
    )
    assert registro["ementa"] == registro["inteiro_teor"]


def test_monocratica_sem_texto_na_api_sai_com_inteiro_teor_nulo():
    """``conteudo`` e ``documento`` nulos (PJe, publicação 01/01/0001): não há texto a entregar."""
    assert [r["inteiro_teor"] for r in _registros("monocraticas_publicacao_0001")] == [None, None, None]


def _resultado(tipo: str, **campos: str | None) -> dict:
    return {"tipo": tipo, "conteudo": "<p>Ementa.</p>", **campos}


def _pagina(*resultados: dict) -> dict:
    return {"success": True, "errorMessage": None, "value": {"resultados": list(resultados)}}


@pytest.mark.parametrize(
    ("resultado", "inteiro_teor"),
    [
        # O acórdão sem ``documento`` não recebe a ementa de ``conteudo`` como texto inteiro.
        (_resultado("Acordao"), None),
        (_resultado("Acordao", documento=""), None),
        (_resultado("Acordao", documento="<p>Acórdão.</p><p>É como voto.</p>"), "Acórdão.\nÉ como voto."),
        (_resultado("DecisaoMonocratica"), "Ementa."),
        # Se a monocrática trouxer ``documento``, é ele o texto inteiro.
        (_resultado("DecisaoMonocratica", documento="<p>Decisão.</p>"), "Decisão."),
        (_resultado("DecisaoMonocratica", conteudo=None), None),
    ],
    ids=[
        "acordao-sem-documento",
        "acordao-documento-vazio",
        "acordao-com-documento",
        "monocratica-com-conteudo",
        "monocratica-com-documento",
        "monocratica-sem-texto",
    ],
)
def test_de_onde_vem_o_inteiro_teor(resultado, inteiro_teor):
    assert cjsg_parse([_pagina(resultado)])[0]["inteiro_teor"] == inteiro_teor
