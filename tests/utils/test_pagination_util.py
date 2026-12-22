"""Testes dos utils de paginação.

``extract_count_with_cascade`` (refs #87), ``resolve_total_pages``, ``exigir_pagina_cheia``,
``exigir_avanco_do_cursor`` e ``parse_page_number``.
"""
from __future__ import annotations

import re
from dataclasses import replace
from typing import assert_type

import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.core.html import css_first, css_select, parse_html
from juscraper.schemas import PaginasMixin
from juscraper.utils.pagination import (
    AvisoVazio,
    Contagem,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    descrever_paginas,
    exigir_avanco_do_cursor,
    exigir_pagina_cheia,
    extract_count_with_cascade,
    maior_pagina,
    menor_pagina,
    pagina_pedida,
    paginas_no_intervalo,
    paginas_restantes,
    paginas_unicas,
    parse_page_number,
    recusar_alem_do_teto,
    resolve_total_pages,
    selecao_de_paginas,
)
from juscraper.utils.pagination.laco import OpcoesDoLaco
from tests._helpers import com_nota, relogio_do_intervalo

P = selecao_de_paginas


@pytest.mark.parametrize(("validas", "inicial", "esperadas"), [
    ([3, 1, 2], 1, [3, 2]),
    ([4, 2], 1, [4, 2]),
    ([4, 2], 2, [4]),
    ([1], 1, []),
    ([], 1, []),
])
def test_download_em_arquivos_preserva_ordem_sem_repetir_a_inicial(validas, inicial, esperadas):
    assert list(paginas_restantes(validas, inicial, descricao=None)) == esperadas


def test_selector_and_regex_match():
    html = """
    <html><body>
      <td class="totalResultados"><b>45</b> resultados encontrados</td>
    </body></html>
    """
    assert extract_count_with_cascade(
        html,
        css_selectors=("td.totalResultados",),
        regex_patterns=(re.compile(r"(\d+)\s*resultados?", re.IGNORECASE),),
    ) == 45


def test_selector_miss_nao_le_o_html_bruto():
    """Com seletores, as regex não rodam no HTML inteiro, onde estão as ementas."""
    html = "<html><body><p>Contrato de compra e venda (fevereiro de 2009).</p></body></html>"
    assert extract_count_with_cascade(
        html,
        css_selectors=("span.ui-paginator-current",),
        regex_patterns=(re.compile(r"de\s+(\d+)\)"),),
    ) is None


def test_selector_miss_falls_back_to_raw_html_com_fallback_html():
    html = "<html><body><span>120 documentos encontrados</span></body></html>"
    assert extract_count_with_cascade(
        html,
        css_selectors=("td.totalResultados",),
        regex_patterns=(re.compile(r"(\d+)\s+documentos\s+encontrados",),),
        fallback_html=True,
    ) == 120


def test_sem_seletores_html_bruto_so_com_fallback_html():
    html = "<html><body><span>120 documentos encontrados</span></body></html>"
    regex = (re.compile(r"(\d+)\s+documentos\s+encontrados"),)
    assert extract_count_with_cascade(html, regex_patterns=regex) is None
    assert extract_count_with_cascade(html, regex_patterns=regex, fallback_html=True) == 120


def test_tag_restringe_a_cascata_ao_trecho():
    """Com uma ``Tag``, seletores, regex e marcadores de zero só veem o trecho."""
    doc = parse_html(
        "<div id='a'><span class='n'>45 resultados</span></div>"
        "<div id='b'>Nenhum documento encontrado; 99 resultados</div>",
    )
    regex = (re.compile(r"(\d+)\s*resultados?"),)
    trecho = css_first(doc, "#a")
    assert trecho is not None

    assert extract_count_with_cascade(trecho, css_selectors=("span.n",), regex_patterns=regex) == 45
    assert extract_count_with_cascade(
        trecho, css_selectors=("td.ausente",), regex_patterns=regex, fallback_html=True
    ) == 45
    aviso = AvisoVazio(("div",), ("nenhum documento",))
    ausente = ("td.ausente",)
    assert extract_count_with_cascade(trecho, css_selectors=ausente, regex_patterns=regex, aviso_vazio=aviso) is None
    assert extract_count_with_cascade(doc, css_selectors=("span.n",), regex_patterns=regex, aviso_vazio=aviso) == 45
    assert extract_count_with_cascade(doc, css_selectors=ausente, regex_patterns=regex, aviso_vazio=aviso) == 0


