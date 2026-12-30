"""Conferência de cada resposta antes da leitura (``utils/pagination/conferencia.py``).

Regra: toda resposta é conferida como a página esperada antes de se ler algo
dela; contagem ausente levanta; página pedida dentro do total traz ao menos
um item e não repete outra. Sem isso, a página de erro vira busca vazia e a
página que falha no meio vira coleta menor, sem erro.
"""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.utils.pagination import (
    ConferenciaDePaginas,
    Contagem,
    PaginaEsperada,
    RespostaJson,
    baixar_paginas_pedidas,
    contagem_json,
    contagem_pelos_resultados,
    exigir_pagina,
    itens_json,
    paginas_declaradas_json,
    resolve_total_pages,
    selecao_de_paginas,
)
from juscraper.utils.pagination.laco import OpcoesDoLaco, contagem_com_releitura

# ---------------------------------------------------------------------------
# contagem_json
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("dados", "caminho", "esperado"),
    [
        ({"total": 42}, ("total",), 42),
        ({"hits": {"total": {"value": 0}}}, ("hits", "total", "value"), 0),
        ({"data": [{"n": 7}]}, ("data", 0, "n"), 7),
    ],
)
def test_contagem_json_devolve_o_inteiro(dados, caminho, esperado):
    assert contagem_json(dados, *caminho) == esperado


@pytest.mark.parametrize(
    ("dados", "caminho"),
    [
        ({"error": "Solr fora"}, ("total",)),  # chave ausente: resposta de erro
        ({"hits": []}, ("hits", "total")),  # passo que não é objeto
        ({"data": []}, ("data", 0)),  # índice fora da lista
        ({"data": [1]}, ("data", -1)),  # índice negativo não é aceito
        ([{"total": 3}], ("total",)),  # resposta que não é objeto
        ({"total": "42"}, ("total",)),  # texto com dígitos
        ({"total": 42.0}, ("total",)),
        ({"total": True}, ("total",)),  # bool herda de int
        ({"total": None}, ("total",)),
        ({"total": -1}, ("total",)),
    ],
)
def test_contagem_json_devolve_none_sem_inteiro(dados, caminho):
    assert contagem_json(dados, *caminho) is None


@pytest.mark.parametrize(
    ("dados", "caminho", "esperado"),
    [
        ({"docs": [{"id": 1}, {"id": 2}]}, ("docs",), [{"id": 1}, {"id": 2}]),
        ({"hits": {"hits": []}}, ("hits", "hits"), []),
        ({"error": "Solr fora"}, ("docs",), None),  # resposta de erro, sem a lista
        ({"docs": None}, ("docs",), None),
        ({"docs": {"0": 1}}, ("docs",), None),  # objeto no lugar da lista
        ({"hits": []}, ("hits", "hits"), None),  # passo que não é objeto
    ],
)
def test_itens_json_e_resposta_json(dados, caminho, esperado):
    assert itens_json(dados, *caminho) == esperado
    resposta = RespostaJson(("total",), caminho, "id")
    assert resposta.n_itens(dados) == (None if esperado is None else len(esperado))
    lidos = None if esperado is None else (len(esperado), [item["id"] for item in esperado])
    assert resposta.itens_da_pagina(dados) == lidos


def test_resposta_json_le_contagem_itens_e_chaves_dos_mesmos_caminhos():
    resposta = RespostaJson(("hits", "total"), ("hits", "hits"), "_id")
    dados = {"hits": {"total": 25, "hits": [{"_id": "a"}, {"_id": "b"}, {}]}}

    assert resposta.n_resultados(dados) == 25
    assert resposta.n_itens(dados) == 3
    assert resposta.itens_da_pagina(dados) == (3, ["a", "b", None])
    assert resposta.contagem(dados, resultados_por_pagina=10, tribunal="TJXX") == Contagem(
        n_pags=3, n_resultados=25, resultados_por_pagina=10
    )
    assert RespostaJson(("t",), ("i",), lambda item: item["n"] * 2).itens_da_pagina({"i": [{"n": 1}]}) == (1, [2])
    with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
        resposta.contagem({"hits": {"hits": []}}, resultados_por_pagina=10, tribunal="TJXX")
    # A contagem é conferida com os itens da própria resposta.
    with pytest.raises(PaginaInesperadaError, match="TJXX: a página lida traz 2 resultado") as erro:
        resposta.contagem({"hits": {"total": 1, "hits": [{}, {}]}}, resultados_por_pagina=10, tribunal="TJXX")
    assert erro.value.tribunal == "TJXX"


