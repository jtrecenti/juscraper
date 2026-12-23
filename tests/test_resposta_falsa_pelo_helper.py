"""Gate: ``requests.Response`` falsa em teste sai de ``resposta_falsa`` (ou ``erro_http``), em ``tests/_helpers.py``.

Fora dele, reprova a chamada de ``Response``, o ``Mock``/``create_autospec`` com ela de ``spec`` e a subclasse.
"""

import ast
import re

from tests._ast_do_pacote import arvore_do_teste, nome_chamado, nome_de, nos_da_arvore, textos_dos_testes

HELPER = "_helpers.py"
MOCKS = {"Mock", "MagicMock", "NonCallableMock", "NonCallableMagicMock", "create_autospec"}
# Todo achado cita ``Response`` como palavra: só a árvore desses arquivos (não ``InvalidJSONResponseError``).
CITA_RESPONSE = re.compile(r"\bResponse\b")


def _e_response(no: ast.AST) -> bool:
    return nome_de(no) == "Response"


def _monta_response(no: ast.Call | ast.ClassDef) -> bool:
    """Chamada de ``Response``, ``spec=``/``spec_set=`` ou ``Mock``/``create_autospec`` com ela, ou subclasse dela."""
    if isinstance(no, ast.ClassDef):
        return any(map(_e_response, no.bases))
    # O 1º argumento de ``Mock``, ``MagicMock`` e ``create_autospec`` é o ``spec``.
    posicional = nome_chamado(no) in MOCKS and any(map(_e_response, no.args[:1]))
    nomeado = any(kw.arg in {"spec", "spec_set"} and _e_response(kw.value) for kw in no.keywords)
    return _e_response(no.func) or posicional or nomeado


def _violacoes(arvore: ast.AST) -> list[int]:
    nos = (no for no in nos_da_arvore(arvore) if isinstance(no, ast.Call | ast.ClassDef))
    return sorted(no.lineno for no in nos if _monta_response(no))


def test_response_falsa_so_pelo_helper():
    violacoes = []
    for rel, texto in textos_dos_testes().items():
        if rel != HELPER and CITA_RESPONSE.search(texto):
            violacoes += [f"tests/{rel}:{linha}" for linha in _violacoes(arvore_do_teste(rel))]
    assert not violacoes, (
        "requests.Response montada fora de tests/_helpers.py (use resposta_falsa, ou erro_http para o "
        "HTTPError): " + ", ".join(violacoes)
    )


def test_gate_da_resposta_falsa_ve_cada_forma():
    codigo = """
requests.Response()
Response()
Mock(spec=requests.Response, content=b"")
MagicMock(spec_set=Response)
create_autospec(requests.Response)
class _R(requests.Response): ...
mock.MagicMock(requests.Response)
models.Response()
resposta_falsa(b"", 200)
InvalidJSONResponseError(URL, 200, 3)
def f() -> requests.Response: ...
isinstance(x, requests.Response)
"""
    assert _violacoes(ast.parse(codigo)) == [2, 3, 4, 5, 6, 7, 8, 9]