def test_contagem_achada_vence_o_marcador_de_zero():
    """Uma ementa que cita o marcador não zera a contagem que a cascata achou."""
    html = """
    <html><body>
      <span class="total">pagina 1 de 5</span>
      <p>Ementa: nenhum resultado foi encontrado nas buscas de bens.</p>
    </body></html>
    """
    assert extract_count_with_cascade(
        html,
        css_selectors=("span.total",),
        regex_patterns=(re.compile(r"de\s+(\d+)"),),
        aviso_vazio=AvisoVazio(("p",), ("nenhum resultado",)),
    ) == 5


def test_aviso_vazio_vale_quando_a_cascata_nao_acha_contagem():
    html = """
    <html><body>
      <div class="aviso">Nenhum resultado foi encontrado</div>
      <span class="total"></span>
    </body></html>
    """
    assert extract_count_with_cascade(
        html,
        css_selectors=("span.total",),
        regex_patterns=(re.compile(r"de\s+(\d+)"),),
        aviso_vazio=AvisoVazio(("div.aviso",), ("nenhum resultado",)),
    ) == 0


def test_aviso_vazio_fora_dos_seletores_nao_zera():
    """Sem contagem, a ementa que cita o marcador fora do contêiner do aviso não vira 0."""
    html = """
    <html><body>
      <div class="aviso"></div>
      <p class="ementa">Nenhum resultado foi encontrado nas buscas de bens.</p>
    </body></html>
    """
    assert extract_count_with_cascade(
        html,
        css_selectors=("span.total",),
        regex_patterns=(re.compile(r"de\s+(\d+)"),),
        aviso_vazio=AvisoVazio(("div.aviso", "td.aviso"), ("nenhum resultado",)),
    ) is None


def test_number_with_dots_is_normalized():
    html = "<td class='total'>1.234 resultados</td>"
    assert extract_count_with_cascade(
        html,
        css_selectors=("td.total",),
        regex_patterns=(re.compile(r"(\d[\d.]*)\s+resultados"),),
    ) == 1234


def test_first_selector_miss_second_match():
    html = """
    <html><body>
      <span class="total"></span>
      <div id="contagem">95 resultados</div>
    </body></html>
    """
    assert extract_count_with_cascade(
        html,
        css_selectors=("span.total", "#contagem"),
        regex_patterns=(re.compile(r"(\d+)\s+resultados"),),
    ) == 95


def test_first_regex_miss_second_match():
    html = "<td class='paginacao'>de 7 paginas</td>"
    assert extract_count_with_cascade(
        html,
        css_selectors=("td.paginacao",),
        regex_patterns=(
            re.compile(r"(\d+)\s+resultados"),
            re.compile(r"de\s+(\d+)\s+pagina"),
        ),
    ) == 7


def test_regex_without_groups_uses_group_zero():
    html = "<td class='total'>contagem 42</td>"
    assert extract_count_with_cascade(
        html,
        css_selectors=("td.total",),
        regex_patterns=(re.compile(r"\d+"),),
    ) == 42


def test_aviso_vazio_sem_diferenca_de_maiusculas_e_em_qualquer_seletor():
    html = "<body><div class='a'>outro aviso</div><p>NENHUM RESULTADO</p><span>sem paginas</span></body>"
    assert extract_count_with_cascade(
        html,
        regex_patterns=(re.compile(r"(\d+)\s+pagina"),),
        aviso_vazio=AvisoVazio(("div.a", "p"), ("nao achado", "Nenhum Resultado")),
    ) == 0


def test_first_uses_first_numeric_group_across_optional_groups():
    html = "<div class='counter'>pages: 27</div>"

    assert extract_count_with_cascade(
        html,
        css_selectors=("div.counter",),
        regex_patterns=(re.compile(r"(?:results:\s*(\d+)|pages:\s*(\d+))"),),
    ) == 27


def test_first_ignores_later_numeric_groups_in_same_match():
    html = "<div class='counter'>page 4 of 90</div>"

    assert extract_count_with_cascade(
        html,
        css_selectors=("div.counter",),
        regex_patterns=(re.compile(r"page\s+(\d+)\s+of\s+(\d+)"),),
    ) == 4


def test_empty_selector_candidates_fall_back_to_raw_html():
    html = "<span class='empty'> </span><meta data-total='77'>"

    assert extract_count_with_cascade(
        html,
        css_selectors=("span.empty",),
        regex_patterns=(re.compile(r"data-total=['\"](\d+)"),),
        fallback_html=True,
    ) == 77
    assert extract_count_with_cascade(
        html,
        css_selectors=("span.empty",),
        regex_patterns=(re.compile(r"data-total=['\"](\d+)"),),
    ) is None