def test_contagem_json_ausente_faz_resolve_total_pages_levantar():
    with pytest.raises(PaginaInesperadaError, match="não traz a contagem") as erro:
        resolve_total_pages(contagem_json({}, "total"), resultados_por_pagina=10, tribunal="TJXX")
    assert (erro.value.tribunal, erro.value.etapa) == ("TJXX", "contagem")
    assert isinstance(erro.value, ValueError)


# ---------------------------------------------------------------------------
# resolve_total_pages(n_linhas=)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("n_resultados", "n_linhas"), [(0, 3), (5, 10)])
def test_resolve_total_pages_levanta_com_mais_linhas_que_a_contagem(n_resultados, n_linhas):
    """Contagem 0 numa página com linhas, ou contagem menor que as linhas: não é desta página."""
    with pytest.raises(PaginaInesperadaError, match=f"traz {n_linhas} resultado"):
        resolve_total_pages(n_resultados, resultados_por_pagina=10, tribunal="TJXX", n_linhas=n_linhas)


@pytest.mark.parametrize(("n_resultados", "n_linhas", "esperado"), [(0, 0, 1), (25, 10, 3), (25, 0, 3), (7, 7, 1)])
def test_resolve_total_pages_aceita_linhas_ate_a_contagem(n_resultados, n_linhas, esperado):
    """Linhas a menos não levantam aqui: a página lida pode estar além do total."""
    assert resolve_total_pages(n_resultados, resultados_por_pagina=10, tribunal="TJXX", n_linhas=n_linhas) == esperado


def test_resolve_total_pages_link_divergente_e_pagina_inesperada():
    with pytest.raises(PaginaInesperadaError, match="link de última página"):
        resolve_total_pages(25, resultados_por_pagina=10, totais_links=[1], tribunal="TJXX")


# ---------------------------------------------------------------------------
# exigir_pagina
# ---------------------------------------------------------------------------


def test_exigir_pagina_devolve_a_resposta_reconhecida():
    html = "<table id='resultados'></table>"
    esperada = PaginaEsperada("TJXX", "cjsg", lambda h: "resultados" in h)
    assert exigir_pagina(html, esperada) is html


def test_exigir_pagina_levanta_com_url_e_motivo():
    """Página de outro tipo (formulário, sessão expirada) com 200: erro, e não busca vazia."""
    resp = SimpleNamespace(url="https://tj.example/sessao-expirada", text="<form></form>")
    esperada = PaginaEsperada(
        "TJXX",
        "passo 3: escolha do tipo",
        lambda r: "resultados" in r.text,
        "a tabela de escolha do tipo",
        "o portal devolveu o formulário",
    )

    with pytest.raises(PaginaInesperadaError) as erro:
        exigir_pagina(resp, esperada, pagina=2, url=resp.url)

    assert str(erro.value) == (
        "TJXX passo 3: escolha do tipo: a resposta de https://tj.example/sessao-expirada não é "
        "a tabela de escolha do tipo: o portal devolveu o formulário."
    )
    assert (erro.value.etapa, erro.value.pagina, erro.value.url) == (
        "passo 3: escolha do tipo", 2, "https://tj.example/sessao-expirada",
    )
    assert isinstance(erro.value, RuntimeError)


def test_exigir_pagina_sem_url_nem_motivo():
    with pytest.raises(PaginaInesperadaError, match=r"^TJXX cjsg: a resposta não é a página esperada\.$"):
        exigir_pagina({}, PaginaEsperada("TJXX", "cjsg", lambda d: "hits" in d))


# ---------------------------------------------------------------------------
# ConferenciaDePaginas
# ---------------------------------------------------------------------------


def test_conferencia_pagina_alheia_levanta():
    with pytest.raises(PaginaInesperadaError, match="não é uma página de resultados") as erro:
        ConferenciaDePaginas("TJXX", n_pags=5).conferir(3, None, url="https://tj.example/p3")
    assert (erro.value.pagina, erro.value.url, erro.value.etapa) == (3, "https://tj.example/p3", "paginação")


