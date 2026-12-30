"""Contrato do ``numero_processo`` no ``cjsg`` do TJPE: o campo da API que cada número usa, e a validação."""
from __future__ import annotations

import pytest
import responses

import juscraper as jus
from juscraper.courts.tjpe.download import SEARCH_URL
from tests._helpers import chamadas_para, params_enviados
from tests.tjpe._helpers import registrar_busca, sample


@pytest.mark.parametrize(
    ("numero", "campo", "valor"),
    [
        ("0000051-51.2015.8.17.1290", "npuSemFormatacao.equals", "00000515120158171290"),
        (" 00000515120158171290 ", "npuSemFormatacao.equals", "00000515120158171290"),
        ("411707900", "numAntigo.equals", "411707900"),
        ("9489140-2", "numAntigo.equals", "94891402"),
    ],
)
@responses.activate
def test_numero_vai_no_campo_da_api(numero, campo, valor):
    registrar_busca(sample("no_results"))

    jus.scraper("tjpe", sleep_time=0).cjsg("", paginas=1, numero_processo=numero, tipo_decisao="todos")

    [busca] = chamadas_para(SEARCH_URL)
    assert params_enviados(busca) == {
        "page": "0",
        "size": "100",
        "origem.in": "ELETRONICO,FISICO",
        "tipoSentenca.in": "A,D",
        "sort": "dataJulgamento,desc",
        campo: valor,
    }


@pytest.mark.parametrize("numero", ["", " ", "0000051-51.2015.8.17", "abc", "411707900x"])
def test_numero_incompleto_levanta_antes_do_pedido(numero):
    with pytest.raises(ValueError, match="numero_processo inválido"):
        jus.scraper("tjpe").cjsg("", numero_processo=numero)
