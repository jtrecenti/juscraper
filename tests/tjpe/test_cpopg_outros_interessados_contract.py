"""O quadro "Outros interessados" do detalhe do PJe, com mais de uma página (10 por página).

Os samples são de uma ação do TJPE com 13 pessoas no quadro, entre elas o Ministério Público: o detalhe e
a página 2 do quadro, gravados por ``tests/fixtures/capture/tjpe_cpopg.py``.
"""
from __future__ import annotations

import re

import responses
from responses import matchers

import juscraper as jus
from juscraper.courts._trf.download import MOVIMENTACOES, OUTROS_INTERESSADOS, POLO_PASSIVO
from juscraper.utils.consulta_padrao import padronizar_pje
from tests._helpers import load_sample_bytes
from tests.tjpe._cpopg_contract import DETAIL_URL, registrar_busca, registrar_form

FORM = "j_id147:processoParteOutrosInteressadosResumidoList:j_id466"


def _so_os_outros_interessados_paginados() -> bytes:
    """O detalhe com as outras tabelas reduzidas à página 1, sem as demais páginas delas."""
    detalhe = load_sample_bytes("tjpe", "cpopg/detail_outros_interessados.html")
    antes, painel, resto = detalhe.partition(OUTROS_INTERESSADOS.painel.encode())
    quadro, movimentacoes, resto = resto.partition(MOVIMENTACOES.painel.encode())
    assert POLO_PASSIVO.painel.encode() in antes
    antes, passivo = re.subn(rb">344 resultados", b">10 resultados", antes)
    resto, contagens = re.subn(rb">\d+ resultados", b">15 resultados", resto)
    assert (passivo, contagens) == (1, 2)
    return antes + painel + quadro + movimentacoes + resto.replace(b"new Richfaces.Slider", b"new Richfaces.Outro")


@responses.activate
def test_cpopg_traz_os_outros_interessados_de_todas_as_paginas() -> None:
    """O quadro não saía em coluna nenhuma: o Ministério Público e os terceiros sumiam da tabela."""
    registrar_form()
    registrar_busca()
    responses.add(
        responses.GET, DETAIL_URL, body=_so_os_outros_interessados_paginados(), content_type="text/html"
    )
    responses.add(
        responses.POST,
        DETAIL_URL,
        body=load_sample_bytes("tjpe", "cpopg/outros_interessados_page_2.html"),
        content_type="text/xml;charset=UTF-8",
        match=[matchers.urlencoded_params_matcher({
            "AJAXREQUEST": "_viewRoot",
            FORM: FORM,
            f"{FORM}:j_id467": "2",
            "ajaxSingle": f"{FORM}:j_id467",
            "javax.faces.ViewState": "j_id2",
            "AJAX:EVENTS_COUNT": "1",
        })],
    )

    df = jus.scraper("tjpe", sleep_time=0).cpopg("00254989220238173090")

    outros = df.iloc[0]["outros_interessados"]
    assert len(outros) == 13
    assert outros[5] == {
        "participante": "1º Promotor de Justiça Civel de Paulista - CNPJ: 24.417.065/0001-03 (FISCAL DA ORDEM "
        "JURÍDICA) MINISTÉRIO PÚBLICO DO ESTADO DE PERNAMBUCO",
        "situacao": "Ativo",
    }
    assert outros[-1]["participante"] == "MARCOS THADEU PIFFER FILHO - CPF: 000.000.000-00 (ADVOGADO(A))"
    assert len(df.iloc[0]["polo_passivo"]) == 10

    # No formato comum de ``jus.cpopg``, os advogados entram na pessoa que os precede.
    partes = padronizar_pje(df)["partes"]
    no_quadro = partes[partes["polo"] == "outros"]
    assert len(no_quadro) == 10
    assert "FISCAL DA ORDEM JURÍDICA" in set(no_quadro["tipo"])
