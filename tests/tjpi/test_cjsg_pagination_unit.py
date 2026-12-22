"""Testes unitários da contagem de páginas do TJPI.

O total vem da contagem "de um total de N jurisprudência(s)" (ou "Exibindo N
jurisprudência(s)" em página única), dividida pelas 25 linhas por página, e
os links de última página (``»``) da página inteira são conferidos contra
ela. Os casos sintéticos partem do sample real e mudam só o trecho em teste.
"""
from __future__ import annotations

import re

import pytest

from juscraper.courts.tjpi.download import _contagem, _jurisprudencias
from juscraper.utils.pagination import Contagem
from tests._helpers import load_sample, trocar, trocar_a_primeira

# Link de última página exatamente como aparece no sample real da busca
# "dano moral": 137865 resultados em páginas de 25 dão 5515 páginas.
_LINK_ULTIMA = '<a class="page-link" href="/jurisprudences/search?page=5515&amp;q=dano+moral">&raquo;</a>'
_CONTAGEM = "de um total de <b>137865</b> jurisprudência(s)"


def _sample(name: str) -> str:
    return load_sample("tjpi", f"cjsg/{name}")


def _link_ultima(page: str) -> str:
    return f'<a class="page-link" href="/jurisprudences/search?page={page}&amp;q=dano+moral">&raquo;</a>'


def _primeira_pagina() -> str:
    return _sample("results_normal_page_01.html")


def _troca_link(html: str, substituto: str) -> str:
    """Troca os dois links ``»`` do sample real, um em cada paginador."""
    return trocar(html, _LINK_ULTIMA, substituto, vezes=2)


def _so_no_de_cima(html: str, substituto: str) -> str:
    """Troca só o link ``»`` do paginador de cima; o de baixo fica."""
    assert html.count(_LINK_ULTIMA) == 2
    return html.replace(_LINK_ULTIMA, substituto, 1)


def _primeira_pagina_com(substituto: str) -> str:
    return _troca_link(_primeira_pagina(), substituto)


def _paginador_renomeado(html: str) -> str:
    """Tira os links do alcance de ``ul.pagination``, como numa troca de tema."""
    return trocar(html, 'class="pagination', 'class="pager', vezes=2)


def _sem_contagem(html: str) -> str:
    return trocar(html, _CONTAGEM, "", vezes=2)


def _rotulo_com_espaco(link: str) -> str:
    """Põe espaço e quebra de linha em volta do ``»``, como um template reindentado."""
    assert link.count("&raquo;") == 1
    return link.replace("&raquo;", "\n  &raquo; \n")


@pytest.mark.parametrize(
    ("sample_name", "expected"),
    [
        ("results_normal_page_01.html", 5515),
        # Na página 2 o paginador ganha « e ‹ (sem ``page=``); total igual.
        ("results_normal_page_02.html", 5515),
        # "Exibindo 5 jurisprudência(s)", sem paginador.
        ("single_page.html", 1),
        # "Sem resultados para: ...".
        ("no_results.html", 1),
    ],
)
def test_contagem_samples(sample_name: str, expected: int):
    assert _contagem(_sample(sample_name)).n_pags == expected


@pytest.mark.parametrize(
    "variante",
    [
        pytest.param(_paginador_renomeado, id="ul-pagination-renomeado"),
        pytest.param(
            # Tema padrão do Kaminari: o » vem como "Last »" dentro de span.last.
            lambda html: _troca_link(
                html,
                '<span class="last"><a href="/jurisprudences/search?page=5515&amp;q=dano+moral">'
                "Last &raquo;</a></span>",
            ),
            id="tema-kaminari",
        ),
        pytest.param(lambda html: _troca_link(html, ""), id="sem-link-ultima"),
        pytest.param(lambda html: _so_no_de_cima(html, ""), id="um-paginador-sem-link-ultima"),
        pytest.param(
            lambda html: trocar(html, 'class="pb-3"', 'class="mb-3"', vezes=2), id="div-da-contagem-renomeado"
        ),
        pytest.param(lambda html: _troca_link(html, _rotulo_com_espaco(_LINK_ULTIMA)), id="espaco-em-volta-do-link"),
        pytest.param(lambda html: _troca_link(html, _LINK_ULTIMA + _LINK_ULTIMA), id="dois-links-iguais"),
        pytest.param(lambda html: trocar(html, "137865", "137.865", vezes=2), id="contagem-com-separador-de-milhar"),
    ],
)
def test_contagem_markup_alterado_continua_lendo_a_contagem(variante):
    """Paginador renomeado ou » sumido não pode virar 1: a contagem continua na página."""
    esperada = Contagem(n_pags=5515, n_resultados=137865, resultados_por_pagina=25)
    assert _contagem(variante(_primeira_pagina())) == esperada


