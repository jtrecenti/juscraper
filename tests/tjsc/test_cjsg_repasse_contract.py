"""O portal repete numa página a decisão de outra, no lugar de uma terceira: a busca inteira sai completa (#1458).

As páginas 1 e 2 dos samples, capturadas em sequência, têm 20 documentos e 18 distintos. O total delas vira 20 aqui,
e a página 2 da segunda passada traz, no lugar dos dois repetidos, os dois que faltavam.
"""
import warnings

import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjsc.download import AJAX_URL, SEARCH_URL
from tests._helpers import load_sample, trocar

pytestmark = pytest.mark.usefixtures("pausas")

#: Os dois ids que o portal repetiu na página 2, e os que aqui fazem o papel dos que ficaram de fora.
REPETIDOS = {"321794595646721337597328499283": "900000000000000000000000000001",
             "321794604005640981687886346512": "900000000000000000000000000002"}


def _pagina(numero: int, *, completa: bool = False) -> bytes:
    html = load_sample("tjsc", f"cjsg/results_normal_page_0{numero}.html", encoding="latin-1")
    html = trocar(html, "231089 documentos encontrados", "20 documentos encontrados")
    if completa:
        for repetido, que_faltava in REPETIDOS.items():
            html = trocar(html, f'id="resultado{repetido}"', f'id="resultado{que_faltava}"')
    return html.encode("latin-1")


def _portal(*paginas_2: bytes | Exception) -> None:
    """A página 1 é sempre a mesma; a 2 vem na ordem de ``paginas_2``, e a última se repete."""
    responses.add(responses.POST, SEARCH_URL, body=_pagina(1))
    for corpo in paginas_2:
        responses.add(responses.POST, AJAX_URL, body=corpo)


@responses.activate
def test_busca_inteira_repassa_ate_somar_o_total_e_sai_sem_repetidas():
    _portal(_pagina(2), _pagina(2, completa=True))

    df = jus.scraper("tjsc").cjsg("dano moral")

    assert df["id_jurisprudencia"].is_unique
    assert len(df) == 20
    assert df["id_jurisprudencia"].tolist()[-2:] == list(REPETIDOS.values())
    # O texto das que vieram na passada extra vem inteiro.
    assert df["ementa"].iloc[-2:].str.len().min() > 100
    assert len(responses.calls) == 4


@responses.activate
def test_busca_inteira_sem_repeticao_nao_pede_nada_a_mais():
    _portal(_pagina(2, completa=True))

    df = jus.scraper("tjsc").cjsg("dano moral")

    assert len(df) == df["id_jurisprudencia"].nunique() == 20
    assert len(responses.calls) == 2


@responses.activate
def test_o_que_nenhuma_passada_traz_sai_no_aviso():
    """Duas passadas seguidas sem documento novo encerram a busca."""
    _portal(_pagina(2))

    with pytest.warns(UserWarning, match=r"^TJSC: a busca informou 20 resultados, e 3 passada.* 18 distintos"):
        df = jus.scraper("tjsc").cjsg("dano moral")

    assert len(df) == df["id_jurisprudencia"].nunique() == 18
    assert len(responses.calls) == 6


@responses.activate
def test_documento_sem_id_depois_de_um_repetido_nao_sai_com_ele():
    """O item que segue o repetido, sem ``id``, continua na tabela: não há como saber se já veio."""
    seguinte = b'id="resultado321794604005640981687886346512"'
    _portal(trocar(_pagina(2), seguinte, b""), _pagina(2, completa=True))

    df = jus.scraper("tjsc").cjsg("dano moral")

    assert df["id_jurisprudencia"].isna().sum() == 1
    assert df["id_jurisprudencia"].dropna().is_unique


@responses.activate
def test_paginas_explicitas_saem_como_o_portal_as_entrega():
    _portal(_pagina(2))

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        brutas = jus.scraper("tjsc").cjsg_download("dano moral", paginas=[1, 2], buscar_em="ementa")

    assert avisos == []
    assert [pagina.encode("latin-1") for pagina in brutas] == [_pagina(1), _pagina(2)]
    assert len(responses.calls) == 2


@responses.activate
def test_retomada_continua_da_passada_em_curso_e_a_pasta_completa_nao_pede_nada(tmp_path):
    politica = {"cjsg": {"max_retries": 1}}
    tjsc = jus.scraper("tjsc", politica=politica)
    _portal(_pagina(2), requests.ConnectionError("queda"), _pagina(2, completa=True))

    with pytest.raises(ColetaParcialError):
        tjsc.cjsg("dano moral", retomada=tmp_path)
    antes = len(responses.calls)
    df = tjsc.cjsg("dano moral", retomada=tmp_path)

    assert len(df) == df["id_jurisprudencia"].nunique() == 20
    # A página 1, que dá o total, e a 2 da segunda passada, que falhou.
    assert len(responses.calls) - antes == 2
    assert len(tjsc.cjsg("dano moral", retomada=tmp_path)) == 20
    assert len(responses.calls) - antes == 2
