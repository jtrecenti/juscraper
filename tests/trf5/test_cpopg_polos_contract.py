"""Partes de um polo com mais de uma página no detalhe do PJe (10 por página).

Os samples são de uma ação coletiva do TRF5 com 28 partes no polo ativo: o
detalhe e as páginas 2 e 3 do polo, gravados por ``tests/fixtures/capture/trf5.py``.
"""
from __future__ import annotations

import re

import pytest
import responses
from responses import matchers

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._trf.download import (
    MOVIMENTACOES,
    POLO_ATIVO,
    POLO_PASSIVO,
    com_paginas_extras,
    paginacao_da_tabela,
)
from juscraper.courts._trf.parse import parse_detail
from tests._helpers import load_sample_bytes
from tests._trf._samples import cpopg_html
from tests.trf5._cpopg import CNJ, DETAIL_URL, _busca, _detalhe, _formulario

DETALHE = "detail_polo_paginado.html"
FORM = "j_id146:processoPartesPoloAtivoResumidoList:j_id337"


def _pagina_do_polo(pagina: int, sample: int | None = None) -> None:
    """A página ``sample`` do polo como resposta ao ``POST`` da ``pagina``, com o corpo que o navegador manda."""
    responses.add(
        responses.POST,
        DETAIL_URL,
        body=load_sample_bytes("trf5", f"cpopg/polo_ativo_page_{sample or pagina}.html"),
        content_type="text/xml;charset=UTF-8",
        match=[matchers.urlencoded_params_matcher({
            "AJAXREQUEST": "_viewRoot",
            FORM: FORM,
            f"{FORM}:j_id338": str(pagina),
            "ajaxSingle": f"{FORM}:j_id338",
            "javax.faces.ViewState": "j_id2",
            "AJAX:EVENTS_COUNT": "1",
        })],
    )


def _so_o_polo_paginado() -> bytes:
    """O detalhe com as movimentações e os documentos reduzidos aos 15 da página 1, sem as outras páginas deles."""
    polos, painel, resto = load_sample_bytes("trf5", f"cpopg/{DETALHE}").partition(MOVIMENTACOES.painel.encode())
    resto, contagens = re.subn(rb">\d+ resultados", b">15 resultados", resto)
    assert contagens == resto.count(b"new Richfaces.Slider") == 2
    return polos + painel + resto.replace(b"new Richfaces.Slider", b"new Richfaces.Outro")


@responses.activate
def test_cpopg_traz_as_partes_de_todas_as_paginas_do_polo() -> None:
    """Saíam as 10 partes da página 1 e mais duas falsas, os números de página do ``<tfoot>``."""
    _formulario()
    _busca()
    _detalhe(_so_o_polo_paginado())
    _pagina_do_polo(2)
    _pagina_do_polo(3)

    linha = jus.scraper("trf5", sleep_time=0).cpopg(CNJ).iloc[0]

    assert len(linha["polo_ativo"]) == 28
    assert {parte["situacao"] for parte in linha["polo_ativo"]} == {"Ativo"}
    assert linha["polo_ativo"][20]["participante"].startswith("GEDALVA ANDRADE GONCALVES")
    assert len(linha["polo_passivo"]) == 2


def test_numeros_de_pagina_nao_saem_como_partes() -> None:
    partes = parse_detail(cpopg_html("trf5", DETALHE))["polo_ativo"]
    assert len(partes) == 10
    assert not [p for p in partes if "»" in p["participante"]]


@responses.activate
def test_outra_pagina_no_lugar_da_pedida_levanta() -> None:
    """A página se reconhece pelo número: as linhas de um polo podem se repetir de verdade."""
    _pagina_do_polo(2)
    _pagina_do_polo(3, sample=2)
    with pytest.raises(PaginaInesperadaError, match="pedida a página 3 das partes do polo ativo, veio a página 2"):
        com_paginas_extras(jus.scraper("trf5", sleep_time=0), cpopg_html("trf5", DETALHE), POLO_ATIVO, "ca")


def test_polo_de_varias_paginas_sem_o_paginador_levanta() -> None:
    detalhe = cpopg_html("trf5", DETALHE).replace("new Richfaces.Datascroller", "new Richfaces.Outro")
    with pytest.raises(PaginaInesperadaError, match=r"28 linhas, 3 páginas de 10, mas o paginador .* não aparece"):
        paginacao_da_tabela(detalhe, POLO_ATIVO, "TRF5")


def test_processo_sem_polo_passivo_nao_falha() -> None:
    """O PJe deixa vazio o ``<div>`` do quadro sem ninguém, como faz com o de outros interessados."""
    detalhe = cpopg_html("trf5", DETALHE)
    inicio = detalhe.index(">", detalhe.index(POLO_PASSIVO.painel)) + 1
    assert POLO_PASSIVO.fim is not None
    fim = detalhe.rindex("<div", 0, detalhe.index(POLO_PASSIVO.fim))
    vazio = f"{detalhe[:inicio]}</div>{detalhe[fim:]}"

    assert paginacao_da_tabela(detalhe, POLO_PASSIVO, "TRF5") is not None
    assert paginacao_da_tabela(vazio, POLO_PASSIVO, "TRF5") is None
    assert parse_detail(vazio)["polo_passivo"] == []
