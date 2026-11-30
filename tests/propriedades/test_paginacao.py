"""Propriedades da paginação: contagem, total de páginas, seleção ``paginas`` e conferência das respostas."""
from __future__ import annotations

import html
import math
import re
from typing import Any

import pytest
from hypothesis import assume, example, given
from hypothesis import strategies as st

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.utils.pagination import (
    AvisoVazio,
    ConferenciaDePaginas,
    contagem_json,
    exigir_avanco_do_cursor,
    extract_count_with_cascade,
    maior_pagina,
    menor_pagina,
    paginas_no_intervalo,
    parse_page_number,
    resolve_total_pages,
    selecao_de_paginas,
)

# Trechos de ementa que já enganaram a contagem: o aviso de busca vazia citado,
# o "N documentos encontrados" de outra coisa e o ano entre parênteses.
_ARMADILHAS = st.sampled_from(
    [
        "nenhum resultado encontrado nos autos",
        "(fevereiro de 2009)",
        "12 documentos encontrados",
        "Documentos encontrados: 3",
        "de 40)",
        "0 resultados",
    ]
)
_EMENTA = st.lists(st.one_of(st.text(max_size=30), _ARMADILHAS), max_size=6).map(" ".join)
_REGEX_CONTAGEM = (re.compile(r"(\d[\d.]*)\s+resultados"), re.compile(r"de\s+(\d+)\)"))
_AVISO = AvisoVazio(seletores=("div.alerta",), marcadores=("nenhum resultado encontrado",))


def _pagina(ementas: list[str], resumo: str) -> str:
    corpo = "".join(f'<div class="ementa">{html.escape(ementa)}</div>' for ementa in ementas)
    return f"<html><body>{corpo}{resumo}</body></html>"


@given(st.lists(_EMENTA, max_size=4), st.integers(min_value=0, max_value=10**6))
def test_contagem_vem_do_resumo_e_nunca_da_ementa(ementas: list[str], total: int) -> None:
    """A contagem é a do resumo da busca, qualquer que seja o texto das ementas da página.

    Corrigido em 03a347d4 e 6acb85ae (#751): o marcador de busca vazia citado
    numa ementa zerava a contagem (TJPE, TRF3), e sem seletor as regex corriam
    no HTML inteiro: "(fevereiro de 2009)" virava 2009 páginas no TJRR.
    """
    resumo = f'<span class="total">{total:,} resultados</span>'.replace(",", ".")
    pagina = _pagina(ementas, resumo)
    assert extract_count_with_cascade(
        pagina, css_selectors=("span.total",), regex_patterns=_REGEX_CONTAGEM, aviso_vazio=_AVISO
    ) == total


@given(st.lists(_EMENTA, max_size=4))
def test_sem_resumo_a_ementa_nao_inventa_contagem(ementas: list[str]) -> None:
    """Sem o resumo e sem o aviso no lugar dele, a contagem é ``None``, e não um número tirado da ementa (03a347d4)."""
    pagina = _pagina(ementas, "")
    assert extract_count_with_cascade(
        pagina, css_selectors=("span.total",), regex_patterns=_REGEX_CONTAGEM, aviso_vazio=_AVISO
    ) is None
    com_aviso = _pagina(ementas, '<div class="alerta">Nenhum resultado encontrado.</div>')
    assert extract_count_with_cascade(
        com_aviso, css_selectors=("span.total",), regex_patterns=_REGEX_CONTAGEM, aviso_vazio=_AVISO
    ) == 0


@given(st.text(max_size=8))
@example("²")
@example("１２")
@example("0")
@example("007")
def test_numero_de_pagina_do_link(valor: str) -> None:
    """Só dígitos ASCII com valor >= 1 viram página; o resto levanta ``ValueError`` com o tribunal na mensagem.

    Corrigido em 38151c63 e 02f4f91f (TJPI, TJPR): ``isdigit`` aceita ``"²"``,
    que o ``int`` recusa sem dizer de onde veio, e ``"0"`` virava total 0, e o
    download parava na primeira página sem erro.
    """
    if re.fullmatch(r"[0-9]+", valor) and int(valor) >= 1:
        assert parse_page_number(valor, tribunal="TJXX", origem="link") == int(valor)
    else:
        with pytest.raises(ValueError, match="TJXX"):
            parse_page_number(valor, tribunal="TJXX", origem="link")


