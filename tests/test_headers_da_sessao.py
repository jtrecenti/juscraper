"""Gates dos headers: o de um perfil vai em ``headers_por_perfil``, e nenhum muda a sessão do raspador.

Regra e motivo: ``docs/_dev/falhas.md`` > **Política HTTP por perfil**. O gate
reprova, em todo o pacote, a mudança de ``<objeto>.session.headers``
(``update``, ``setdefault``, ``pop``, ``popitem``, ``clear``, atribuição ou
``del`` de uma chave, ou a troca do dicionário inteiro) fora de ``__init__`` e
de ``_configure_session``. As exceções ficam em ``EXCECOES``, com o número de
ocorrências e o motivo.

O segundo gate reprova o mesmo ``headers=`` (a mesma constante, o mesmo helper
ou o mesmo literal, também espalhado com ``**`` num dicionário) em dois ou mais
pedidos com o mesmo ``perfil=`` literal no mesmo pacote (``courts/<pasta>``,
``aggregators/<pasta>``): o header que todo pedido de um perfil leva vai em
``headers_por_perfil``, onde o pedido novo do perfil não o esquece.

Fragilidade do primeiro: o gate vê o nome ``session`` na cadeia de atributos. A sessão
lida por outro nome (``sessao = self.session``) ou recebida por parâmetro numa
função chamada no meio da vida do raspador passa, e a revisão a recusa pela
regra de ``falhas.md``. A sessão criada à parte (``requests.Session()`` numa
função própria, como a do ``cjsg`` do TRF3) não é a do raspador e fica fora.

Fragilidade do segundo: ele vê só a chamada com ``perfil=`` literal e
``headers=``. O perfil passado por variável, o pedido por um invólucro sem
``perfil=`` (como o ``_get_espacado`` do eSAJ) e a variável local
(``headers=headers``, com valor próprio em cada pedido) passam; a revisão os
recusa pela regra de ``falhas.md``.
"""
from __future__ import annotations

import ast
from collections import defaultdict
from typing import TypeGuard

from tests._ast_do_pacote import (
    achados_no_pacote,
    argumento_nomeado,
    arvores_do_pacote,
    fora_das_excecoes,
    nos_com_escopo,
    nos_da_arvore,
)

ONDE_SE_MONTA = {"__init__", "_configure_session"}
METODOS_QUE_MUDAM = {"update", "setdefault", "pop", "popitem", "clear", "__setitem__", "__delitem__"}

# caminho -> (ocorrências, motivo)
EXCECOES: dict[str, tuple[int, str]] = {
    "aggregators/_pdpj_sso/mixin.py": (
        2,
        "o token de acesso da PDPJ, posto e renovado na sessão autenticada: vale para todos os pedidos dela",
    ),
}


def _headers_da_sessao(no: ast.AST) -> bool:
    """Se ``no`` é ``<objeto>.session.headers``."""
    return (
        isinstance(no, ast.Attribute)
        and no.attr == "headers"
        and isinstance(no.value, ast.Attribute)
        and no.value.attr == "session"
    )


def _muda_os_headers_da_sessao(no: ast.AST) -> TypeGuard[ast.stmt | ast.expr]:
    """Se ``no`` muda ``<objeto>.session.headers``: método que muda, chave atribuída ou apagada, troca inteira."""
    if isinstance(no, ast.Call):
        return (
            isinstance(no.func, ast.Attribute)
            and no.func.attr in METODOS_QUE_MUDAM
            and _headers_da_sessao(no.func.value)
        )
    alvos: list[ast.expr] = []
    if isinstance(no, ast.Assign | ast.Delete):
        alvos = no.targets
    elif isinstance(no, ast.AugAssign | ast.AnnAssign):
        alvos = [no.target]
    return any(
        _headers_da_sessao(alvo) or (isinstance(alvo, ast.Subscript) and _headers_da_sessao(alvo.value))
        for alvo in alvos
    )


def _linhas_que_mudam(arvore: ast.Module) -> list[int]:
    """As linhas de ``arvore`` que mudam ``<objeto>.session.headers`` fora de ``__init__`` e ``_configure_session``."""
    return [
        no.lineno
        for _escopo, no, funcao in nos_com_escopo(arvore)
        if _muda_os_headers_da_sessao(no) and (funcao is None or funcao.name not in ONDE_SE_MONTA)
    ]


def test_headers_da_sessao_so_ao_cria_la():
    """O header de um endpoint vai no pedido (``headers=``); a sessão do raspador fica com os de quando foi criada."""
    reprovados = fora_das_excecoes(achados_no_pacote(_linhas_que_mudam), EXCECOES)
    assert not reprovados, (
        f"Headers da sessão do raspador mudados no meio da vida dele, ou exceção que não vale mais: {reprovados}. "
        "Mande o header do endpoint no pedido (headers=); o da sessão inteira vai em _configure_session. "
        "Exceção deliberada vai em EXCECOES, com o número de ocorrências e o motivo."
    )