def test_first_preserves_selector_and_element_order_while_skipping_empty():
    html = """
    <span class="primary"> </span>
    <span class="primary">12 resultados</span>
    <span class="primary">14 resultados</span>
    <span class="secondary">99 resultados</span>
    """

    assert extract_count_with_cascade(
        html,
        css_selectors=("span.primary", "span.secondary"),
        regex_patterns=(re.compile(r"(\d+)\s+resultados"),),
    ) == 12


def test_number_with_comma_is_normalized():
    html = "<span class='total'>1,234 resultados</span>"

    assert extract_count_with_cascade(
        html,
        css_selectors=("span.total",),
        regex_patterns=(re.compile(r"(\d[\d.,]*)\s+resultados"),),
    ) == 1234


def test_first_tries_every_regex_on_a_candidate_before_the_next_candidate():
    html = "<span class='a'>7 docs</span><span class='b'>total 9</span>"

    assert extract_count_with_cascade(
        html,
        css_selectors=("span.a", "span.b"),
        regex_patterns=(re.compile(r"total (\d+)"), re.compile(r"(\d+) docs")),
    ) == 7


def test_first_skips_match_without_number_and_tries_next_regex():
    # Um grupo como ``([\d.]+)`` pode capturar so ``"."``, que nao vira
    # numero; a cascata tem de seguir para a proxima regex em vez de
    # devolver ``None`` na primeira que casou.
    html = "<span class='t'>total: . / 5 resultados</span>"

    assert extract_count_with_cascade(
        html,
        css_selectors=("span.t",),
        regex_patterns=(
            re.compile(r"total:\s*([\d.]+)"),
            re.compile(r"(\d+)\s+resultados"),
        ),
    ) == 5


@pytest.mark.parametrize(
    ("n_resultados", "esperado"),
    [(0, 1), (1, 1), (50, 1), (51, 2), (4795, 96), (410614, 8213)],
)
def test_resolve_total_pages_arredonda_para_cima(n_resultados, esperado):
    assert resolve_total_pages(n_resultados, resultados_por_pagina=50, tribunal="TJXX") == esperado


def test_resolve_total_pages_link_que_bate_e_aceito():
    assert resolve_total_pages(4795, resultados_por_pagina=50, totais_links={96}, tribunal="TJXX") == 96


@pytest.mark.parametrize("totais_links", [{480}, {1}, {96, 97}])
def test_resolve_total_pages_link_divergente_levanta(totais_links):
    with pytest.raises(ValueError, match="TJXX: o link de última página aponta"):
        resolve_total_pages(4795, resultados_por_pagina=50, totais_links=totais_links, tribunal="TJXX")


@pytest.mark.parametrize(("n_resultados", "n_pags"), [(0, 1), (50, 1), (51, 2), (4795, 96)])
def test_contagem_pelos_resultados_guarda_o_total_e_deriva_as_paginas(n_resultados, n_pags):
    contagem = contagem_pelos_resultados(
        n_resultados, resultados_por_pagina=50, totais_links={n_pags}, tribunal="TJXX", n_linhas=0
    )
    assert contagem == Contagem(n_pags=n_pags, n_resultados=n_resultados, resultados_por_pagina=50)


def test_contagem_pelos_resultados_tipa_o_total_como_int():
    """O ``None`` levanta antes: o total sai como ``int`` para o mypy, sem ``cast`` em quem o usa."""
    contagem = contagem_pelos_resultados(25, resultados_por_pagina=10, tribunal="TJXX")
    assert assert_type(contagem.n_resultados, int) == 25  # o hook mypy recusa se o tipo voltar a ``int | None``


@pytest.mark.parametrize(
    ("n_resultados", "argumentos", "mensagem"),
    [
        (None, {}, "não traz a contagem"),
        (4795, {"totais_links": {95}}, "aponta"),
        (3, {"n_linhas": 4}, "a contagem diz 3"),
    ],
)
def test_contagem_pelos_resultados_levanta_como_resolve_total_pages(n_resultados, argumentos, mensagem):
    with pytest.raises(PaginaInesperadaError, match=mensagem) as erro:
        contagem_pelos_resultados(n_resultados, resultados_por_pagina=50, tribunal="TJXX", **argumentos)
    assert (erro.value.tribunal, erro.value.etapa) == ("TJXX", "contagem")


