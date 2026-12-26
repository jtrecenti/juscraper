"""Gate da pausa entre pedidos: toda espera de ``sleep_time`` passa por ``IntervaloEntrePedidos``.

``sleep_time`` é o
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
e nenhuma subclasse cria o seu, com esse nome ou outro (todo intervalo
guardado num objeto está em ``INTERVALOS_GUARDADOS``, com o papel). Nos
testes, só ``tests/_helpers.py::relogio_do_intervalo`` troca o relógio e a
espera de ``core.intervalo``.
"""
from __future__ import annotations

import ast
from collections import Counter

from tests._ast_do_pacote import (
    arvore_do_teste,
    arvores_do_pacote,
    nome_chamado,
    nome_de,
    nos_da_arvore,
    textos_dos_testes,
)

INTERVALO = "core/intervalo.py"

#: arquivo -> (número de ``time.sleep``, motivo): esperas que não separam dois pedidos ao portal.
OUTRAS_ESPERAS: dict[str, tuple[int, str]] = {
    "core/http.py": (1, "backoff do retry e Retry-After: espera da nova tentativa do mesmo pedido"),
    "courts/_esaj/tentativas.py": (1, "espera entre as tentativas do mesmo processo, com backoff no aviso do eSAJ"),
    "courts/tjsp/eproc/raspador.py": (1, "espera antes de repetir, uma vez, o pedido que o firewall recusou"),
    "courts/stm/lote.py": (2, "pausa fixa antes da segunda rodada do lote, para o portal se recuperar"),
    "core/navegador.py": (1, "leitura da porta local do navegador aberto, sem pedido ao portal"),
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
        "desde o fim do pedido anterior. Espera que não separa dois "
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
#: O único arquivo de teste que troca o relógio e a espera de ``core.intervalo``.
HELPER_DO_RELOGIO = "_helpers.py"

#: (arquivo, atributo) -> papel: cada ``IntervaloEntrePedidos()`` guardado num objeto ou numa classe.
#: O da instância é o de ``core/http.py``; os demais separam outra coisa, e o raspador não cria um segundo.
INTERVALOS_GUARDADOS: dict[tuple[str, str], str] = {
    ("core/http.py", "_intervalo"): "o da instância: todos os pedidos do raspador",
    ("courts/stf/_coleta.py", "_entre_buscas"): "o da coleta integral do STF, de uma chamada",
    ("courts/_pje_api/base.py", "_intervalo_pecas"): "o das peças, separado dos pedidos da busca",
    ("core/token_no_navegador.py", "_intervalos_entre_tokens"): (
        "na classe, um por fonte e CAPTCHA: a nota do CAPTCHA e o bloqueio são do navegador e do IP"
    ),
    ("courts/stm/client.py", "_intervalo_inteiro_teor"): "o do inteiro teor, outro servidor (www2 e eproc)",
    ("courts/tjpb/download.py", "_entre_registros"): "o de uma coleta: os registros pedidos depois de cada página",
    ("courts/tse/client.py", "_intervalo_inteiro_teor"): "na classe: o serviço limita todas as instâncias juntas",
}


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
        "download da família; a subclasse não cria o seu. Um intervalo "
        "com outro papel (as peças, um laço) tem nome próprio e só é lido pelo objeto que o guarda."
    )


def _cria_intervalo(valor: ast.expr | None) -> bool:
    """``valor`` cria ``IntervaloEntrePedidos`` (também em ``x if y else z``, ``m.Classe()`` e ``defaultdict(...)``)."""
    return valor is not None and any(
        nome_chamado(no) == "IntervaloEntrePedidos"
        or (isinstance(no, ast.Call) and any(nome_de(arg) == "IntervaloEntrePedidos" for arg in no.args))
        for no in ast.walk(valor)
    )


def _alvos(no: ast.Assign | ast.AnnAssign) -> list[ast.expr]:
    return no.targets if isinstance(no, ast.Assign) else [no.target]


def _intervalos_guardados(arvore: ast.Module) -> set[str]:
    """Os atributos (``self.x = IntervaloEntrePedidos()``) e os nomes de classe que guardam um intervalo novo."""
    guardados: set[str] = set()
    for no in nos_da_arvore(arvore):
        if isinstance(no, ast.Assign | ast.AnnAssign) and _cria_intervalo(no.value):
            guardados.update(alvo.attr for alvo in _alvos(no) if isinstance(alvo, ast.Attribute))
        elif isinstance(no, ast.ClassDef):
            for item in no.body:
                if isinstance(item, ast.Assign | ast.AnnAssign) and _cria_intervalo(item.value):
                    guardados.update(alvo.id for alvo in _alvos(item) if isinstance(alvo, ast.Name))
    return guardados


def test_cada_intervalo_guardado_tem_um_papel_proprio():
    """Todo intervalo guardado num objeto está em ``INTERVALOS_GUARDADOS``, e a lista não tem sobra."""
    achados = {
        (rel, nome) for rel, arvore in arvores_do_pacote().items() for nome in _intervalos_guardados(arvore)
    }
    novos = sorted(achados - INTERVALOS_GUARDADOS.keys())
    assert not novos, (
        f"Intervalo guardado sem papel listado: {novos}. O raspador usa o da instância "
        "(self.intervalo_entre_pedidos, criado em HTTPScraper); um segundo intervalo na mesma instância não "
        "separa os pedidos do primeiro. O que separa outra coisa (as peças, uma coleta) entra em "
        "INTERVALOS_GUARDADOS, com o papel."
    )
    sobras = sorted(INTERVALOS_GUARDADOS.keys() - achados)
    assert not sobras, f"INTERVALOS_GUARDADOS lista intervalos que não existem mais: {sobras}; tire-os da lista."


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
        elif isinstance(no, ast.ImportFrom) and no.module == MODULO_DO_INTERVALO:
            outros = [a.name for a in no.names if a.name != "IntervaloEntrePedidos"]
            achados.extend(f"{no.lineno}: from {MODULO_DO_INTERVALO} import {nome}" for nome in outros)
    return achados


def test_so_o_helper_troca_o_relogio_do_intervalo():
    """Fora de ``tests/_helpers.py``, nenhum teste troca ``monotonic`` ou ``time.sleep`` de ``core.intervalo``."""
    achados = {}
    for rel, texto in textos_dos_testes().items():
        if rel == HELPER_DO_RELOGIO or "juscraper.core" not in texto or "intervalo" not in texto:
            continue
        if linhas := _trocas_do_relogio(arvore_do_teste(rel)):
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
    guardados = (
        "class S:\n"
        "    c: ClassVar[IntervaloEntrePedidos] = IntervaloEntrePedidos()\n"
        "    def __init__(self, x):\n"
        "        self._entre_pedidos = IntervaloEntrePedidos() if x else None\n"
        "        local = IntervaloEntrePedidos()\n"
        "        self.outro = local\n"
    )
    assert _intervalos_guardados(ast.parse(guardados)) == {"c", "_entre_pedidos"}
    teste = (
        "from juscraper.core import intervalo\n"
        "from juscraper.core.intervalo import IntervaloEntrePedidos, monotonic\n"
        "def test(mocker):\n"
        "    mocker.patch('juscraper.core.intervalo.monotonic', return_value=0.0)\n"
    )
    assert _trocas_do_relogio(ast.parse(teste)) == [
        "1: from juscraper.core import intervalo",
        "2: from juscraper.core.intervalo import monotonic",
        "4: 'juscraper.core.intervalo.monotonic'",
    ]
