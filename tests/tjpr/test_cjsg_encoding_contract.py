"""Contrato offline: o termo com acento chega ao TJPR em ISO-8859-1.

O portal lê o corpo do POST de ``pesquisa.do`` como ISO-8859-1 e não declara
charset no ``content-type``. Um termo enviado em UTF-8 vira mojibake no
portal ("homicÃ­dio") e a busca traz zero resultados, sem erro. Por isso o
corpo sai codificado em latin-1 (``%ED`` para "í"), e os contratos de
payload nos outros arquivos continuam a valer para termos sem acento.
"""
import unicodedata

import responses

import juscraper as jus
from tests._helpers import chamadas_para, load_sample
from tests.tjpr._helpers import SEARCH_URL, add_ementa_completa, add_home, add_search_page


def _corpo_enviado(termo: str) -> bytes:
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample("tjpr", "cjsg/single_page.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
    )
    add_home()
    add_ementa_completa()
    jus.scraper("tjpr").cjsg(termo, paginas=1)
    (chamada,) = chamadas_para("pesquisa.do")
    corpo = chamada.body
    if corpo is None:
        raise AssertionError("POST sem corpo")
    # ``requests`` devolve ``str`` quando o dicionário é codificado por ele (UTF-8);
    # o que importa é o que vai pela rede, então o ``str`` é conferido em UTF-8.
    return corpo if isinstance(corpo, bytes) else corpo.encode("utf-8")


@responses.activate
def test_termo_com_acento_vai_em_latin1(mocker):
    """"í" de "homicídio" sai como ``%ED`` (ISO-8859-1), não ``%C3%AD`` (UTF-8)."""
    mocker.patch("time.sleep")

    corpo = _corpo_enviado("homicídio")

    assert b"criterioPesquisa=homic%EDdio&" in corpo
    assert b"%C3%AD" not in corpo


@responses.activate
def test_termo_sem_acento_nao_muda(mocker):
    """Termo ASCII segue igual: a codificação só altera caracteres não ASCII."""
    mocker.patch("time.sleep")

    corpo = _corpo_enviado("homicidio")

    assert b"criterioPesquisa=homicidio&" in corpo


@responses.activate
def test_termo_decomposto_vai_como_o_composto(mocker):
    """Acento em NFD (o "í" como "i" + acento combinante) sai igual ao NFC."""
    mocker.patch("time.sleep")

    corpo = _corpo_enviado(unicodedata.normalize("NFD", "homicídio"))

    assert b"criterioPesquisa=homic%EDdio&" in corpo


@responses.activate
def test_formulario_matcher_le_o_termo_com_acento(mocker):
    """O matcher dos contratos casa o termo com acento, lido em ISO-8859-1."""
    mocker.patch("time.sleep")
    add_home()
    add_search_page("homicídio", 1, "cjsg/single_page.html")
    add_ementa_completa()

    df = jus.scraper("tjpr").cjsg("homicídio", paginas=1)

    assert len(df) == 5
