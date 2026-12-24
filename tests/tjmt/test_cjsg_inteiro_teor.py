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
    # A ementa continua a de ``conteudo``, mais curta, e está dentro do acórdão.
    assert len(registro["ementa"]) < len(registro["inteiro_teor"])
    assert registro["ementa"].splitlines()[0][:60] in registro["inteiro_teor"]


def test_acordao_traz_relatorio_e_voto_que_a_ementa_nao_tem():
    registro = _registros("filtro_classe")[1]
    linhas = registro["inteiro_teor"].splitlines()

    assert "RELATÓRIO" in linhas
    assert "EXMA. SRA. DESA. ANTÔNIA SIQUEIRA GONÇALVES (RELATORA)" in linhas
    assert "RELATÓRIO" not in registro["ementa"]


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
