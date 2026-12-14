"""Guarda de desempenho dos parsers HTML pesados (#1061).

O #1061 trocou o ``BeautifulSoup(..., "html.parser")`` por ``lxml.html`` nos
parsers, que ficaram 5 a 19 vezes mais rápidos. A volta ao bs4, ou uma
travessia quadrática como era a da ``parse_arvore``, passaria nos outros
testes sem aviso.

Cada caso mede, na mesma rodada e alternando, o parser e o parse puro do mesmo
HTML pelo ``lxml.html.document_fromstring``, que serve de régua: a razão entre
os dois desconta a velocidade da máquina e a carga do momento. O teste reprova
quando a razão passa de ``MARGEM`` vezes a razão-base do caso
(``RAZAO_BASE``). Medida acima do limite é refeita com mais rodadas antes de
reprovar, para que uma pausa da máquina não vire alarme.

O que fazer quando reprova está em ``CONTRIBUTING.md`` > **Leitura de HTML
(`lxml.html` e `juscraper.core.html`)**. A guarda estática do mesmo assunto
(``BeautifulSoup``, ``.cssselect``) fica em ``tests/test_html_pelo_core.py``.
"""

import gc
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import lxml.html
import pytest

from juscraper.courts._esaj.parse import cjsg_ler_paginas, parse_arvore
from juscraper.courts.stm.parse import cjsg_parse_manager as stm_cjsg_parse
from juscraper.courts.tjsp.cposg_parse import cposg_parse_single_html
from juscraper.courts.trf6.parse import parse_detail
from tests._helpers import load_sample, load_sample_bytes

# Quantas vezes o parser pode ficar mais lento que a razão-base antes de reprovar.
MARGEM = 3.0
RODADAS = 7
RODADAS_DA_CONFIRMACAO = 21
# Rodadas antes de desistir cedo: com o menor tempo de 3, uma rodada lenta sozinha não reprova.
RODADAS_ANTES_DE_DESISTIR = 3

# Razão parser / parse puro do lxml de cada caso: a maior mediana medida em 14/12/2026 no Mac
# (Python 3.15) e nos runners do GitHub (Python 3.11, 3.13 e 3.15, com e sem a suíte rodando junto).
# Com a cobertura (perna 3.13 do CI), a razão sobe 1,2 a 1,5 vez e fica abaixo do limite.
RAZAO_BASE: dict[str, float] = {
    "tjms_cjsg": 2.9,
    "stm_cjsg": 2.9,
    "esaj_arvore": 4.0,
    "tjsp_cposg": 4.4,
    "trf6_cpopg": 1.6,
}

AMOSTRAS = Path(__file__).parent


@dataclass(frozen=True)
class Caso:
    parser: Callable[[], object]
    html: bytes


def _arvore_grande() -> str:
    """A árvore de classes do TJSP com os nós copiados 150 vezes dentro do primeiro ramo (~2.100 nós).

    O sample tem 14 nós. As cópias ficam abaixo da raiz, como numa árvore real
    do eSAJ, para que uma travessia que sobe aos ancestrais de cada nó cresça
    com o quadrado do tamanho.
    """
    html = load_sample("tjsp", "arvore/classes_1_min.html")
    raiz = re.search(r'(<ul class="tree root[^>]*>)(.*)(</ul>\s*</div>)', html, re.S)
    assert raiz is not None
    corpo = raiz.group(2)
    primeiro_ramo = corpo.index("<ul>") + len("<ul>")
    return "".join(
        [html[: raiz.start()], raiz.group(1), corpo[:primeiro_ramo], corpo * 150, corpo[primeiro_ramo:],
         raiz.group(3), html[raiz.end():]]
    )


def _caso(nome: str) -> Caso:
    if nome == "tjms_cjsg":
        pagina = load_sample_bytes("tjms", "cjsg/results_normal_page_01.html").decode("latin1")
        return Caso(lambda: cjsg_ler_paginas([pagina]), pagina.encode("latin1"))
    if nome == "stm_cjsg":
        pagina = load_sample("stm", "cjsg/results_normal_page_01.html")
        return Caso(lambda: stm_cjsg_parse([pagina]), pagina.encode())
    if nome == "esaj_arvore":
        arvore = _arvore_grande()
        return Caso(lambda: parse_arvore(arvore), arvore.encode())
    if nome == "tjsp_cposg":
        caminho = AMOSTRAS / "tjsp" / "samples" / "cposg" / "show_com_incidentes.html"
        return Caso(lambda: cposg_parse_single_html(caminho), caminho.read_bytes())
    if nome == "trf6_cpopg":
        pagina = load_sample("trf6", "cpopg/detail_normal.html", encoding="latin1")
        return Caso(lambda: parse_detail(pagina), pagina.encode("latin1"))
    raise AssertionError(nome)


def _razao(caso: Caso, rodadas: int, *, desiste_acima_de: float) -> float:
    """Menor tempo do parser / menor tempo do parse puro, com as duas medidas alternadas e o GC parado.

    Para antes das ``rodadas`` quando, depois de ``RODADAS_ANTES_DE_DESISTIR``,
    a razão passa de ``desiste_acima_de``: a travessia quadrática leva segundos
    por chamada, e uma regressão desse tamanho não some com mais rodadas.
    """
    caso.parser()  # aquece os caches (seletores compilados, imports tardios)
    do_parser: list[float] = []
    da_regua: list[float] = []
    gc.collect()
    gc.disable()
    try:
        for _ in range(rodadas):
            inicio = time.perf_counter()
            caso.parser()
            meio = time.perf_counter()
            lxml.html.document_fromstring(caso.html)
            do_parser.append(meio - inicio)
            da_regua.append(time.perf_counter() - meio)
            if len(do_parser) >= RODADAS_ANTES_DE_DESISTIR and min(do_parser) / min(da_regua) > desiste_acima_de:
                break
    finally:
        gc.enable()
    return min(do_parser) / min(da_regua)


@pytest.mark.parametrize("nome", list(RAZAO_BASE))
def test_parser_nao_volta_a_ficar_lento(nome):
    caso = _caso(nome)
    limite = MARGEM * RAZAO_BASE[nome]

    razao = _razao(caso, RODADAS, desiste_acima_de=2 * limite)
    if limite < razao <= 2 * limite:  # perto do limite: refaz com mais rodadas antes de reprovar
        razao = _razao(caso, RODADAS_DA_CONFIRMACAO, desiste_acima_de=2 * limite)

    assert razao <= limite, (
        f"{nome}: o parser levou {razao:.1f} vezes o parse puro do mesmo HTML pelo lxml; a base é "
        f"{RAZAO_BASE[nome]:.1f} e o limite, {limite:.1f}. Veja CONTRIBUTING.md > Leitura de HTML "
        "> Guarda de desempenho."
    )
