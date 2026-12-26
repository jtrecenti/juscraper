"""Conferência de cada resposta do ``cjsg`` do TJMG.

Toda resposta é conferida como a página esperada antes de se ler algo dela:
o formulário que abre a sessão do captcha, a página 1 (lista ou aviso de
nenhum resultado, com a contagem) e cada página seguinte, que dentro do total
traz ao menos um acórdão e não repete outra. Os corpos saem dos samples
reais; os casos derivados mudam só o trecho que o caso precisa.
"""
from __future__ import annotations

import re

import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from tests._helpers import load_sample_bytes, query_param_subset_matcher
from tests.tjmg._helpers import FORM_URL, SEARCH_URL, TAMANHO_DOS_SAMPLES, add_sessao


def _sample(nome: str) -> str:
    return load_sample_bytes("tjmg", f"cjsg/{nome}").decode("iso-8859-1")


def _add_search(corpo: str, numero_registro: str) -> None:
    responses.add(
        responses.GET,
        SEARCH_URL,
        body=corpo.encode("iso-8859-1"),
        status=200,
        content_type="text/html; charset=ISO-8859-1",
        match=[query_param_subset_matcher({"numeroRegistro": numero_registro})],
    )


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_formulario_que_nao_e_o_da_busca_levanta(mocker):
    """O GET do formulário, de onde saem os códigos dos filtros, devolve a lista de outra busca."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET,
        FORM_URL,
        body=load_sample_bytes("tjmg", "cjsg/results_normal_page_01.html"),
        status=200,
        content_type="text/html; charset=ISO-8859-1",
    )

    with pytest.raises(PaginaInesperadaError, match="TJMG formulário de busca") as erro:
        jus.scraper("tjmg").cjsg(
            "dano moral", paginas=1, relator="Newton Teixeira Carvalho", tamanho_pagina=TAMANHO_DOS_SAMPLES
        )

    assert str(erro.value) == (
        f"TJMG formulário de busca: a resposta de {FORM_URL} não é o formulário de busca de acórdãos: os códigos "
        "dos filtros saem dele."
    )
    assert erro.value.url == FORM_URL
    assert len(responses.calls) == 1


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_pagina_1_com_acordaos_sem_o_total_levanta(mocker):
    """Sample real da página 1 sem ``totalLinhas``: antes, o total valia 0 e a busca saía vazia."""
    mocker.patch("time.sleep")
    add_sessao()
    corpo = re.sub(r"totalLinhas=\d+", "", _sample("results_normal_page_01.html"))
    assert "totalLinhas" not in corpo
    _add_search(corpo, "1")

    with pytest.raises(PaginaInesperadaError, match="não traz a contagem de resultados"):
        jus.scraper("tjmg").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_pagina_1_que_e_o_formulario_levanta(mocker):
    """A busca devolve o formulário, sem lista nem aviso: antes, saía como busca vazia."""
    mocker.patch("time.sleep")
    add_sessao()
    _add_search(_sample("form_acordao.html"), "1")

    with pytest.raises(PaginaInesperadaError, match="não é a lista de acórdãos"):
        jus.scraper("tjmg").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)


@pytest.mark.parametrize(
    ("pagina_2", "mensagem"),
    [
        # O formulário no lugar da página 2 (sessão perdida sem o 401).
        ("form_acordao.html", "a resposta não é uma página de resultados"),
        # O aviso de nenhum resultado, dentro do total de 191 páginas.
        ("no_results.html", "deveria trazer acórdãos"),
        # A página 1 de novo: o portal ignorou ``numeroRegistro``.
        ("results_normal_page_01.html", "repete os itens da página 1"),
    ],
)
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_pagina_2_reprovada_guarda_a_pagina_1(mocker, pagina_2, mensagem):
    """A página 2 que não passa na conferência é uma falha como a HTTP: a 1 fica no parcial."""
    mocker.patch("time.sleep")
    add_sessao()
    _add_search(_sample("results_normal_page_01.html"), "1")
    _add_search(_sample(pagina_2), "11")

    with pytest.raises(ColetaParcialError) as exc_info:
        jus.scraper("tjmg").cjsg("dano moral", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(exc_info.value.resultado) == 10
    causa = exc_info.value.__cause__
    assert isinstance(causa, PaginaInesperadaError)
    assert mensagem in str(causa)
    assert causa.pagina == 2


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_lista_acima_do_teto_medido_que_o_portal_listou_e_baixada(mocker):
    """O teto de 5.000 é medido entre os dois lados; a lista que o portal entregou acima dele sai, sem ``ValueError``.

    Só a página "muitos resultados" é a recusa (``test_cjsg_busca_sem_lista_contract.py``).
    """
    mocker.patch("time.sleep")
    add_sessao()
    corpo = re.sub(r"totalLinhas=\d+", "totalLinhas=5010", _sample("results_normal_page_01.html"))
    _add_search(corpo, "1")

    df = jus.scraper("tjmg").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == 10