@pytest.mark.parametrize(
    ("pagina", "n_pags", "n_resultados"),
    [
        (2, 5, None),  # dentro de um total de várias páginas
        (1, 5, None),  # a página 1 também, quando há mais de uma
        (1, 1, 3),  # página única com resultados contados
        (2, None, 591),  # total de páginas desconhecido, resultados conhecidos
    ],
)
def test_conferencia_pagina_vazia_dentro_do_total_levanta(pagina, n_pags, n_resultados):
    conferencia = ConferenciaDePaginas("TJXX", n_pags=n_pags, n_resultados=n_resultados, itens="documentos")
    with pytest.raises(PaginaInesperadaError, match="deveria trazer documentos"):
        conferencia.conferir(pagina, 0)


@pytest.mark.parametrize(
    ("pagina", "n_pags", "n_resultados"),
    [
        (1, 1, None),  # pode ser a busca vazia: sem a contagem, não há como saber
        (1, 1, 0),  # busca vazia
        (6, 5, None),  # além do total
        (2, None, None),  # nada se sabe do total
        (2, None, 0),
    ],
)
def test_conferencia_pagina_vazia_fora_do_total_passa(pagina, n_pags, n_resultados):
    ConferenciaDePaginas("TJXX", n_pags=n_pags, n_resultados=n_resultados).conferir(pagina, 0)


def test_conferencia_pagina_repetida_levanta():
    conferencia = ConferenciaDePaginas("TJXX")
    conferencia.conferir(1, 2, chaves=["a", "b"])
    conferencia.conferir(2, 2, chaves=["c", "d"])

    with pytest.raises(PaginaInesperadaError, match="página 3 da busca repete os itens da página 1"):
        conferencia.conferir(3, 2, chaves=["b", "a"])


def test_conferencia_com_itens_em_comum_nao_e_repeticao():
    """Ordem instável pode empurrar um item para a página seguinte; só a página igual é repetição."""
    conferencia = ConferenciaDePaginas("TJXX")
    conferencia.conferir(1, 2, chaves=["a", "b"])
    conferencia.conferir(2, 2, chaves=["b", "c"])


def test_conferencia_mesma_pagina_conferida_de_novo_nao_e_repeticao():
    conferencia = ConferenciaDePaginas("TJXX")
    conferencia.conferir(1, 2, chaves=["a", "b"])
    conferencia.conferir(1, 2, chaves=["a", "b"])


# ---------------------------------------------------------------------------
# baixar_paginas_pedidas(itens_da_pagina=)
# ---------------------------------------------------------------------------


def _portal(paginas: dict[int, list[str] | None], n_pags: int, n_resultados: int | None = None):
    """``buscar`` de um portal falso: cada página é a lista de ids, ou ``None`` (página alheia)."""
    pedidas: list[int] = []

    def buscar(pagina: int):
        pedidas.append(pagina)
        return {"pagina": pagina, "ids": paginas.get(pagina, [])}

    def contar(_primeira) -> Contagem:
        return Contagem(n_pags=n_pags, n_resultados=n_resultados)

    def itens(conteudo) -> tuple[int, list[str]] | None:
        ids = conteudo["ids"]
        return None if ids is None else (len(ids), ids)

    return buscar, contar, itens, pedidas


def _baixar(buscar, contar, paginas=None, **kwargs):
    """O laço sobre o portal falso; ``ler_parcial`` faz de cada página baixada uma linha do ``DataFrame``."""
    opcoes = replace(OpcoesDoLaco(tribunal="TJXX", ler_parcial=pd.DataFrame, sleep_time=0), **kwargs)
    return baixar_paginas_pedidas(paginas, buscar, contar, opcoes)


def test_baixar_paginas_pedidas_sem_itens_da_pagina_nao_confere():
    buscar, contar, _, _ = _portal({1: ["a"], 2: None}, 2)
    assert len(_baixar(buscar, contar)) == 2


def test_baixar_paginas_pedidas_pagina_alheia_levanta_e_para():
    buscar, contar, itens, pedidas = _portal({1: ["a"], 2: None, 3: ["c"]}, 3)

    with pytest.raises(ColetaParcialError) as erro:
        _baixar(buscar, contar, itens_da_pagina=itens)

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert "página 2 da busca veio sem resultados" in str(erro.value.__cause__)
    assert pedidas == [1, 2]


def test_baixar_paginas_pedidas_pagina_vazia_dentro_do_total_levanta():
    buscar, contar, itens, _ = _portal({1: ["a"], 2: [], 3: ["c"]}, 3)

    with pytest.raises(ColetaParcialError) as erro:
        _baixar(buscar, contar, itens_da_pagina=itens)

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert "dentro do total de 3 páginas" in str(erro.value.__cause__)


