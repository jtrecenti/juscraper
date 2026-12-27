"""A coluna ``inteiro_teor`` do ``cjsg`` do TJBA, pelo sistema de origem (``source``), nos samples sem corte."""
import json
from typing import Any

import pytest

from juscraper.common.texto import html_para_texto
from juscraper.core.tabelas import limpar_textos
from juscraper.courts.tjba.parse import cjsg_parse
from tests._helpers import load_sample
from tests.tjba._acordao_contract import HASH_PJE, HASH_PROJUDI, documento


def _busca(nome: str) -> dict[str, Any]:
    dados: dict[str, Any] = json.loads(load_sample("tjba", f"cjsg/decisao_{nome}.json"))
    return dados


def _letras(texto: str) -> str:
    return "".join(filter(str.isalnum, texto))


def test_turma_recursal_do_projudi_traz_o_documento_inteiro():
    df = cjsg_parse([_busca("projudi")])
    texto = df.loc[df["hash"] == HASH_PROJUDI, "inteiro_teor"].iloc[0]

    assert texto.endswith("ISABELA KRUSCHEWSKY PEDREIRA DA SILVA Juíza relatora")
    assert _letras(texto) == _letras(html_para_texto(documento("projudi").decode("cp1252")) or "")


def test_acordao_do_saj_vai_do_cabecalho_ao_voto_assinado():
    """O portal o rotula de monocrática, e o tipo sai vazio; a ``ementa`` é só a ementa."""
    linha = cjsg_parse([_busca("saj")]).iloc[0].to_dict()
    linhas = linha["inteiro_teor"].splitlines()

    assert linha["tipo_decisao"] is None
    assert linha["tipo_decisao_portal"] == "DECISAO_MONOCRATICA"
    assert linha["ementa"].strip().endswith("EMBARGOS REJEITADOS.")
    assert {"ACÓRDÃO", "É o relatório.", "VOTO", "É o voto."} <= set(linhas)
    assert linhas[-1] == "RELATORA"


def test_saj_troca_os_controles_c1_pelos_caracteres_do_windows_1252():
    dados = _busca("saj")
    dados["data"]["filter"]["decisoes"][0]["conteudo"] = "\x93Voto\x94 \x96 fim\r\n\r\nRelator\x85"

    assert cjsg_parse([dados]).loc[0, "inteiro_teor"] == "“Voto” – fim\nRelator…"


def test_ementa_do_saj_sai_com_o_travessao_no_lugar_do_controle_c1():
    ementa = limpar_textos(cjsg_parse([_busca("saj")]))["ementa"].iloc[0]

    assert "I – Descabe o acolhimento" in ementa
    assert "\x96" not in ementa


@pytest.mark.parametrize("ementa", [None, ""])
def test_ementa_vazia_sai_como_veio(ementa):
    dados = _busca("saj")
    dados["data"]["filter"]["decisoes"][0]["ementa"] = ementa

    assert cjsg_parse([dados]).loc[0, "ementa"] == ementa


def test_monocratica_do_pje_vem_na_ementa_sem_hash():
    linha = cjsg_parse([_busca("pje_mono")]).iloc[0].to_dict()

    assert linha["hash"] is None
    assert linha["inteiro_teor"].endswith("Desembargador Augusto de Lima Bispo 2º Vice-Presidente Vp04")
    assert _letras(linha["inteiro_teor"]) == _letras(linha["ementa"])


def test_acordao_do_pje_nao_sai_como_inteiro():
    """A API só traz a ementa e o acórdão; o relatório e o voto estão no documento do mesmo ``hash``."""
    linha = cjsg_parse([_busca("pje")]).iloc[0].to_dict()
    linhas = (html_para_texto(documento("pje").decode()) or "").splitlines()

    assert linha["hash"] == HASH_PJE
    assert linha["inteiro_teor"] is None
    assert "VOTO" not in linha["ementa"]
    assert {"RELATÓRIO", "VOTO"} <= set(linhas)
    assert linhas[-1] == "Relator"


@pytest.mark.parametrize("source", ["OUTRO", None])
def test_sistema_de_origem_desconhecido_nao_sai_como_inteiro(source):
    dados = _busca("projudi")
    for decisao in dados["data"]["filter"]["decisoes"]:
        decisao["source"] = source

    assert cjsg_parse([dados])["inteiro_teor"].isna().all()


@pytest.mark.parametrize("conteudo", [None, "", " \r\n "])
def test_decisao_sem_texto_sai_vazia(conteudo):
    dados = _busca("saj")
    dados["data"]["filter"]["decisoes"][0]["conteudo"] = conteudo

    assert cjsg_parse([dados]).loc[0, "inteiro_teor"] is None
