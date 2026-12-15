"""Gate: servidor de socket local em teste usa ``servidor_local`` de ``tests/_helpers.py``.

Até 15/12/2026 a suíte tinha quatro servidores com o mesmo laço accept → recv
→ responder, escritos à mão em ``tests/core/test_http.py`` e
``tests/test_extras_reais.py``; dois esperavam no ``accept()`` sem prazo, e a
thread ficava presa quando o cliente não vinha. O helper põe prazo no
``accept`` e em cada leitura e fecha o socket ao sair (CONTRIBUTING.md >
**Tests** > **Estrutura e samples**). O gate reprova ``socket.create_server``
fora dele.
"""

import ast

from tests._ast_do_pacote import arquivos_dos_testes, nome_chamado

HELPER = "_helpers.py"


def _violacoes(arvore: ast.AST) -> list[int]:
    return [no.lineno for no in ast.walk(arvore) if isinstance(no, ast.Call) and nome_chamado(no) == "create_server"]


def test_servidor_de_socket_local_so_pelo_helper():
    violacoes = [
        f"tests/{rel}:{linha}"
        for arquivo, rel in arquivos_dos_testes()
        if rel != HELPER
        for linha in _violacoes(ast.parse(arquivo.read_text(encoding="utf-8")))
    ]
    assert not violacoes, "socket.create_server fora de tests/_helpers.py (use servidor_local): " + ", ".join(violacoes)


def test_gate_do_servidor_local_ve_cada_forma():
    codigo = """
socket.create_server(("127.0.0.1", 0))
create_server(("127.0.0.1", 0))
socket.create_connection(("127.0.0.1", 80))
"""
    assert _violacoes(ast.parse(codigo)) == [2, 3]