def test_resolve_total_pages_sem_contagem_levanta_mesmo_com_link():
    with pytest.raises(ValueError, match="TJXX: a página lida não traz a contagem"):
        resolve_total_pages(None, resultados_por_pagina=50, totais_links={96}, tribunal="TJXX")


@pytest.mark.parametrize(("n_pags", "n_linhas"), [(1, 7), (1, 0), (1, None), (5, 20)])
def test_exigir_pagina_cheia_aceita_pagina_unica_e_primeira_cheia(n_pags, n_linhas):
    """Busca de página única não é conferida; a de várias passa com a primeira cheia."""
    exigir_pagina_cheia(n_pags, n_linhas, resultados_por_pagina=20, tribunal="TJXX")


@pytest.mark.parametrize(
    ("n_linhas", "trecho"),
    [(10, "traz 10 linha"), (100, "traz 100 linha"), (0, "traz 0 linha"), (None, "não é página de resultados")],
)
def test_exigir_pagina_cheia_levanta_com_outro_tamanho(n_linhas, trecho):
    """10 linhas (TJAM) ou 100 (TJMS) numa conta de 20 por página: o total de páginas estaria errado."""
    with pytest.raises(PaginaInesperadaError, match=f"5 páginas de 20, mas a primeira {trecho}") as erro:
        exigir_pagina_cheia(5, n_linhas, resultados_por_pagina=20, tribunal="TJXX")
    assert (erro.value.tribunal, erro.value.etapa) == ("TJXX", "contagem")


@pytest.mark.parametrize(
    ("atual", "seguinte", "crescente"),
    [
        (None, ["a"], False),  # primeira página: nada a comparar
        (["a"], None, False),  # fim da busca
        (["a"], ["b"], False),
        (["b"], ["a"], False),  # sem ``crescente``, só o cursor igual levanta
        ([1, "x"], (2, "y"), True),  # lista e tupla comparam pelos valores
        (["b"], [None], True),  # ``None`` não se compara com ``str``: só a igualdade vale
    ],
)
def test_exigir_avanco_do_cursor_aceita_cursor_que_avanca(atual, seguinte, crescente):
    exigir_avanco_do_cursor(atual, seguinte, tribunal="XX", pagina=2, crescente=crescente)


@pytest.mark.parametrize(
    ("atual", "seguinte", "crescente", "trecho"),
    [
        (["a", 1], ["a", 1], False, "mesmo cursor da requisição"),
        (["a", 1], ("a", 1), True, "mesmo cursor da requisição"),
        (["m"], ["c"], True, r"cursor anterior ao da requisição \(\['m'\]\)"),
    ],
)
def test_exigir_avanco_do_cursor_levanta_cursor_parado(atual, seguinte, crescente, trecho):
    """O portal que ignora o cursor devolve a mesma página (cursor igual) ou volta ao início (cursor anterior)."""
    with pytest.raises(PaginaInesperadaError, match=trecho) as erro:
        exigir_avanco_do_cursor(atual, seguinte, tribunal="XX", pagina=3, crescente=crescente)
    assert (erro.value.tribunal, erro.value.etapa, erro.value.pagina) == ("XX", "paginação", 3)


@pytest.mark.parametrize("valor", ["1", "5515"])
def test_parse_page_number_aceita_digitos_ascii(valor):
    assert parse_page_number(valor, tribunal="TJXX", origem="link") == int(valor)


@pytest.mark.parametrize("valor", ["", "0", "00", "-1", "²", "５５１５", " 12", "12\n", "1.0"])
def test_parse_page_number_rejeita(valor):
    with pytest.raises(ValueError, match="TJXX: link sem número de página válido"):
        parse_page_number(valor, tribunal="TJXX", origem="link")


def test_paginas_no_intervalo_mantem_a_ordem_e_avisa_as_de_fora(caplog):
    with caplog.at_level("WARNING", logger="juscraper.tjxx"):
        assert paginas_no_intervalo(P([3, 0, 1, 5, 2]), 3, tribunal="TJXX") == [3, 1, 2]

    # O aviso sai no logger do tribunal, como antes do helper, numa linha só.
    assert [(r.name, r.getMessage()) for r in caplog.records] == [
        ("juscraper.tjxx", "TJXX: páginas 0, 5 fora do intervalo 1-3"),
    ]


