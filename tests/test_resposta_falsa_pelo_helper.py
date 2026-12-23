"""Gate: ``requests.Response`` falsa em teste sai de ``resposta_falsa``, em ``tests/_helpers.py``.

Até o #1283, cada arquivo montava a sua: ``requests.Response()`` com o
``status_code`` e o corpo postos à mão (pelo ``_content`` privado, ou sem
corpo nenhum, com ``content`` ``None``), o ``Mock(spec=requests.Response)``
sem ``text`` nem ``json()`` de verdade, uma subclasse que sobrescrevia
``text``, e três ``_http_error`` iguais ao ``erro_http``. A ``resposta_falsa``
lê o corpo de ``raw``, como o ``requests`` lê do transporte, e o
``erro_http`` a usa. O gate reprova, fora de ``tests/_helpers.py``, a
chamada de ``requests.Response``, o ``spec=`` com ela e a subclasse.
"""

import ast

from tests._ast_do_pacote import arvore_do_teste, textos_dos_testes

HELPER = "_helpers.py"
RESPONSE = {"requests.Response", "Response", "requests.models.Response"}
MOCKS = {"Mock", "MagicMock", "NonCallableMock", "NonCallableMagicMock", "create_autospec"}


def _e_response(no: ast.AST) -> bool:
    return ast.unparse(no) in RESPONSE


def _monta_response(no: ast.Call | ast.ClassDef) -> bool:
    """Chamada de ``Response``, ``spec=``/``spec_set=`` ou ``create_autospec`` com ela, ou subclasse dela."""
    if isinstance(no, ast.ClassDef):
        return any(map(_e_response, no.bases))
    # O 1º argumento de ``Mock``, ``MagicMock`` e ``create_autospec`` é o ``spec``.
    posicional = ast.unparse(no.func).rsplit(".", 1)[-1] in MOCKS and any(map(_e_response, no.args[:1]))
    nomeado = any(kw.arg in {"spec", "spec_set"} and _e_response(kw.value) for kw in no.keywords)
    return _e_response(no.func) or posicional or nomeado


def _violacoes(arvore: ast.AST) -> list[int]:
    nos = (no for no in ast.walk(arvore) if isinstance(no, ast.Call | ast.ClassDef))
    return sorted(no.lineno for no in nos if _monta_response(no))


def test_response_falsa_so_pelo_helper():
    violacoes = []
    for rel, texto in textos_dos_testes().items():
        # Todo achado cita ``Response``: só a árvore desses arquivos.
        if rel != HELPER and "Response" in texto:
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
resposta_falsa(b"", 200)
def f() -> requests.Response: ...
isinstance(x, requests.Response)
"""
    assert _violacoes(ast.parse(codigo)) == [2, 3, 4, 5, 6, 7, 8]