def test_baixar_paginas_pedidas_aceita_vazia_so_dispensa_a_pagina_que_ela_reconhece():
    """A opção vê o número e o conteúdo da página sem item; as outras conferências continuam."""
    def ultima(pagina, conteudo):
        return pagina == 3 and conteudo["ids"] == []

    buscar, contar, itens, _ = _portal({1: ["a"], 2: ["b"], 3: []}, 3)
    assert len(_baixar(buscar, contar, itens_da_pagina=itens, aceita_vazia=ultima)) == 3

    reprovadas: list[dict[int, list[str] | None]] = [
        {1: ["a"], 2: [], 3: ["c"]}, {1: ["a"], 2: ["b"], 3: None}, {1: ["a"], 2: ["b"], 3: ["a"]},
    ]
    for reprovada in reprovadas:
        buscar, contar, itens, _ = _portal(reprovada, 3)
        with pytest.raises(ColetaParcialError):
            _baixar(buscar, contar, itens_da_pagina=itens, aceita_vazia=ultima)


def test_baixar_paginas_pedidas_primeira_vazia_com_varias_paginas_levanta():
    """A contagem diz 3 páginas, e a primeira veio sem itens: a lista não é a desta busca."""
    buscar, contar, itens, _ = _portal({1: [], 2: ["b"]}, 3)

    with pytest.raises(PaginaInesperadaError, match="página 1 da busca veio sem resultados"):
        _baixar(buscar, contar, itens_da_pagina=itens)


def test_baixar_paginas_pedidas_pagina_repetida_levanta():
    buscar, contar, itens, _ = _portal({1: ["a", "b"], 2: ["a", "b"]}, 2)

    with pytest.raises(ColetaParcialError) as erro:
        _baixar(buscar, contar, itens_da_pagina=itens)

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert "repete os itens da página 1" in str(erro.value.__cause__)


def test_baixar_paginas_pedidas_busca_vazia_e_ultima_pagina_curta_passam():
    buscar, contar, itens, _ = _portal({1: []}, 1)
    assert len(_baixar(buscar, contar, itens_da_pagina=itens)) == 1

    buscar, contar, itens, pedidas = _portal({1: ["a", "b"], 2: ["c"]}, 2)
    _baixar(buscar, contar, itens_da_pagina=itens)
    assert pedidas == [1, 2]


def test_baixar_paginas_pedidas_primeira_alem_do_total_nao_e_conferida():
    """A página pedida além do total vai para o log, sem conferência nem segunda requisição."""
    buscar, contar, itens, pedidas = _portal({}, 2)
    assert _baixar(buscar, contar, selecao_de_paginas([5]), itens_da_pagina=itens) == []
    assert pedidas == [5]


@pytest.mark.parametrize(
    ("n_pags", "n_resultados", "paginas", "esperadas"),
    [
        pytest.param(3, 5, [9, 10], [9, 1], id="alem-da-ultima-rele-a-1"),
        pytest.param(1, 0, [2], [2, 1], id="busca-vazia-a-partir-da-2"),
        pytest.param(1, 0, [1, 2], [1], id="busca-vazia-com-a-1-pedida"),
        pytest.param(1, 0, None, [1], id="busca-vazia-inteira"),
        pytest.param(3, None, [2, 9], [2], id="dentro-do-total-que-o-portal-nao-publica"),
    ],
)
def test_contagem_com_releitura_so_pede_a_pagina_1_quando_falta_o_total(n_pags, n_resultados, paginas, esperadas):
    """A página além da última conta 0, como a busca vazia: só então a 1 é pedida, e uma vez."""
    buscar, _, _, pedidas = _portal({}, n_pags)

    def contar(aberta: dict) -> Contagem:
        dentro = aberta["pagina"] <= n_pags
        return Contagem(n_pags=n_pags if dentro else 1, n_resultados=n_resultados if dentro else 0)

    selecao = None if paginas is None else selecao_de_paginas(paginas)
    aberta = buscar(esperadas[0])

    assert contagem_com_releitura(contar, buscar, selecao)(aberta).n_pags == n_pags
    assert pedidas == esperadas


def test_baixar_paginas_pedidas_pagina_reprovada_vira_coleta_parcial():
    """A página reprovada é uma falha como a HTTP: as anteriores ficam no erro."""
    buscar, contar, itens, pedidas = _portal({1: ["a"], 2: ["b"], 3: None, 4: ["d"]}, 4)

    with pytest.raises(ColetaParcialError, match=r"faltam as páginas \[3, 4\]") as erro:
        _baixar(buscar, contar, itens_da_pagina=itens)

    assert erro.value.resultado["pagina"].tolist() == [1, 2]
    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert pedidas == [1, 2, 3]