def test_paginas_no_intervalo_tira_repetidas_preservando_a_ordem(caplog):
    with caplog.at_level("WARNING", logger="juscraper.tjxx"):
        assert paginas_no_intervalo(P([2, 1, 2, 9, 1, 9]), 3, tribunal="TJXX") == [2, 1]

    assert [r.getMessage() for r in caplog.records] == ["TJXX: página 9 fora do intervalo 1-3"]


def test_paginas_no_intervalo_resume_muitas_paginas_de_fora_num_aviso(caplog):
    # ``paginas=1000`` (``range(1, 1001)``) numa busca de 7 páginas.
    with caplog.at_level("WARNING", logger="juscraper.tjxx"):
        assert paginas_no_intervalo(P(range(1, 1001)), 7, tribunal="TJXX") == list(range(1, 8))

    assert [r.getMessage() for r in caplog.records] == [
        "TJXX: páginas 8, 9, 10, 11, 12 e mais 988 fora do intervalo 1-7",
    ]


def test_paginas_no_intervalo_resume_lista_com_muitas_de_fora(caplog):
    with caplog.at_level("WARNING", logger="juscraper.tjxx"):
        assert paginas_no_intervalo(P([9, 0, 2, 8, 7, 6, 5, 9, 4]), 3, tribunal="TJXX") == [2]

    assert [r.getMessage() for r in caplog.records] == [
        "TJXX: páginas 9, 0, 8, 7, 6 e mais 2 fora do intervalo 1-3",
    ]


def test_paginas_no_intervalo_corta_range_sem_percorrer(caplog):
    # Como no ``PaginasMixin``: um range enorme não é percorrido página a página.
    with caplog.at_level("WARNING", logger="juscraper.tjxx"):
        assert paginas_no_intervalo(P(range(-1, 10**12, 3)), 9, tribunal="TJXX") == [2, 5, 8]

    assert [r.getMessage() for r in caplog.records] == [
        f"TJXX: páginas -1, 11, 14, 17, 20 e mais {len(range(-1, 10**12, 3)) - 3 - 5} fora do intervalo 1-9",
    ]


def test_paginas_no_intervalo_aceita_range_e_devolve_lista_vazia_sem_validas():
    assert paginas_no_intervalo(P(range(1, 4)), 3, tribunal="TJXX") == [1, 2, 3]
    assert paginas_no_intervalo(P(range(4, 6)), 3, tribunal="TJXX") == []


def test_paginas_no_intervalo_busca_vazia_nao_avisa(caplog):
    with caplog.at_level("WARNING", logger="juscraper.tjxx"):
        assert paginas_no_intervalo(P([1, 3]), 0, tribunal="TJXX") == []
    assert not caplog.records


def test_paginas_no_intervalo_sem_paginas_pedidas_devolve_todas():
    assert paginas_no_intervalo(P(None), 3, tribunal="TJXX") == [1, 2, 3]


@pytest.mark.parametrize(
    ("paginas", "menor", "maior"),
    [([3, 1, 5, 1], 1, 5), (range(2, 10**12, 3), 2, 10**12 - 2), (range(9, 0, -4), 1, 9), ([7], 7, 7)],
)
def test_menor_e_maior_pagina_sem_percorrer_range(paginas, menor, maior):
    assert (menor_pagina(P(paginas)), maior_pagina(P(paginas))) == (menor, maior)


def test_paginas_unicas_tira_repetidas_na_ordem_pedida():
    assert paginas_unicas(P([3, 1, 3, 2, 1])) == [3, 1, 2]


def test_paginas_unicas_devolve_range_sem_percorrer():
    paginas = range(1, 10**12, 2)
    assert paginas_unicas(P(paginas)) is paginas


def _baixar_com(paginas, n_pags, falhas=(), ler_parcial=pd.DataFrame, nota=None, **kwargs):
    """``baixar_paginas_pedidas`` sobre páginas que são o próprio número; ``falhas`` levantam, com ``nota``."""
    pedidas: list[int] = []

    def buscar(pagina: int) -> int:
        pedidas.append(pagina)
        if pagina in falhas:
            raise com_nota(ConnectionError(f"página {pagina}"), nota)
        return pagina

    return pedidas, baixar_paginas_pedidas(
        P(paginas),
        buscar,
        lambda _first: Contagem(n_pags=n_pags, n_resultados=None),
        replace(OpcoesDoLaco(tribunal="TJXX", ler_parcial=ler_parcial, sleep_time=0), **kwargs),
    )


