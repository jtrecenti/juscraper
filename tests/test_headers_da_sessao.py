"""Gates da sessão: header do perfil no perfil, sessão sem mudança nem ``Accept-Encoding``, criada por ``nova_sessao``.

O gate
reprova, em todo o pacote, a mudança de ``<objeto>.session.headers``
(``update``, ``setdefault``, ``pop``, ``popitem``, ``clear``, atribuição ou
``del`` de uma chave, ou a troca do dicionário inteiro) fora de ``__init__`` e
de ``_configure_session``. As exceções ficam em ``EXCECOES``, com o número de
ocorrências e o motivo.

Fragilidade: o gate vê o nome ``session`` na cadeia de atributos. A sessão
lida por outro nome (``sessao = self.session``) ou recebida por parâmetro numa
função chamada no meio da vida do raspador passa, e a revisão a recusa. A sessão
criada à parte (``requests.Session()`` numa função própria, como a do ``cjsg`` do
TRF3) não é a do raspador e fica fora.

O gate do ``Accept-Encoding`` reprova a chave literal, em dicionário ou
atribuída, qualquer que seja o valor. A chave guardada em variável passa.

O gate da sessão reprova a sessão do ``requests`` criada fora de
``core/sessao.py::nova_sessao`` (a classe, o pedido avulso e o import desses
nomes), que ficaria sem o gancho ``conferir_compressao``. A classe guardada
em variável ou recebida de fora passa.
"""
from __future__ import annotations

import ast
from typing import TypeGuard

from juscraper.core.http import HTTPScraper
from tests._ast_do_pacote import (
    achados_no_pacote,
    arvore_do_pacote,
    fora_das_excecoes,
    nos_com_escopo,
    nos_da_arvore,
    textos_do_pacote,
)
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
    reprovados = fora_das_excecoes(achados_no_pacote(_linhas_que_mudam, pistas=("headers",)), EXCECOES)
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


def _chave_accept_encoding(chave: ast.expr | None) -> bool:
    """Se ``chave`` é o texto literal ``Accept-Encoding``, em qualquer caixa."""
    return isinstance(chave, ast.Constant) and str(chave.value).lower() == "accept-encoding"


def _linhas_com_accept_encoding(arvore: ast.Module) -> list[int]:
    """As linhas de ``arvore`` com a chave ``Accept-Encoding`` literal, em dicionário ou atribuída."""
    linhas: list[int] = []
    for no in nos_da_arvore(arvore):
        if isinstance(no, ast.Dict):
            linhas += [no.lineno for chave in no.keys if _chave_accept_encoding(chave)]
        elif isinstance(no, ast.Assign):
            linhas += [
                no.lineno
                for alvo in no.targets
                if isinstance(alvo, ast.Subscript) and _chave_accept_encoding(alvo.slice)
            ]
    return sorted(linhas)


#: O módulo que declara ``Accept-Encoding`` -> por quê.
ACCEPT_ENCODING_JUSTIFICADO = {
    "courts/stf/corte_aberta.py": (
        "identity, no pedido de um byte que informa o tamanho do arquivo: com gzip, o portal não responde ao Range"
    ),
    "utils/cache_de_arquivos.py": (
        "identity, no pedido que continua um download: o Range conta bytes do arquivo, e não os do corpo comprimido"
    ),
}


def test_headers_sem_accept_encoding():
    """Nenhum conjunto de headers do pacote declara ``Accept-Encoding``: fica o padrão do ``requests``."""
    reprovados = {
        rel: linhas
        for rel, texto in textos_do_pacote().items()
        if "accept-encoding" in texto.lower() and (linhas := _linhas_com_accept_encoding(arvore_do_pacote(rel)))
    }
    assert set(ACCEPT_ENCODING_JUSTIFICADO) <= set(reprovados), "exceção que já não declara Accept-Encoding"
    reprovados = {rel: linhas for rel, linhas in reprovados.items() if rel not in ACCEPT_ENCODING_JUSTIFICADO}
    assert not reprovados, (
        f"Accept-Encoding declarado à mão: {reprovados}. Tire a chave e deixe o padrão do requests, que só "
        "oferece br e zstd com a biblioteca que os descomprime instalada, e o urllib3 entrega cru o corpo cuja "
        "codificação não conhece."
    )


