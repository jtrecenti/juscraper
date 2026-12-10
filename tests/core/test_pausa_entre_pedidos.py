"""Gate da pausa entre pedidos: toda espera de ``sleep_time`` passa por ``IntervaloEntrePedidos``.

Regra (``CONTRIBUTING.md`` > **Pausa entre pedidos**): ``sleep_time`` é o
intervalo mínimo entre o fim de um pedido ao portal e o começo do seguinte,
e o tempo gasto entre os dois (ler, conferir, gravar a página) abate da
espera. Um ``time.sleep(sleep_time)`` no laço soma a pausa inteira a esse
tempo. Por isso ``time.sleep`` só aparece em ``core/intervalo.py`` e nas
esperas que não são entre pedidos, listadas em ``OUTRAS_ESPERAS`` com o
motivo.

Fragilidade: o gate vê ``time.sleep(...)`` e ``sleep`` importado de
``time``; um apelido (``dormir = time.sleep``) passa. O efeito, o desconto
na espera, é conferido pelos testes do laço
(``tests/utils/test_pagination_util.py::TestBaixarPaginasPedidas``) e pelos
contratos que param o relógio de ``core.intervalo``.

O intervalo da instância (o que separa todos os pedidos de um raspador) é
criado só em ``HTTPScraper.__init__`` e lido por
``intervalo_entre_pedidos``: nenhum módulo lê ``_intervalo`` de outro objeto,
e nenhuma subclasse cria o seu. Nos testes, só ``tests/_helpers.py::relogio_do_intervalo``
troca o relógio e a espera de ``core.intervalo``.
"""
from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

from tests._ast_do_pacote import arvores_do_pacote, nos_da_arvore

INTERVALO = "core/intervalo.py"

#: arquivo -> (número de ``time.sleep``, motivo): esperas que não separam dois pedidos ao portal.
OUTRAS_ESPERAS: dict[str, tuple[int, str]] = {
    "core/http.py": (3, "backoff do retry e Retry-After: espera da nova tentativa do mesmo pedido"),
    "courts/tjsp/_tentativas.py": (1, "espera entre as tentativas do mesmo processo, com backoff no aviso do eSAJ"),
    "courts/stm/lote.py": (2, "pausa fixa antes da segunda rodada do lote, para o portal se recuperar"),
    "aggregators/_pdpj_sso/login.py": (1, "leitura da porta local do login, sem pedido ao portal"),
}


def _esperas(arvore: ast.Module) -> int:
    """Quantos ``time.sleep(...)`` e ``sleep(...)`` importado de ``time`` há em ``arvore``."""
    de_time = {
        apelido.asname or apelido.name
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.ImportFrom) and no.module == "time"
        for apelido in no.names
        if apelido.name == "sleep"
    }
    total = 0
    for no in nos_da_arvore(arvore):
        if not isinstance(no, ast.Call):
            continue
        funcao = no.func
        if isinstance(funcao, ast.Attribute) and funcao.attr == "sleep" and isinstance(funcao.value, ast.Name):
            total += funcao.value.id == "time"
        elif isinstance(funcao, ast.Name):
            total += funcao.id in de_time
    return total


def test_pausa_entre_pedidos_passa_pelo_intervalo():
    """Fora de ``core/intervalo.py`` e de ``OUTRAS_ESPERAS``, nenhum ``time.sleep``; nelas, o número listado."""
    achadas = Counter({rel: n for rel, arvore in arvores_do_pacote().items() if (n := _esperas(arvore))})
    achadas.pop(INTERVALO, None)
    esperadas = Counter({rel: n for rel, (n, _motivo) in OUTRAS_ESPERAS.items()})
    novas = {rel: n for rel, n in achadas.items() if n != esperadas.get(rel)}
    assert not novas, (
        f"time.sleep fora de core/intervalo.py: {novas}. A pausa de sleep_time entre dois pedidos ao portal "
        "passa por IntervaloEntrePedidos (with intervalo.pedido(sleep_time): ...), que desconta o tempo gasto "
        "desde o fim do pedido anterior (CONTRIBUTING.md > Pausa entre pedidos). Espera que não separa dois "
        "pedidos (backoff de nova tentativa, leitura local) entra em OUTRAS_ESPERAS, com o número e o motivo."
    )
    sumidas = {rel for rel in esperadas if rel not in achadas}
    assert not sumidas, f"OUTRAS_ESPERAS lista arquivos sem time.sleep: {sorted(sumidas)}; tire-os da lista."


def test_o_gate_ve_o_sleep_do_laco():
    """O ``time.sleep(self.sleep_time)`` e o ``sleep`` importado de ``time`` contam; outro ``.sleep`` não."""
    codigo = (
        "import time\n"
        "from time import sleep as dormir\n"
        "def f(self, x):\n"
        "    time.sleep(self.sleep_time)\n"
        "    dormir(x)\n"
        "    x.sleep(1)\n"
    )
    assert _esperas(ast.parse(codigo)) == 2