class TestBaixarPaginasPedidas:
    """``baixar_paginas_pedidas``: ordem das requisições e do retorno, e espera entre pedidos."""

    @staticmethod
    def _baixar(paginas, n_pags=5, **kwargs):
        return _baixar_com(paginas, n_pags, **kwargs)

    def test_todas_as_paginas_na_ordem(self):
        assert self._baixar(None, n_pags=3) == ([1, 2, 3], [1, 2, 3])

    def test_menor_primeiro_e_retorno_na_ordem_pedida(self):
        assert self._baixar([4, 2, 4, 9]) == ([2, 4], [4, 2])

    def test_espera_antes_de_cada_pedido_depois_do_primeiro(self, mocker):
        pausas = relogio_do_intervalo(mocker)
        self._baixar([3, 1, 2], sleep_time=0.5)
        assert pausas == [0.5, 0.5]

    def test_desconta_da_espera_o_tempo_entre_os_pedidos(self, mocker):
        """``sleep_time`` conta do fim de um pedido ao começo do seguinte: ler a página abate da espera."""
        # Fim da 1 em 10.0; a 3 começa em 10.2 e termina em 11.0; a 2 começa em 11.4.
        pausas = relogio_do_intervalo(mocker, 10.0, 10.2, 11.0, 11.4, 12.0)
        self._baixar([3, 1, 2], sleep_time=0.5)
        assert pausas == [pytest.approx(0.3), pytest.approx(0.1)]

    def test_pagina_1_ja_baixada_conta_como_o_pedido_anterior(self, mocker):
        """A página 1 de quem abriu a busca acabou de chegar: a primeira de ``buscar`` espera o intervalo dela."""
        pausas = relogio_do_intervalo(mocker)
        self._baixar([1, 2], pagina_1=1, sleep_time=0.5)
        assert pausas == [0.5]

    def test_sem_sleep_time_nao_espera(self, mocker):
        pausas = relogio_do_intervalo(mocker)
        self._baixar(None)
        assert pausas == []

    @pytest.mark.parametrize(("paginas", "pedidas", "baixadas"), [([3, 1, 2], [3, 2], [3, 1, 2]), ([2], [2], [2])])
    def test_pagina_1_ja_baixada_nao_sai_de_buscar(self, paginas, pedidas, baixadas):
        assert self._baixar(paginas, pagina_1=1) == (pedidas, baixadas)

    def test_pagina_1_ja_baixada_corta_a_menor_alem_do_total_sem_requisicao(self, caplog):
        """O portal que abre a busca na página 1 não pede a menor página quando ela passa do total."""
        with caplog.at_level("WARNING", logger="juscraper.tjxx"):
            assert self._baixar([9, 12], n_pags=3, pagina_1=1) == ([], [])
        assert "TJXX: páginas 9, 12 fora do intervalo 1-3" in caplog.text


class TestTeto:
    """``teto``: página além dele é erro antes de pedir; com ``None``, aviso e corte."""

    @pytest.mark.parametrize("paginas", [[1, 4], range(1, 10**9), [4]])
    def test_recusa_pagina_alem_do_teto_sem_requisicao(self, paginas):
        pedidas: list[int] = []
        mensagem = r"TJXX: o portal só entrega as 3 primeiras páginas.*página (4|999999999)\."
        with pytest.raises(ValueError, match=mensagem):
            baixar_paginas_pedidas(
                P(paginas),
                pedidas.append,
                lambda _first: Contagem(n_pags=5, n_resultados=None),
                OpcoesDoLaco(
                    tribunal="TJXX",
                    ler_parcial=pd.DataFrame,
                    sleep_time=0,
                    teto=3,
                ),
            )
        assert pedidas == []

    @pytest.mark.parametrize(
        ("paginas", "baixadas"), [([3, 1], [3, 1]), (range(1, 4), [1, 2, 3]), (range(3, 0, -1), [3, 2, 1])]
    )
    def test_limita_paginas_explicitas_sem_aviso(self, paginas, baixadas, recwarn):
        assert _baixar_com(paginas, 5, teto=3)[1] == baixadas
        assert len(recwarn) == 0

    def test_avisa_quando_baixa_todas(self, recwarn):
        assert _baixar_com(None, 2, teto=3)[1] == [1, 2]
        # No teto exato, todas as páginas da busca cabem: nada a avisar.
        assert _baixar_com(None, 3, teto=3)[1] == [1, 2, 3]
        assert len(recwarn) == 0
        with pytest.warns(UserWarning, match=r"TJXX: a busca tem 5 páginas, e o portal só entrega as 3 primeiras"):
            assert _baixar_com(None, 5, teto=3)[1] == [1, 2, 3]

    def test_teto_1_no_singular(self):
        """O teto de uma página (o eproc do TJSP) não sai "as 1 primeiras páginas"."""
        with pytest.raises(ValueError, match=r"TJXX: o portal só entrega a primeira página de uma busca, e foi pedida"):
            recusar_alem_do_teto(P([2]), 1, tribunal="TJXX")
        with pytest.warns(UserWarning, match=r"TJXX: a busca tem 5 páginas, e o portal só entrega a primeira página;"):
            assert _baixar_com(None, 5, teto=1)[1] == [1]

    def test_recusar_alem_do_teto_aceita_none(self):
        recusar_alem_do_teto(None, 3, tribunal="TJXX")