def test_o_gate_reconhece_o_accept_encoding_declarado():
    """Metateste: a chave reprova em dicionário e atribuída, em qualquer caixa; outra chave com ``br`` passa."""
    codigo = '''
HEADERS = {"Accept-Encoding": "gzip, deflate, br", "Accept": "br"}
sessao.headers.update({"accept-encoding": CODIFICACOES})
headers["Accept-Encoding"] = "gzip"
OUTROS = {"User-Agent": "br", CHAVE: "br"}
headers["Accept"] = "br"
'''
    assert _linhas_com_accept_encoding(ast.parse(codigo)) == [2, 3, 4]


CRIAM_SESSAO = {"Session", "session", "request", "get", "post", "put", "patch", "delete", "head", "options"}
"""Os nomes do ``requests`` que criam uma sessão: a classe e o pedido avulso, que cria uma por dentro."""

# caminho -> (ocorrências, motivo)
SESSOES_CRIADAS: dict[str, tuple[int, str]] = {
    "core/sessao.py": (1, "SessaoComPrazo, que nova_sessao cria com o gancho conferir_compressao"),
}


_MODULOS_QUE_CRIAM_SESSAO = {"requests", "requests.api", "requests.sessions"}


def _cria_sessao(no: ast.expr) -> bool:
    """``no`` cria uma sessão: ``requests.post``, ``requests.sessions.Session``; ``requests.codes.get``, não."""
    modulo, _, nome = ast.unparse(no).rpartition(".")
    return modulo in _MODULOS_QUE_CRIAM_SESSAO and nome in CRIAM_SESSAO


def _linhas_que_criam_sessao(arvore: ast.Module) -> list[int]:
    """As linhas de ``arvore`` que criam uma sessão do ``requests``, herdam dela ou importam o nome que a cria."""
    linhas: list[int] = []
    for no in nos_da_arvore(arvore):
        if isinstance(no, ast.Call) and _cria_sessao(no.func):
            linhas.append(no.lineno)
        elif isinstance(no, ast.ClassDef):
            linhas += [no.lineno for base in no.bases if _cria_sessao(base)]
        elif isinstance(no, ast.ImportFrom) and no.module in _MODULOS_QUE_CRIAM_SESSAO:
            linhas += [no.lineno for alias in no.names if alias.name in CRIAM_SESSAO]
    return sorted(linhas)


def test_sessao_so_por_nova_sessao():
    """Toda sessão do pacote sai de ``nova_sessao``, com o gancho que recusa a compressão que o urllib3 não descomprime.

    O ``requests.post`` avulso também conta: ele cria uma sessão sem o gancho.
    """
    reprovados = fora_das_excecoes(
        achados_no_pacote(_linhas_que_criam_sessao, pistas=("requests",)), SESSOES_CRIADAS
    )
    assert not reprovados, (
        f"Sessão do requests criada fora de core/sessao.py::nova_sessao: {reprovados}. Use nova_sessao(), que põe o "
        "gancho conferir_compressao (a compressão que o urllib3 não descomprime vira erro, e não corpo cru); "
        "o pedido avulso vai por "
        "`with nova_sessao() as sessao:`."
    )


def test_o_gate_reconhece_a_sessao_criada_fora_de_nova_sessao():
    """Metateste: a classe, a herança, o pedido avulso e o import reprovam; o resto do ``requests`` passa."""
    codigo = '''
sessao = requests.Session()
outra = requests.sessions.Session()
resposta = requests.post(URL, data=dados)
from requests import Session, get
from requests.sessions import session
class MinhaSessao(requests.Session): ...
def criar() -> requests.Session:
    return nova_sessao()
sessao.post(URL)
isinstance(x, requests.Session)
ok = requests.codes.get("ok")
from requests.adapters import HTTPAdapter
class Adaptador(requests.adapters.HTTPAdapter): ...
'''
    assert _linhas_que_criam_sessao(ast.parse(codigo)) == [2, 3, 4, 5, 5, 6, 7]  # um por nome importado