#: Onde o intervalo da instância é criado e guardado; fora daqui, ``intervalo_entre_pedidos``.
DONO_DO_INTERVALO = "core/http.py"
MODULO_DO_INTERVALO = "juscraper.core.intervalo"
NOMES_DO_MODULO = f"{MODULO_DO_INTERVALO}."  # o começo do alvo de um patch em core.intervalo
RAIZ_TESTES = Path(__file__).resolve().parents[1]
#: O único arquivo de teste que troca o relógio e a espera de ``core.intervalo``.
HELPER_DO_RELOGIO = "_helpers.py"


def _intervalos_fora_do_lugar(arvore: ast.Module, *, dono: bool) -> list[str]:
    """``x._intervalo...`` lido de outro objeto e, fora do dono, ``self._intervalo``."""
    achados = []
    for no in nos_da_arvore(arvore):
        if not (isinstance(no, ast.Attribute) and no.attr.startswith("_intervalo")):
            continue
        de_si = isinstance(no.value, ast.Name) and no.value.id in {"self", "cls"}
        if not de_si or (no.attr == "_intervalo" and not dono):
            achados.append(f"{no.lineno}: {ast.unparse(no)}")
    return achados


def test_intervalo_da_instancia_so_no_httpscraper():
    """``_intervalo`` só em ``core/http.py``; ``_intervalo...`` de outro objeto em nenhum lugar."""
    achados = {
        rel: linhas
        for rel, arvore in arvores_do_pacote().items()
        if (linhas := _intervalos_fora_do_lugar(arvore, dono=rel == DONO_DO_INTERVALO))
    }
    assert not achados, (
        f"Intervalo da instância fora do lugar: {achados}. O intervalo que separa os pedidos de um raspador é "
        "criado em HTTPScraper.__init__ e lido por scraper.intervalo_entre_pedidos, inclusive nos módulos de "
        "download da família (CONTRIBUTING.md > Pausa entre pedidos); a subclasse não cria o seu. Um intervalo "
        "com outro papel (as peças, um laço) tem nome próprio e só é lido pelo objeto que o guarda."
    )


def _trocas_do_relogio(arvore: ast.Module) -> list[str]:
    """Os textos ``juscraper.core.intervalo.<nome>`` e os imports do módulo ``core.intervalo`` (não da classe)."""
    achados = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.Constant) and isinstance(no.value, str) and no.value.startswith(NOMES_DO_MODULO):
            achados.append(f"{no.lineno}: {no.value!r}")
        elif isinstance(no, ast.Import) and any(a.name == MODULO_DO_INTERVALO for a in no.names):
            achados.append(f"{no.lineno}: import {MODULO_DO_INTERVALO}")
        elif isinstance(no, ast.ImportFrom) and no.module == "juscraper.core":
            linha = f"{no.lineno}: from juscraper.core import intervalo"
            achados.extend(linha for apelido in no.names if apelido.name == "intervalo")
    return achados


def test_so_o_helper_troca_o_relogio_do_intervalo():
    """Fora de ``tests/_helpers.py``, nenhum teste troca ``monotonic`` ou ``time.sleep`` de ``core.intervalo``."""
    achados = {}
    for arquivo in sorted(RAIZ_TESTES.rglob("*.py")):
        rel = arquivo.relative_to(RAIZ_TESTES).as_posix()
        texto = arquivo.read_text(encoding="utf-8")
        if rel == HELPER_DO_RELOGIO or MODULO_DO_INTERVALO not in texto:
            continue
        if linhas := _trocas_do_relogio(ast.parse(texto, filename=str(arquivo))):
            achados[rel] = linhas
    assert not achados, (
        f"Relógio do intervalo trocado à mão: {achados}. Use tests._helpers.relogio_do_intervalo(mocker), que "
        "para o relógio (ou o faz andar nos instantes dados) e devolve a lista das pausas; estenda o helper "
        "se o caso pedir outra coisa."
    )


def test_os_gates_do_intervalo_veem_a_volta_dos_dois_pontos():
    """O ``scraper._intervalo`` de um módulo de download, a criação na subclasse e o patch à mão reprovam."""
    download = "def f(scraper):\n    with scraper._intervalo.pedido(1):\n        pass\n"
    subclasse = "class S:\n    def __init__(self):\n        self._intervalo = 1\n        self._intervalo_pecas = 2\n"
    assert _intervalos_fora_do_lugar(ast.parse(download), dono=False) == ["2: scraper._intervalo"]
    assert _intervalos_fora_do_lugar(ast.parse(subclasse), dono=False) == ["3: self._intervalo"]
    assert _intervalos_fora_do_lugar(ast.parse(subclasse), dono=True) == []
    teste = (
        "from juscraper.core import intervalo\n"
        "from juscraper.core.intervalo import IntervaloEntrePedidos\n"
        "def test(mocker):\n"
        "    mocker.patch('juscraper.core.intervalo.monotonic', return_value=0.0)\n"
    )
    assert _trocas_do_relogio(ast.parse(teste)) == [
        "1: from juscraper.core import intervalo", "4: 'juscraper.core.intervalo.monotonic'",
    ]