class TestColetaParcial:
    """``ler_parcial``: a falha com página pedida já baixada vira ``ColetaParcialError``."""

    def test_guarda_as_baixadas_e_diz_as_que_faltam(self):
        with pytest.raises(ColetaParcialError) as erro:
            _baixar_com([1, 2, 3, 4, 5], 5, falhas={3}, ler_parcial=lambda brutos: pd.DataFrame({"pagina": brutos}))
        assert erro.value.resultado["pagina"].tolist() == [1, 2]
        assert isinstance(erro.value.__cause__, ConnectionError)
        assert erro.value.falhas == [(None, None, erro.value.__cause__)]
        assert str(erro.value).startswith("TJXX: a página 3 falhou (ConnectionError('página 3')), e a busca parou.")
        assert "faltam as páginas range(3, 6)" in str(erro.value)

    def test_primeira_requisicao_que_vinha_depois_entra_no_fim(self):
        # A menor (2) sai primeiro, para o total; a 5 falha antes da posição dela na ordem pedida.
        with pytest.raises(ColetaParcialError) as erro:
            _baixar_com([4, 5, 2, 3], 5, falhas={5}, ler_parcial=lambda brutos: pd.DataFrame({"pagina": brutos}))
        assert erro.value.resultado["pagina"].tolist() == [4, 2]
        assert "faltam as páginas [5, 3]" in str(erro.value)

    def test_pagina_1_ja_baixada_entra_no_parcial(self):
        with pytest.raises(ColetaParcialError) as erro:
            _baixar_com([1, 2, 3], 3, falhas={3}, pagina_1=1, ler_parcial=lambda brutos: pd.DataFrame({"p": brutos}))
        assert erro.value.resultado["p"].tolist() == [1, 2]
        assert "faltam as páginas [3]" in str(erro.value)

    def test_leitura_do_parcial_que_falha_nao_esconde_a_falha_da_pagina(self):
        def ler_quebrado(_brutos):
            raise TypeError("item inesperado")

        with pytest.raises(ConnectionError, match="página 3") as erro:
            _baixar_com([1, 2, 3], 3, falhas={3}, ler_parcial=ler_quebrado)
        assert erro.value.__notes__ == [
            ("As 2 página(s) baixadas antes não puderam ser lidas (TypeError('item inesperado')); "
            "essas 2 página(s) não entram no resultado.")
        ]

    def test_nota_do_erro_da_pagina_entra_na_mensagem(self):
        """A nota (como a da pasta que ficou) sai na mensagem, que o ``{exc!r}`` não mostrava."""
        with pytest.raises(ColetaParcialError) as erro:
            _baixar_com([1, 2, 3], 3, falhas={3}, nota="Os arquivos baixados ficaram em /tmp/x.")
        assert "falhou (ConnectionError('página 3') Os arquivos baixados ficaram em /tmp/x), e a busca" in str(
            erro.value
        )

    def test_nota_do_erro_de_leitura_entra_na_nota_da_falha(self):
        def ler_quebrado(_brutos):
            raise com_nota(TypeError("item inesperado"), "cjsg_parse: é o item 1 da lista de páginas brutas.")

        with pytest.raises(ConnectionError) as erro:
            _baixar_com([1, 2, 3], 3, falhas={3}, ler_parcial=ler_quebrado)
        assert "(TypeError('item inesperado') cjsg_parse: é o item 1 da lista" in erro.value.__notes__[0]

    def test_falha_na_primeira_requisicao_sobe_como_veio(self):
        with pytest.raises(ConnectionError):
            _baixar_com([1, 2], 5, falhas={1})

    def test_sem_pagina_pedida_baixada_a_falha_sobe_como_veio(self):
        # A página 1 veio pronta e não foi pedida; a 2 é a primeira pedida e falha: nada a guardar.
        with pytest.raises(ConnectionError):
            _baixar_com([2, 3], 3, falhas={2}, pagina_1=1)

    def test_mensagem_propria(self):
        def mensagem(faltando, n_baixadas, exc):
            return f"{faltando} {n_baixadas} {type(exc).__name__}"

        with pytest.raises(ColetaParcialError, match=r"^\[2, 3\] 1 ConnectionError$"):
            _baixar_com([1, 2, 3], 3, falhas={2}, mensagem_parcial=mensagem)


