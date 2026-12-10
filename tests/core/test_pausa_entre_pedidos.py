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
"""
from __future__ import annotations

import ast
from collections import Counter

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
