"""O portal falso do ``cjpg`` do eSAJ, com as linhas reais dos samples de cada tribunal.

Cada página é ``results_normal_page_01.html`` com o total trocado e as linhas
escolhidas de uma reserva: as dos samples ``cjpg/results_normal_page_0{1,2}.html``
e ``single_page.html`` (22 decisões distintas) e uma cópia da primeira sem o
link de inteiro teor (:data:`SEM_LINK`). Usado pelos contratos das passadas
(``test_cjpg_passadas.py``) e da seleção de páginas (``test_cjpg_paginas_contract.py``).
"""
from __future__ import annotations

import copy
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import lxml.html
import responses

import juscraper as jus
from tests._helpers import load_sample, load_sample_bytes, params_enviados

TRIBUNAIS = {"tjsp": b"de 3565472", "tjms": b"de 230245"}
N = 21  # três páginas: 10, 10 e 1

Pagina = list[int] | str | tuple[str, list[int]]
"""As decisões da página (índices na reserva de linhas), ``"500"`` (erro do servidor), ``"vazia"`` ou
``("captcha", decisões)``: a página com as linhas e a mensagem de captcha do eSAJ, com HTTP 200."""


def _linhas(tribunal: str) -> list[lxml.html.HtmlElement]:
    linhas = []
    for sample in ("results_normal_page_01", "results_normal_page_02", "single_page"):
        doc = lxml.html.fromstring(load_sample_bytes(tribunal, f"cjpg/{sample}.html"))
        linhas += doc.cssselect("#divDadosResultado tr.fundocinza1")
    return linhas


@dataclass
class PortalFalso:
    """O ``pesquisar.do`` e o ``trocarDePagina.do`` do cjpg, com as buscas na ordem do ``roteiro``.

    Cada busca do roteiro dá as páginas dela; a página com uma lista de
    respostas devolve uma a cada pedido (a última se repete).
    """

    tribunal: str
    roteiro: list[dict[int, Any]]  # página -> Pagina, ou a lista de respostas dela
    total: int = N
    totais: dict[int, int] = field(default_factory=dict)  # busca (contada de 1) -> o total que ela anuncia
    buscas: int = 0
    paginas_pedidas: list[tuple[int, int]] = field(default_factory=list)
    _atual: dict[int, Iterator[Pagina]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._total = self.total
        self._reserva = _linhas(self.tribunal)
        # A linha SEM_LINK: a primeira, sem o ``name`` do link de inteiro teor.
        sem_link = copy.deepcopy(self._reserva[0])
        for link in sem_link.cssselect("a[name]"):
            del link.attrib["name"]
        self._reserva.append(sem_link)
        self._modelo = load_sample_bytes(self.tribunal, "cjpg/results_normal_page_01.html")
        self._vazia = load_sample_bytes(self.tribunal, "cjpg/no_results.html")
        base = jus.scraper(self.tribunal).BASE_URL
        responses.add_callback(responses.GET, f"{base}cjpg/pesquisar.do", callback=self._pesquisar)
        responses.add_callback(responses.GET, f"{base}cjpg/trocarDePagina.do", callback=self._trocar)

    def _html(self, pagina: Pagina) -> tuple[int, dict[str, str], bytes]:
        cabecalho = {"Content-Type": "text/html; charset=utf-8"}
        if pagina == "500":
            return 500, {}, b"erro"
        if pagina == "vazia":
            return 200, cabecalho, self._vazia
        mensagem = None
        if isinstance(pagina, tuple):
            mensagem, pagina = pagina
            assert mensagem == "captcha"
        assert isinstance(pagina, list)
        doc = lxml.html.fromstring(self._modelo.replace(TRIBUNAIS[self.tribunal], f"de {self._total}".encode()))
        linhas = doc.cssselect("#divDadosResultado tr.fundocinza1")
        mae = linhas[0].getparent()
        assert mae is not None
        for linha in linhas:
            mae.remove(linha)
        for i in pagina:
            mae.append(copy.deepcopy(self._reserva[i]))
        if mensagem is not None:
            corpo = doc.find("body")
            assert corpo is not None
            corpo.insert(0, lxml.html.fragment_fromstring(CAPTCHA))
        return 200, cabecalho, lxml.html.tostring(doc)

    def _pesquisar(self, _request):
        self._atual = {n: _respostas(p) for n, p in self.roteiro[self.buscas].items()}
        self.buscas += 1
        self._total = self.totais.get(self.buscas, self.total)
        return self._html(next(self._atual[1]))

    def _trocar(self, request):
        pagina = int(str(params_enviados(request)["pagina"]))
        self.paginas_pedidas.append((self.buscas, pagina))
        return self._html(next(self._atual[pagina]))


def _respostas(pagina: Any) -> Iterator[Pagina]:
    lista: list[Pagina] = pagina if isinstance(pagina, list) and pagina and not isinstance(pagina[0], int) else [pagina]
    yield from lista
    while True:
        yield lista[-1]


SEM_LINK = 22  # índice, na reserva, da linha sem o link de inteiro teor (depois das 22 dos samples)


AVISO_VAZIO = "Não foi encontrado nenhum resultado correspondente à busca realizada."
"""O aviso de busca vazia de ``no_results.html``."""
CAPTCHA = '<div class="mensagemErro">Falha na verificação do captcha. Nenhum resultado encontrado.</div>'
"""A mensagem de captcha do eSAJ, que não tem captura própria do cjpg."""


def no_lugar_do_aviso(trecho: str, sigla: str = "tjsp") -> str:
    """A página real da busca vazia (``no_results.html``) com ``trecho`` no lugar do ``div.aviso``.

    É o formulário do eSAJ em volta de um caso de borda que nenhuma captura
    traz (layout antigo da contagem, página de captcha).
    """
    html, trocas = re.subn(
        r'<div class="aviso [^"]*">.*?</div>', trecho, load_sample(sigla, "cjpg/no_results.html"), flags=re.S
    )
    assert trocas == 1
    return html