_JSON = st.recursive(
    st.one_of(st.none(), st.booleans(), st.integers(-5, 10**9), st.floats(allow_nan=False), st.text(max_size=5)),
    lambda filhos: st.one_of(st.lists(filhos, max_size=3), st.dictionaries(st.sampled_from("abc"), filhos, max_size=3)),
    max_leaves=10,
)


@given(_JSON, st.lists(st.one_of(st.sampled_from("abc"), st.integers(-1, 3)), max_size=3))
def test_contagem_json_so_aceita_inteiro_nao_negativo(dados: Any, caminho: list[str | int]) -> None:
    """A contagem JSON é um ``int`` >= 0 no caminho, ou ``None``; nunca ``bool``, ``float``, texto ou erro.

    Corrigido em 30f83e71: ``.get("total", 0)`` lia a resposta de erro, sem a
    chave, como busca vazia, e o download parava na primeira página sem aviso.
    """
    valor = contagem_json(dados, *caminho)
    assert valor is None or (type(valor) is int and valor >= 0)


@given(st.one_of(_JSON, st.integers(0, 10**9)))
def test_contagem_json_devolve_o_inteiro_presente(total: object) -> None:
    """O inteiro >= 0 no caminho volta como está; qualquer outro valor nele, ou a chave ausente, volta ``None``."""
    valido = isinstance(total, int) and not isinstance(total, bool) and total >= 0
    assert contagem_json({"hits": {"total": total}}, "hits", "total") == (total if valido else None)
    assert contagem_json({"hits": {}}, "hits", "total") is None


@given(st.integers(min_value=0, max_value=10**7), st.integers(min_value=1, max_value=500))
def test_total_de_paginas_cobre_os_resultados_sem_pagina_vazia(n_resultados: int, por_pagina: int) -> None:
    """As páginas cabem todos os resultados, a última tem ao menos um, e a busca vazia tem uma página.

    Corrigido em 0ea3c90d: o total vinha do link de última página, que some
    quando o tribunal troca o tema do paginador, e passou a sair da contagem.
    """
    n_pags = resolve_total_pages(n_resultados, resultados_por_pagina=por_pagina, tribunal="TJXX")
    if n_resultados == 0:
        assert n_pags == 1
    else:
        assert (n_pags - 1) * por_pagina < n_resultados <= n_pags * por_pagina


@given(st.integers(min_value=0, max_value=10**5), st.integers(min_value=1, max_value=100), st.integers(1, 2000))
def test_link_que_diverge_da_contagem_levanta(n_resultados: int, por_pagina: int, link: int) -> None:
    """Link de última página diferente da conta levanta, em vez de escolher um lado (0ea3c90d)."""
    n_pags = max(1, math.ceil(n_resultados / por_pagina))
    if link == n_pags:
        total = resolve_total_pages(n_resultados, resultados_por_pagina=por_pagina, totais_links=[link], tribunal="T")
        assert total == link
    else:
        with pytest.raises(PaginaInesperadaError, match="link de última página"):
            resolve_total_pages(n_resultados, resultados_por_pagina=por_pagina, totais_links=[link], tribunal="T")


def test_contagem_ausente_levanta() -> None:
    """Sem a contagem, levanta: assumir 1 página para a coleta na primeira sem aviso (e3343d36)."""
    with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
        resolve_total_pages(None, resultados_por_pagina=10, tribunal="TJXX")


_RANGE = st.builds(range, st.integers(-5, 40), st.integers(-5, 40), st.integers(-4, 4).filter(bool))


def _esperado(pedidas: list[int], n_pags: int) -> list[int]:
    return [pagina for pagina in dict.fromkeys(pedidas) if 1 <= pagina <= n_pags]


@given(st.one_of(_RANGE, st.lists(st.integers(-5, 40), max_size=10)), st.integers(min_value=0, max_value=40))
def test_paginas_no_intervalo_sem_repeticao_na_ordem_pedida(pedidas: range | list[int], n_pags: int) -> None:
    """As páginas pedidas dentro de ``1..n_pags``, na ordem pedida e cada uma uma vez só, para lista e ``range``.

    Corrigido em 5941b5e5: o ``range`` com passo do cjsg do eSAJ virava o
    intervalo inteiro, a página repetida era baixada duas vezes e a página
    além do total sumia em silêncio.
    """
    validas = paginas_no_intervalo(selecao_de_paginas(pedidas), n_pags, tribunal="TJXX")
    assert validas == _esperado(list(pedidas), n_pags)