@pytest.mark.parametrize(
    ("html", "mensagem"),
    [
        pytest.param(
            lambda: _so_no_de_cima(_primeira_pagina(), _link_ultima("7")),
            r"^TJPI: o link de última página aponta \[7\]",
            id="paginadores-discordam",
        ),
        pytest.param(
            # O primeiro » de cada paginador traz 5515; o segundo, com 7, tem que pesar.
            lambda: _primeira_pagina_com(_LINK_ULTIMA + _link_ultima("7")),
            r"aponta \[7\]",
            id="dois-links-discordantes-no-mesmo-paginador",
        ),
        pytest.param(
            # Com espaço em volta, o rótulo ainda é »: só o 7 prova que o link foi lido,
            # porque o 5515 do caso análogo de markup alterado sai da contagem.
            lambda: _primeira_pagina_com(_rotulo_com_espaco(_link_ultima("7"))),
            r"aponta \[7\]",
            id="link-discordante-com-espaco-em-volta",
        ),
        pytest.param(
            # Fora de ``ul.pagination`` o » continua na conferência.
            lambda: _paginador_renomeado(_primeira_pagina_com(_link_ultima("7"))),
            r"aponta \[7\]",
            id="link-discordante-com-paginador-renomeado",
        ),
        pytest.param(
            # » com page=1 e › apontando para a página 2: markup inconsistente.
            lambda: _primeira_pagina_com(_link_ultima("1")),
            r"aponta \[1\]",
            id="link-ultima-com-page-1",
        ),
        pytest.param(
            lambda: _primeira_pagina_com('<a class="page-link" href="/jurisprudences/search?q=dano+moral">&raquo;</a>'),
            # O tribunal, o link lido e o valor vazio de ``page`` na mensagem.
            re.escape(
                "TJPI: link » '/jurisprudences/search?q=dano+moral' sem número de página válido (inteiro >= 1): ''"
            ),
            id="link-ultima-sem-page",
        ),
        pytest.param(lambda: _primeira_pagina_com(_link_ultima("0")), "número de página válido", id="page-zero"),
        pytest.param(lambda: _primeira_pagina_com(_link_ultima("²")), "número de página válido", id="digito-unicode"),
        pytest.param(
            lambda: _primeira_pagina_com(_link_ultima("５５１５")),
            "número de página válido",
            id="digitos-largura-total",
        ),
        pytest.param(lambda: _sem_contagem(_primeira_pagina()), "não traz a contagem", id="sem-contagem"),
        pytest.param(
            lambda: _paginador_renomeado(_sem_contagem(_primeira_pagina())),
            "não traz a contagem",
            id="sem-contagem-e-paginador-renomeado",
        ),
        pytest.param(
            lambda: "<html><body><p>conteudo sem paginacao</p></body></html>",
            "não traz a contagem",
            id="pagina-sem-contagem-nem-paginador",
        ),
    ],
)
def test_contagem_levanta_quando_nao_fixa_o_total(html, mensagem: str):
    """Sem contagem, ou com » que não bate com ela: levanta em vez de estimar."""
    with pytest.raises(ValueError, match=mensagem):
        _contagem(html())


