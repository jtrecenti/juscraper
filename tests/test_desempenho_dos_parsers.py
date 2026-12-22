"""Guarda de desempenho dos parsers HTML pesados (#1061).

Cada caso mede, alternando na mesma rodada, o tempo de CPU do parser e o do
parse puro do mesmo HTML por ``lxml.html.document_fromstring``, e reprova
quando a razão entre os dois passa de ``MARGEM`` vezes a razão-base do caso
(``RAZAO_BASE``). A margem é de 3 vezes e a medida é a menor de 7 rodadas (21 quando passa do
limite sem chegar ao dobro dele). Mede cinco parsers pesados sobre os samples do repositório: o
``cjsg`` do TJMS e o do STM, a ``parse_arvore`` do eSAJ, o ``cposg`` do TJSP e o ``cpopg`` do TRF6.

Por que a razão, e não o tempo: o parse puro roda na mesma máquina e na mesma carga que o parser, e
a razão desconta as duas coisas. Em 14/12/2026, nos runners do GitHub (5 modelos de CPU, Python 3.11,
3.13 e 3.15), a razão de cada caso ficou no máximo 1,32 vez acima da mediana, e o tempo absoluto
variou até 3,2 vezes entre runners, o mesmo tamanho da regressão que se quer pegar. O código
anterior ao #1061 sobe a razão de 4,9 a 9,7 vezes, e desfazer o DFS da ``parse_arvore``, mais de
200 vezes.

Por que o tempo de CPU da thread (``time.thread_time``), e não o de relógio: o relógio conta também
a espera fora da CPU, que com a máquina carregada estica mais a medida longa (o parser) que a curta
(em 17/12/2026, num Mac de 6 núcleos com 12 laços ocupados, o relógio deu razões até 4,6 vezes a
base, e o tempo de CPU, até 1,4). No Windows, o ``thread_time`` anda em passos de ~15,6 ms, maiores
que as medidas, e a guarda não roda: o custo do parser não depende do sistema.

Quando reprova: rodar o arquivo de novo, sozinho (``uv run pytest tests/test_desempenho_dos_parsers.py``,
cerca de 1 s); se reprovar de novo, é regressão. Achar o trecho lento com um perfil do caso (``cProfile``
ou ``py-spy``); as causas comuns são HTML lido fora do ``parse_html``, seletor compilado por chamada, a
mesma página parseada mais de uma vez e busca nos ancestrais para cada nó (quadrática). Se o parser ficou
mais caro por motivo legítimo, medir a razão nova (``_razao(_caso(nome), 21)``) e atualizar o ``RAZAO_BASE``
do caso no mesmo PR, com a medida na descrição; não subir a ``MARGEM``. Parser pesado novo entra como
caso novo, com a razão-base medida no Mac e nos runners.
"""

import gc
import math
import re
import sys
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
    "tjms_cjsg": 3.0,
    "stm_cjsg": 3.0,
    "esaj_arvore": 4.0,
    "tjsp_cposg": 4.4,
    "trf6_cpopg": 1.6,
}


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
    raiz = re.search(r'<ul class="tree root[^>]*>(.*)</ul>\s*</div>', html, re.S)
    assert raiz is not None
    primeiro_ramo = raiz.start(1) + raiz.group(1).index("<ul>") + len("<ul>")
    return html[:primeiro_ramo] + raiz.group(1) * 150 + html[primeiro_ramo:]


def _caso(nome: str) -> Caso:
    if nome == "tjms_cjsg":
        bruto = load_sample_bytes("tjms", "cjsg/results_normal_page_01.html")
        pagina = bruto.decode("latin1")
        return Caso(lambda: cjsg_ler_paginas([pagina]), bruto)
    if nome == "stm_cjsg":
        pagina = load_sample("stm", "cjsg/results_normal_page_01.html")
        return Caso(lambda: stm_cjsg_parse([pagina]), pagina.encode())
    if nome == "esaj_arvore":
        arvore = _arvore_grande()
        return Caso(lambda: parse_arvore(arvore), arvore.encode())
    if nome == "tjsp_cposg":
        caminho = Path(__file__).parent / "tjsp" / "samples" / "cposg" / "show_com_incidentes.html"
        return Caso(lambda: cposg_parse_single_html(caminho), caminho.read_bytes())
    if nome == "trf6_cpopg":
        pagina = load_sample("trf6", "cpopg/detail_normal.html", encoding="latin1")
        return Caso(lambda: parse_detail(pagina), pagina.encode("latin1"))
    raise AssertionError(nome)


def _razao(caso: Caso, rodadas: int, *, desiste_acima_de: float = math.inf) -> float:
    """Menor tempo de CPU do parser / menor do parse puro, com as duas medidas alternadas e o GC parado.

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
            inicio = time.thread_time()
            caso.parser()
            meio = time.thread_time()
            lxml.html.document_fromstring(caso.html)
            do_parser.append(meio - inicio)
            da_regua.append(time.thread_time() - meio)
            if len(do_parser) >= RODADAS_ANTES_DE_DESISTIR and min(do_parser) / min(da_regua) > desiste_acima_de:
                break
    finally:
        gc.enable()
    return min(do_parser) / min(da_regua)


# O tempo de CPU da thread não conta a espera fora da CPU (ver o docstring do módulo). No Windows, ele
# anda em passos de ~15,6 ms, maiores que as medidas, e as pernas de Linux e macOS já pegam a regressão.
@pytest.mark.skipif(sys.platform == "win32", reason="thread_time do Windows anda em passos de ~15,6 ms")
@pytest.mark.parametrize("nome", list(RAZAO_BASE))
def test_parser_nao_volta_a_ficar_lento(nome):
    caso = _caso(nome)
    limite = MARGEM * RAZAO_BASE[nome]

    razao = _razao(caso, RODADAS, desiste_acima_de=2 * limite)
    if limite < razao <= 2 * limite:  # perto do limite: refaz com mais rodadas antes de reprovar
        razao = _razao(caso, RODADAS_DA_CONFIRMACAO, desiste_acima_de=2 * limite)

    assert razao <= limite, (
        f"{nome}: o parser levou {razao:.1f} vezes o parse puro do mesmo HTML pelo lxml; a base é "
        f"{RAZAO_BASE[nome]:.1f} e o limite, {limite:.1f}. Rode o arquivo de novo, sozinho; se "
        "reprovar outra vez, ache o trecho lento (docstring do módulo) ou, se o custo maior é legítimo, atualize "
        "RAZAO_BASE no mesmo PR, sem subir a MARGEM."
    )