def test_o_gate_reconhece_a_mudanca_dos_headers_da_sessao():
    """Metateste: as mudanças fora da criação reprovam; a criação, o pedido e a sessão à parte passam."""
    codigo = '''
def buscar(scraper):
    scraper.session.headers.update(CHROME)
    scraper.session.headers["User-Agent"] = "x"
    del self.session.headers["Accept"]
    self.session.headers = {}
    scraper.session.headers.setdefault("A", "b")

class Raspador:
    def __init__(self):
        self.session.headers.update({"User-Agent": "juscraper"})

    def _configure_session(self, session):
        session.headers.update(HEADERS)
        self.session.headers["X"] = "y"

    def pedir(self):
        self._request_with_retry("GET", URL, headers=CHROME)
        sessao = requests.Session()
        sessao.headers.update(HEADERS)
        return self.session.headers.get("User-Agent")
'''
    assert _linhas_que_mudam(ast.parse(codigo)) == [3, 4, 5, 6, 7]


def _fontes_de_headers(valor: ast.expr) -> list[str]:
    """O que se repetiria entre pedidos no ``headers=``: constante, helper, literal e o espalhado com ``**``.

    A variável local (nome em minúsculas) fica de fora: o valor dela muda de um pedido para outro.
    """
    if isinstance(valor, ast.Call):
        return [f"{ast.unparse(valor.func)}(...)"]
    if isinstance(valor, ast.Name):
        return [valor.id] if valor.id.lstrip("_").isupper() else []
    if isinstance(valor, ast.Attribute):
        return [ast.unparse(valor)]
    if isinstance(valor, ast.Dict):
        espalhados = [fonte for chave, item in zip(valor.keys, valor.values, strict=True) if chave is None
                      for fonte in _fontes_de_headers(item)]
        return [ast.unparse(valor), *espalhados]
    return []


def _headers_por_perfil_nas_chamadas(arvores: dict[str, ast.Module]) -> dict[tuple[str, str, str], list[str]]:
    """``(pacote, perfil, fonte) -> ["caminho:linha", ...]`` de cada fonte de ``headers=`` em mais de um pedido."""
    pedidos: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for caminho, arvore in arvores.items():
        pacote = "/".join(caminho.split("/")[:2])
        for no in nos_da_arvore(arvore):
            if not isinstance(no, ast.Call):
                continue
            perfil, headers = argumento_nomeado(no, "perfil"), argumento_nomeado(no, "headers")
            if headers is None or not (isinstance(perfil, ast.Constant) and isinstance(perfil.value, str)):
                continue
            for fonte in _fontes_de_headers(headers):
                pedidos[pacote, perfil.value, fonte].append(f"{caminho}:{no.lineno}")
    return {chave: onde for chave, onde in pedidos.items() if len(onde) > 1}


def test_headers_de_perfil_nao_se_repetem_nos_pedidos():
    """O header que todo pedido de um perfil leva vai em ``headers_por_perfil``, e não no ``headers=`` de cada um."""
    repetidos = _headers_por_perfil_nas_chamadas(arvores_do_pacote())
    assert not repetidos, (
        f"O mesmo headers= em vários pedidos do mesmo perfil: {repetidos}. Declare-o em headers_por_perfil "
        "(docs/_dev/falhas.md > Política HTTP por perfil); headers= na chamada fica para o que é daquele pedido."
    )


def test_o_gate_reconhece_o_header_de_perfil_repetido():
    """Metateste: a constante, o helper (também espalhado) e o literal repetidos no perfil reprovam; o resto passa."""
    codigo = '''
def pedir(scraper):
    scraper._request_with_retry("POST", URL, perfil="cjsg", headers=headers_do_esaj(scraper))
    scraper._request_with_retry("GET", URL, perfil="cjsg", headers={**headers_do_esaj(self), "Referer": URL})
    request_fn("GET", URL, perfil="api", headers=XHR)
    request_fn("POST", URL, perfil="api", headers=XHR)
    request_fn("GET", URL, perfil="eproc", headers={"User-Agent": UA})
    request_fn("GET", URL, perfil="eproc", headers={"User-Agent": UA})
    request_fn("GET", URL, perfil="outro", headers=XHR)
    request_fn("GET", URL, perfil="form", headers=headers)
    request_fn("POST", URL, perfil="form", headers=headers)
    request_fn("GET", URL, headers=XHR)
    request_fn("GET", URL, headers=XHR)
'''
    repetidos = _headers_por_perfil_nas_chamadas({"courts/_x/download.py": ast.parse(codigo)})
    assert {chave[1:]: len(onde) for chave, onde in repetidos.items()} == {
        ("cjsg", "headers_do_esaj(...)"): 2,
        ("api", "XHR"): 2,
        ("eproc", "{'User-Agent': UA}"): 2,
    }
