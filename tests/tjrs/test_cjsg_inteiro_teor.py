"""TJRS: o texto inteiro da decisão sai legível em ``inteiro_teor`` (#1325).

O portal manda o texto em ``documento_text``: no eproc, em Base64 de um HTML,
com os bytes em ISO-8859-1; no Themis, em texto puro. Os
``inteiro_teor_completo_*`` trazem uma decisão cada, com o campo sem corte; nos
demais samples, a captura corta o Base64 em 200 caracteres.
"""
import base64
import json
from pathlib import Path

import pytest

import juscraper as jus
from tests._helpers import load_sample
from tests.fixtures.capture._pseudonimizar import nomes_reais


def _completo(tipo: str) -> dict:
    bruto: dict = json.loads(load_sample("tjrs", f"cjsg/inteiro_teor_completo_{tipo}.json"))
    return bruto


def _ler(bruto: dict) -> dict:
    linha: dict = jus.scraper("tjrs").cjsg_parse([bruto]).iloc[0].to_dict()
    return linha


@pytest.mark.parametrize(("tipo", "comeco", "trechos", "fim"), [
    pytest.param(
        "acordao_eproc",
        "Poder Judiciário\nTribunal de Justiça do Estado do Rio Grande do Sul\n16ª Câmara Cível\n",
        # O voto, a ementa com o acórdão e o extrato da ata, nessa ordem.
        ["\nVOTO\n", "Diante do exposto, voto por negar provimento ao recurso de apelação.", "\nEMENTA\n",
         "\nACÓRDÃO\n", "\nEXTRATO DE ATA DA SESSÃO VIRTUAL ASSÍNCRONA DE 29/10/2026 A 30/10/2026\n"],
        "\nVotante: Desembargadora DEBORAH COLETO A DE MORAES\nLUCIA HELENA FONTANA\nCoordenadora",
        id="acordao_eproc",
    ),
    pytest.param(
        "monocratica_eproc",
        "Poder Judiciário\nTribunal de Justiça do Estado do Rio Grande do Sul\n9ª Câmara Cível\n",
        ["\nEMENTA\n", "À vista do exposto, de plano, nego provimento ao recurso."],
        "\nSignatário (a): TASSO CAUBI SOARES DELABARY\nData e Hora: 16/11/2026, às 20:38:31",
        id="monocratica_eproc",
    ),
    pytest.param(
        "monocratica_themis",
        "VLM\nNº 70068814219 (Nº CNJ: 0091615-08.2016.8.21.7000)\n2016/Cível\nCOMPETÊNCIA INTERNA.",
        ["\nApelação Cível\nDécima Nona Câmara Cível\n", "\nÀ redistribuição.\n"],
        "\nPorto Alegre, 31 de março de 2016.\nDes. Voltaire de Lima Moraes,\nRelator.\n2",
        id="monocratica_themis",
    ),
])
def test_inteiro_teor_sai_do_comeco_ao_fim(tipo, comeco, trechos, fim):
    """O texto vai do cabeçalho à assinatura, em texto puro, com os acentos e um parágrafo por linha."""
    texto = _ler(_completo(tipo))["inteiro_teor"]

    assert texto.startswith(comeco)
    assert texto.endswith(fim)
    posicoes = [texto.index(trecho) for trecho in trechos]
    assert posicoes == sorted(posicoes)
    assert "<" not in texto
    assert "PGZp" not in texto


def test_documento_text_fica_como_o_portal_o_manda():
    """``documento_text`` continua o Base64 cru, para quem já o lê; ``inteiro_teor`` é a versão legível."""
    bruto = _completo("acordao_eproc")

    linha = _ler(bruto)

    assert linha["documento_text"] == bruto["response"]["docs"][0]["documento_text"]
    assert linha["documento_text"].startswith("PGZpZWxkU2V0IGRpc2FibGVkPSJkaXNhYmxlZCI+")


def test_inteiro_teor_le_o_html_em_utf8_e_o_base64_com_quebras():
    """O HTML do eproc vem sempre em ISO-8859-1, mesmo quando declara UTF-8; se vier mesmo em UTF-8, sai igual.

    O Base64, aqui quebrado em linhas de 76 caracteres, é lido sem as quebras.
    """
    bruto = _completo("monocratica_eproc")
    doc = bruto["response"]["docs"][0]
    esperado = _ler(bruto)["inteiro_teor"]
    html = base64.b64decode("".join(doc["documento_text"].split())).decode("latin-1")
    doc["documento_text"] = base64.encodebytes(html.encode("utf-8")).decode("ascii")

    assert "\n" in doc["documento_text"].strip()
    assert _ler(bruto)["inteiro_teor"] == esperado


@pytest.mark.parametrize(("documento", "esperado"), [
    # Sem espaços, cabe no alfabeto do Base64 e tem 8 letras: não é decodificado.
    pytest.param("Ver anexo", "Ver anexo", id="curto_como_base64"),
    # Sem o leitor de HTML, o "<...>" e o "&sect" ficam.
    pytest.param(
        "Vistos.\r\n\r\n<Intimem-se>  as partes, &sect 2º.\r\n",
        "Vistos.\n<Intimem-se> as partes, &sect 2º.",
        id="tag_e_entidade",
    ),
])
def test_texto_puro_do_themis_sai_como_veio(documento, esperado):
    """O texto puro sai só normalizado, uma linha por parágrafo."""
    bruto = _completo("monocratica_themis")
    bruto["response"]["docs"][0]["documento_text"] = documento

    assert _ler(bruto)["inteiro_teor"] == esperado


def test_decisao_sem_texto_sai_sem_inteiro_teor():
    """Sem ``documento_text`` (como nas decisões de 1998) ou com ele vazio, ``inteiro_teor`` sai ``None``."""
    bruto = json.loads(load_sample("tjrs", "cjsg/single_page.json"))
    docs = bruto["response"]["docs"]
    del docs[0]["documento_text"]
    docs[1]["documento_text"] = " \r\n"

    df = jus.scraper("tjrs").cjsg_parse([bruto])

    assert df["inteiro_teor"].iloc[:2].isna().all()


@pytest.mark.parametrize("tipo", ["acordao_eproc", "monocratica_eproc"])
def test_html_do_sample_sem_nome_real(tipo):
    """O Base64 esconde o HTML da guarda dos samples: decodificado, ele não traz nome real de pessoa física."""
    documento = _completo(tipo)["response"]["docs"][0]["documento_text"]
    html = base64.b64decode("".join(documento.split()))
    caminho = Path(__file__).parent / "samples" / "cjsg" / f"inteiro_teor_completo_{tipo}.html"

    assert nomes_reais(caminho, html) == []
