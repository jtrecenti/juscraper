"""Contrato offline: o termo com acento chega ao TJPR em ISO-8859-1, com aspas e hífen retos.

O portal lê o corpo do POST de ``pesquisa.do`` como ISO-8859-1 e não declara
charset no ``content-type``. Um termo enviado em UTF-8 vira mojibake no
portal ("homicÃ­dio") e a busca traz zero resultados, sem erro (#1151).
"""
import unicodedata

import pytest
import responses

import juscraper as jus
from tests._helpers import chamadas_para, load_sample
from tests.tjpr._helpers import SEARCH_URL, add_ementa_completa, add_home


@pytest.mark.parametrize(
    ("termo", "enviado"),
    [
        ("homicídio", b"criterioPesquisa=homic%EDdio&"),
        ("homicidio", b"criterioPesquisa=homicidio&"),
        (unicodedata.normalize("NFD", "homicídio"), b"criterioPesquisa=homic%EDdio&"),
        ("“dano moral coletivo”", b"criterioPesquisa=%22dano+moral+coletivo%22&"),
        ("d’água – dano", b"criterioPesquisa=d%27%E1gua+-+dano&"),
    ],
    ids=["acento", "sem_acento", "acento_nfd", "aspas_curvas", "apostrofo_e_travessao"],
)
@responses.activate
def test_termo_vai_em_latin1(mocker, termo, enviado):
    """"í" sai como ``%ED`` (ISO-8859-1), não ``%C3%AD`` (UTF-8); o NFD, como o NFC; aspas e travessão, retos."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample("tjpr", "cjsg/single_page.html"),
        content_type="text/html; charset=UTF-8",
    )
    add_home()
    add_ementa_completa()

    jus.scraper("tjpr").cjsg(termo, paginas=1)

    (chamada,) = chamadas_para("pesquisa.do")
    assert isinstance(chamada.body, bytes)
    assert enviado in chamada.body
