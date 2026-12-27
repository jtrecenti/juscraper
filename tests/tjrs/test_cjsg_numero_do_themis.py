"""TJRS: na decisão do Themis, o CNJ do cabeçalho do texto em ``processo`` e o número antigo em ``numero_themis`` (#12).

O registro do Solr traz no Themis, o sistema anterior ao eproc, só o número
antigo (``70068814219``). O CNJ aparece no cabeçalho do texto, ``Nº 70068814219
(Nº CNJ: 0091615-08.2016.8.21.7000)``, nas decisões de 2011 em diante.
"""
import json
from datetime import date, datetime
from typing import Any

import pytest

import juscraper as jus
from tests._helpers import load_sample

THEMIS = "70068814219"
CNJ = "0091615-08.2016.8.21.7000"


def _bruto() -> Any:
    return json.loads(load_sample("tjrs", "cjsg/inteiro_teor_completo_monocratica_themis.json"))


def _com_texto(texto: str | None) -> Any:
    bruto = _bruto()
    bruto["response"]["docs"][0]["documento_text"] = texto
    return bruto


def _ler(bruto: Any) -> dict:
    return jus.scraper("tjrs").cjsg_parse([bruto]).iloc[0].to_dict()


def test_o_cnj_do_cabecalho_vai_para_processo_e_o_numero_antigo_para_numero_themis():
    linha = _ler(_bruto())

    assert (linha["processo"], linha["numero_themis"]) == (CNJ, THEMIS)
    assert linha["url"].endswith(f"numero_processo={THEMIS}")


@pytest.mark.parametrize(
    "cabecalho",
    [
        pytest.param(f"N° {THEMIS} (N° CNJ: {CNJ})", id="grau"),
        pytest.param(f"nº. {THEMIS} - (nº CNJ {CNJ})", id="minusculo-ponto-traco-sem-dois-pontos"),
        pytest.param(f"No {THEMIS}\n(No CNJ: {CNJ})", id="letra-o-quebra-de-linha"),
    ],
)
def test_o_cabecalho_com_outra_grafia_tambem_da_o_cnj(cabecalho):
    linha = _ler(_com_texto(f"DECISÃO MONOCRÁTICA\n{cabecalho}\nVistos."))

    assert (linha["processo"], linha["numero_themis"]) == (CNJ, THEMIS)


@pytest.mark.parametrize(
    "texto",
    [
        pytest.param(None, id="sem-texto"),
        pytest.param("DECISÃO MONOCRÁTICA\nVistos.", id="sem-cabecalho"),
        pytest.param(f"Nº 70000000001 (Nº CNJ: {CNJ})\nVistos.", id="cabecalho-de-outro-numero"),
    ],
)
def test_sem_o_cabecalho_do_proprio_numero_processo_fica_com_o_numero_antigo(texto):
    """O CNJ citado para outro número, ou a decisão sem o cabeçalho (as de 2010 e antes), não muda ``processo``."""
    linha = _ler(_com_texto(texto))

    assert (linha["processo"], linha["numero_themis"]) == (THEMIS, THEMIS)


def test_a_hora_do_julgamento_sai_no_horario_de_brasilia():
    """``2016-03-31T19:58:32Z`` é 16:58:32 em Brasília."""
    linha = _ler(_bruto())

    assert linha["data_julgamento"] == date(2016, 3, 31)
    assert linha["data_hora_julgamento"] == datetime.fromisoformat("2016-03-31T16:58:32")


def test_decisao_do_eproc_nao_tem_numero_themis():
    bruto = json.loads(load_sample("tjrs", "cjsg/inteiro_teor_completo_acordao_eproc.json"))

    linha = _ler(bruto)

    assert linha["numero_themis"] is None