def _com_texto_na_ementa(html: str, texto: str) -> str:
    """Insere ``texto`` no começo da primeira ementa (``div.text-justify``) do sample."""
    return trocar_a_primeira(html, '<div class="text-justify">', f'<div class="text-justify">{texto} ')


def _sem_rotulo(html: str) -> str:
    """Tira a contagem e renomeia o div do rótulo, para a cascata cair no HTML bruto."""
    return trocar(_sem_contagem(html), 'class="pb-3"', 'class="mb-3"', vezes=2)


def test_contagem_em_ementa_nao_vira_contagem_no_fallback():
    """Sem o rótulo, a cascata lê o HTML bruto; "de um total de N jurisprudência(s)" numa ementa não conta."""
    html = _sem_rotulo(_primeira_pagina())
    html = _com_texto_na_ementa(html, "de um total de 40 jurisprudência(s)")
    with pytest.raises(ValueError, match="não traz a contagem"):
        _contagem(html)


def test_contagem_pagina_unica_com_contagem_inteira_na_ementa_continua_um():
    """A ementa traz uma contagem que a regex de várias páginas aceita; só o seletor a deixa de fora.

    O contêiner da página também tem a classe ``pb-3`` e vem antes do rótulo.
    Um seletor que o casasse leria os 40 da ementa e daria 2 páginas.
    """
    html = _com_texto_na_ementa(_sample("single_page.html"), "Exibindo 1 - 25 de um total de 40 jurisprudência(s)")
    assert _contagem(html).n_pags == 1


# Ementas com o aviso de busca vazia fora do contêiner dele: parecido (sem a
# caixa nem os dois-pontos), literal no meio do texto e literal abrindo o nó de
# texto, que a regra antiga ("o nó de texto começa com o marcador") aceitava.
_EMENTAS_COM_MARCADOR = [
    pytest.param("as diligências restaram sem resultados para a localização de bens", id="texto-parecido"),
    pytest.param("Certidão negativa. Sem resultados para: bens penhoráveis", id="marcador-no-meio"),
    pytest.param("Sem resultados para: bens penhoráveis, conforme certidão", id="marcador-abre-a-ementa"),
]


@pytest.mark.parametrize("sem_link", [False, True], ids=["com-link-ultima", "sem-link-ultima"])
@pytest.mark.parametrize("texto", _EMENTAS_COM_MARCADOR)
def test_contagem_sem_resultados_na_ementa_nao_zera_a_contagem(texto: str, *, sem_link: bool):
    """Com a contagem na página, o marcador de busca vazia numa ementa não é consultado."""
    html = _com_texto_na_ementa(_primeira_pagina(), texto)
    if sem_link:
        html = _troca_link(html, "")
    assert _contagem(html).n_pags == 5515


@pytest.mark.parametrize("texto", _EMENTAS_COM_MARCADOR)
def test_contagem_sem_resultados_na_ementa_sem_contagem_nem_link_levanta(texto: str):
    """Sem contagem nem », o marcador só vale no contêiner do aviso, mesmo abrindo o texto da ementa."""
    html = _troca_link(_sem_rotulo(_primeira_pagina()), "")
    html = _com_texto_na_ementa(html, texto)
    with pytest.raises(ValueError, match="não traz a contagem"):
        _contagem(html)


def test_jurisprudencias_sem_contagem_com_o_aviso_numa_ementa_nao_conta_zero():
    """A página 2 sem a contagem, com "Sem resultados para:" numa ementa, não é a busca vazia.

    Antes, o marcador valia em qualquer lugar do HTML, e a página contava 0
    jurisprudências em vez de ``None`` (resposta fora do formato).
    """
    html = _sem_rotulo(_sample("results_normal_page_02.html"))
    html = _com_texto_na_ementa(html, "Sem resultados para: bens penhoráveis, conforme certidão")
    assert _jurisprudencias(html) is None


def test_jurisprudencias_busca_vazia_conta_zero():
    assert _jurisprudencias(_sample("no_results.html")) == (0, [])