def test_baixar_paginas_pedidas_primeira_reprovada_levanta_sem_coleta_parcial():
    buscar, contar, itens, pedidas = _portal({1: None, 2: ["b"]}, 2)

    with pytest.raises(PaginaInesperadaError, match="página 1"):
        _baixar(buscar, contar, itens_da_pagina=itens)

    assert pedidas == [1]


@pytest.mark.parametrize(
    ("dados", "esperado"),
    [({"total_pages": 7}, [7]), ({"total_pages": 0}, []), ({}, []), ({"total_pages": "7"}, [])],
)
def test_paginas_declaradas_json(dados, esperado):
    assert paginas_declaradas_json(dados, "total_pages") == esperado


def test_paginas_declaradas_divergentes_da_conta_levantam():
    """O portal que cortou o tamanho de página pedido (500 pedidos, 100 servidos) declara outro total."""
    with pytest.raises(PaginaInesperadaError, match="aponta"):
        resolve_total_pages(
            95344, resultados_por_pagina=500, totais_links=paginas_declaradas_json({"p": 954}, "p"), tribunal="TJXX"
        )


def test_baixar_paginas_pedidas_com_n_resultados_confere_a_pagina_unica():
    """Busca de uma página só cuja contagem diz 5 resultados e a página veio vazia: levanta."""
    buscar, contar, itens, _ = _portal({1: []}, 1, n_resultados=5)

    with pytest.raises(PaginaInesperadaError, match="a busca tem 5 resultados"):
        _baixar(buscar, contar, itens_da_pagina=itens)

    buscar, contar, itens, _ = _portal({1: []}, 1, n_resultados=0)
    assert _baixar(buscar, contar, itens_da_pagina=itens) == [{"pagina": 1, "ids": []}]


def test_baixar_paginas_pedidas_contagem_ja_lida_na_pagina_1_confere_a_pagina_unica():
    """Com ``pagina_1``, a ``Contagem`` já lida nela vale como o gancho: a página única sem itens levanta."""
    buscar, _, itens, pedidas = _portal({}, 1)

    with pytest.raises(PaginaInesperadaError, match="a busca tem 5 resultados"):
        _baixar(buscar, Contagem(n_pags=1, n_resultados=5), pagina_1={"pagina": 1, "ids": []}, itens_da_pagina=itens)

    assert pedidas == []


def test_conferencia_chave_none_nao_conta_como_repeticao():
    """Itens sem identificador (``None``) em duas páginas não fazem a segunda repetir a primeira."""
    conferencia = ConferenciaDePaginas("TJXX", n_pags=2)
    conferencia.conferir(1, 2, chaves=[None, None])
    conferencia.conferir(2, 2, chaves=[None, None])


def test_baixar_paginas_pedidas_le_os_itens_de_cada_pagina_uma_vez():
    """Contagem e chaves de uma página saem de uma leitura só, sem cache no raspador."""
    buscar, contar, itens, _ = _portal({1: ["a"], 2: ["b"], 3: ["c"]}, 3)
    lidas: list[int] = []

    def itens_contados(conteudo):
        lidas.append(conteudo["pagina"])
        return itens(conteudo)

    _baixar(buscar, contar, itens_da_pagina=itens_contados)
    assert lidas == [1, 2, 3]


def test_baixar_paginas_pedidas_contagem_ja_lida_sem_pagina_1_e_erro_de_uso():
    buscar, _, _, pedidas = _portal({1: ["a"]}, 1)
    with pytest.raises(TypeError, match="pagina_1"):
        _baixar(buscar, Contagem(n_pags=1, n_resultados=1))
    assert pedidas == []


def test_conferencia_chaves_vazias_nao_contam_como_repeticao():
    """O identificador que sumiu do markup (``None``, ``""``) não faz páginas diferentes passarem por repetidas."""
    conferencia = ConferenciaDePaginas("TJXX")
    conferencia.conferir(1, 2, chaves=[None, None])
    conferencia.conferir(2, 2, chaves=[None, ""])
    conferencia.conferir(3, 2, chaves=["", ""])


