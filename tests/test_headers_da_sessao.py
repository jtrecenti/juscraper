"""Gates dos headers: o de um perfil vai em ``headers_por_perfil``, e nenhum muda a sessão do raspador.

Regra e motivo: ``docs/_dev/falhas.md`` > **Política HTTP por perfil**. O gate
reprova, em todo o pacote, a mudança de ``<objeto>.session.headers``
(``update``, ``setdefault``, ``pop``, ``popitem``, ``clear``, atribuição ou
``del`` de uma chave, ou a troca do dicionário inteiro) fora de ``__init__`` e
de ``_configure_session``. As exceções ficam em ``EXCECOES``, com o número de
ocorrências e o motivo.

Fragilidade: o gate vê o nome ``session`` na cadeia de atributos. A sessão
lida por outro nome (``sessao = self.session``) ou recebida por parâmetro numa
função chamada no meio da vida do raspador passa, e a revisão a recusa pela
regra de ``falhas.md``. A sessão criada à parte (``requests.Session()`` numa
função própria, como a do ``cjsg`` do TRF3) não é a do raspador e fica fora.
"""
from __future__ import annotations

import ast
from typing import TypeGuard

from juscraper.core.http import HTTPScraper
from tests._ast_do_pacote import achados_no_pacote, fora_das_excecoes, nos_com_escopo
from tests._helpers import excecoes_do_pacote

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
        "Declare o header do perfil em headers_por_perfil, ou mande o daquele pedido em headers=; "
        "o da sessão inteira vai em _configure_session. "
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


def test_headers_por_perfil_so_de_perfil_declarado():
    """O perfil de ``headers_por_perfil`` que não está em ``perfis_http`` não vale para pedido nenhum."""
    sem_perfil = {
        classe.__qualname__: sorted(fora)
        for classe in excecoes_do_pacote(HTTPScraper)
        if (fora := set(classe.headers_por_perfil) - set(classe.perfis_http))
    }
    assert not sem_perfil, f"headers_por_perfil com perfil fora de perfis_http: {sem_perfil}"