@given(st.integers(-50, 50), st.integers(10**6, 10**15), st.integers(1, 7), st.integers(0, 200))
def test_range_enorme_e_cortado_sem_ser_percorrido(inicio: int, fim: int, passo: int, n_pags: int) -> None:
    """``paginas=range(1, 10**15)`` custa o mesmo que ``range(1, 10)``: o ``range`` crescente é só cortado."""
    pedidas = range(inicio, fim, passo)
    esperado = [pagina for pagina in range(inicio, min(fim, n_pags + 1), passo) if pagina >= 1]
    selecao = selecao_de_paginas(pedidas)
    assert paginas_no_intervalo(selecao, n_pags, tribunal="TJXX") == esperado
    assert menor_pagina(selecao) == inicio
    assert maior_pagina(selecao) == pedidas[-1]


@given(st.one_of(_RANGE, st.lists(st.integers(1, 40), min_size=1, max_size=10)))
def test_menor_e_maior_pagina_batem_com_a_selecao(pedidas: range | list[int]) -> None:
    """``menor_pagina`` e ``maior_pagina`` são o ``min`` e o ``max`` da seleção, para ``range`` em qualquer sentido."""
    assume(len(pedidas) > 0)
    selecao = selecao_de_paginas(pedidas)
    assert menor_pagina(selecao) == min(pedidas)
    assert maior_pagina(selecao) == max(pedidas)


_VALOR_DE_CURSOR = st.one_of(st.none(), st.integers(-3, 3), st.text(alphabet="ab", max_size=2))
_CURSOR = st.lists(_VALOR_DE_CURSOR, min_size=1, max_size=3)


def _vem_antes(seguinte: list[Any], atual: list[Any]) -> bool:
    try:
        return seguinte < atual
    except TypeError:
        return False


@given(_CURSOR, _CURSOR, st.sampled_from(["crescente", "qualquer"]))
def test_cursor_que_nao_avanca_levanta_e_o_incomparavel_nao_quebra(
    atual: list[Any], seguinte: list[Any], ordem: str
) -> None:
    """Cursor igual (ou anterior, em ordem crescente) levanta ``PaginaInesperadaError``; nunca ``TypeError``.

    Corrigido em 0adf159a: o cursor com ``None`` ao lado de ``str`` não se
    compara, e a conferência crescente levantava ``TypeError`` no meio da coleta.
    """
    crescente = ordem == "crescente"
    parado = seguinte == atual or (crescente and _vem_antes(seguinte, atual))
    if parado:
        with pytest.raises(PaginaInesperadaError, match="cursor"):
            exigir_avanco_do_cursor(atual, seguinte, tribunal="TJXX", pagina=2, crescente=crescente)
    else:
        exigir_avanco_do_cursor(atual, seguinte, tribunal="TJXX", pagina=2, crescente=crescente)


@given(st.lists(st.lists(st.sampled_from([None, ""]), min_size=1, max_size=5), min_size=2, max_size=6))
def test_itens_sem_identificador_nao_repetem_pagina(paginas: list[list[str | None]]) -> None:
    """Página cujos itens não têm identificador nunca conta como repetição de outra.

    Corrigido em 0a62faae: o identificador que some do markup (o documento do
    TRF3 sem processo nem contador) fazia toda página repetir ``{None}``.
    """
    conferencia = ConferenciaDePaginas(tribunal="TJXX")
    for numero, chaves in enumerate(paginas, start=1):
        conferencia.conferir(numero, len(chaves), chaves=chaves)


@given(st.frozensets(st.integers(0, 50), min_size=1, max_size=5), st.integers(2, 9))
def test_pagina_com_os_mesmos_itens_de_outra_levanta(chaves: frozenset[int], repetida: int) -> None:
    """O portal que ignora o pedido de página e devolve a mesma lista é pego na página repetida."""
    conferencia = ConferenciaDePaginas(tribunal="TJXX")
    conferencia.conferir(1, len(chaves), chaves=chaves)
    with pytest.raises(PaginaInesperadaError, match="repete os itens da página 1"):
        conferencia.conferir(repetida, len(chaves), chaves=list(chaves))