class TestPaginasOpaca:
    """``Paginas`` só se lê pelos helpers: o laço à mão falha ao rodar."""

    @pytest.mark.parametrize(
        "leitura",
        [list, max, min, len, sorted, set, iter, lambda p: p[0], lambda p: 1 in p, lambda p: p.start, lambda p: [*p]],
    )
    @pytest.mark.parametrize("paginas", [[3, 1], range(1, 4)])
    def test_leitura_a_mao_levanta(self, leitura, paginas):
        with pytest.raises((TypeError, AttributeError)):
            leitura(P(paginas))

    def test_inteiro_vira_range_e_none_continua_none(self):
        assert P(3) == P(range(1, 4))
        assert P(None) is None
        assert P(P([2])) == P([2])
        assert repr(P([3, 1])) == "Paginas([3, 1])"

    def test_paginas_normalizadas_do_schema_e_opaca(self):
        assert PaginasMixin(paginas=2).paginas_normalizadas == P(range(1, 3))
        assert PaginasMixin().paginas_normalizadas is None

    @pytest.mark.parametrize(("paginas", "pagina", "pedida"), [(None, 7, True), ([3, 5], 5, True), ([3, 5], 4, False),
                                                               (range(1, 10**12, 2), 10**11 + 1, True)])
    def test_pagina_pedida(self, paginas, pagina, pedida):
        assert pagina_pedida(P(paginas), pagina) is pedida


@pytest.mark.parametrize(
    ("paginas", "texto"),
    [
        ([3], "[3]"),
        ([3, 4], "[3, 4]"),
        ([3, 4, 5], "range(3, 6)"),
        (list(range(2, 8241)), "range(2, 8241)"),
        ([2, 3, 5, 6], "[2, 3, 5, 6]"),
        ([5, 4, 3], "[5, 4, 3]"),
        ([1, 2, 3, 10**10], "[1, 2, 3, 10000000000]"),
        ([], "[]"),
    ],
)
def test_descrever_paginas_resume_a_sequencia_sem_saltos(paginas, texto):
    assert descrever_paginas(paginas) == texto


@pytest.mark.parametrize("paginas", [[3], [3, 4], list(range(2, 40)), [2, 3, 5, 6]])
def test_descrever_paginas_vale_como_paginas(paginas):
    # O texto da mensagem é o que o usuário cola em ``paginas=``.
    assert list(eval(descrever_paginas(paginas))) == paginas


def test_extract_count_with_cascade_so_regex_no_html_bruto_nao_parseia(mocker):
    """Sem seletor nem aviso, a regex roda no HTML bruto, sem parsear o HTML, com o mesmo resultado."""
    parse = mocker.patch("juscraper.utils.pagination.contagem.parse_html")
    regex = (re.compile(r"\((\d[\d.]*) resultados\)"),)
    html = "<p>(1.234 resultados)</p>"

    assert extract_count_with_cascade(html, regex_patterns=regex, fallback_html=True) == 1234
    assert extract_count_with_cascade(html, regex_patterns=regex) is None  # sem fallback_html, nada a ler
    parse.assert_not_called()


def test_aviso_vazio_presente_so_nos_seletores():
    """``presente`` acha o marcador só nos elementos dos seletores, com HTML ou ``Tag``."""
    aviso = AvisoVazio(("div.tabela td.aviso",), ("Nenhum documento encontrado",))
    html = """
    <div class="tabela"><table>
      <tr id="vazia"><td>A</td><td class="aviso">Nenhum documento encontrado</td></tr>
      <tr id="cheia"><td>B</td><td class="aviso"><a>3 documentos encontrados</a></td></tr>
    </table></div>
    <p>nenhum documento encontrado nos autos</p>
    """
    vazia, cheia = css_select(parse_html(html), "tr")

    assert aviso.presente(html) is True
    assert aviso.presente(vazia) is True
    assert aviso.presente(cheia) is False
    assert aviso.presente("<p>nenhum documento encontrado nos autos</p>") is False