@pytest.mark.parametrize("paginas", [[2], range(2, 4)])
def test_baixar_paginas_pedidas_pagina_1_fixa_nao_pedida_entra_na_conferencia(paginas):
    """A página 1 de quem abre a busca nela é conferida mesmo sem ser pedida.

    O portal que ignora o pedido de página devolve a página 1 no lugar da 2;
    sem as chaves da 1, a repetição passava (TJRR ``paginas=[2]``).
    """
    buscar, contar, itens, pedidas = _portal({2: ["a", "b"], 3: ["c"]}, 3)

    with pytest.raises(PaginaInesperadaError, match="página 2 da busca repete os itens da página 1"):
        _baixar(
            buscar,
            contar,
            selecao_de_paginas(paginas),
            pagina_1={"pagina": 1, "ids": ["a", "b"]},
            itens_da_pagina=itens,
        )

    assert pedidas == [2]


# ---------------------------------------------------------------------------
# Página cheia: a página 1 de uma busca de várias páginas traz o tamanho de página da conta
# ---------------------------------------------------------------------------


def _portal_de_tamanho(paginas: dict[int, list[str] | None], n_resultados: int, por_pagina: int):
    """O portal falso cuja contagem sai de :func:`contagem_pelos_resultados`, com o tamanho de página da conta."""
    buscar, _, itens, pedidas = _portal(paginas, 0)

    def contar(_primeira) -> Contagem:
        return contagem_pelos_resultados(n_resultados, resultados_por_pagina=por_pagina, tribunal="TJXX")

    return buscar, contar, itens, pedidas


def test_contagem_pelos_resultados_guarda_o_tamanho_de_pagina_da_conta():
    contagem = contagem_pelos_resultados(25, resultados_por_pagina=10, tribunal="TJXX")
    assert contagem == Contagem(n_pags=3, n_resultados=25, resultados_por_pagina=10)


@pytest.mark.parametrize("n_itens", [1, 3])
def test_conferencia_pagina_1_fora_do_tamanho_levanta(n_itens):
    conferencia = ConferenciaDePaginas("TJXX", n_pags=3, n_resultados=25, resultados_por_pagina=2)
    with pytest.raises(PaginaInesperadaError, match="a busca tem 3 páginas de 2, mas a primeira traz"):
        conferencia.conferir(1, n_itens)


@pytest.mark.parametrize(
    ("pagina", "n_pags", "resultados_por_pagina"),
    [(2, 3, 2), (3, 3, 2), (1, 1, 2), (1, 3, None), (1, None, 2)],
)
def test_conferencia_pagina_cheia_so_na_pagina_1_de_varias_com_o_tamanho(pagina, n_pags, resultados_por_pagina):
    """A página seguinte, a busca de página única e a conferência sem tamanho ou sem total não exigem página cheia."""
    ConferenciaDePaginas("TJXX", n_pags=n_pags, resultados_por_pagina=resultados_por_pagina).conferir(pagina, 1)


def test_baixar_paginas_pedidas_pagina_1_fora_do_tamanho_da_conta_levanta_antes_da_2():
    buscar, contar, itens, pedidas = _portal_de_tamanho({1: ["a"], 2: ["b", "c"]}, 4, 2)

    with pytest.raises(PaginaInesperadaError, match="a busca tem 2 páginas de 2, mas a primeira traz 1 linha"):
        _baixar(buscar, contar, itens_da_pagina=itens)

    assert pedidas == [1]


def test_baixar_paginas_pedidas_contagem_lida_alem_da_pagina_1_nao_exige_pagina_cheia():
    """Com ``paginas=range(3, 6)``, a contagem é lida na página 3, que pode ser a última e vir curta."""
    buscar, contar, itens, pedidas = _portal_de_tamanho({3: ["e"]}, 5, 2)

    assert len(_baixar(buscar, contar, selecao_de_paginas(range(3, 6)), itens_da_pagina=itens)) == 1
    assert pedidas == [3]


def test_baixar_paginas_pedidas_pagina_1_fixa_nao_pedida_confere_o_tamanho():
    """A página 1 de quem abre a busca nela é conferida mesmo sem ser pedida, também no tamanho."""
    buscar, contar, itens, pedidas = _portal_de_tamanho({2: ["c", "d"]}, 4, 2)

    with pytest.raises(PaginaInesperadaError, match="mas a primeira traz 1 linha"):
        _baixar(
            buscar,
            contar,
            selecao_de_paginas([2]),
            pagina_1={"pagina": 1, "ids": ["a"]},
            itens_da_pagina=itens,
        )

    assert pedidas == []
