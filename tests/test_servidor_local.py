"""Gate: servidor de socket local em teste usa ``servidor_local`` de ``tests/_helpers.py``.

A regra está em CONTRIBUTING.md > **Tests** > **Estrutura e samples**. Até
15/12/2026 a suíte tinha quatro servidores com o mesmo laço accept → recv →
responder, escritos à mão em ``tests/core/test_http.py`` e
``tests/test_extras_reais.py``; dois esperavam no ``accept()`` sem prazo, e a
thread ficava presa quando o cliente não vinha. O gate reprova, fora do
helper, o ``socket.create_server`` e o ``.accept()``, que é o próprio laço,
qualquer que seja o socket que escuta (o ``ThreadingHTTPServer`` aceita
dentro da biblioteca padrão e fica de fora).
"""

import ast

from tests._ast_do_pacote import arquivos_dos_testes

HELPER = "_helpers.py"


# ``loop.create_server`` do asyncio é outra coisa.
CRIA_SERVIDOR = {"socket.create_server", "create_server"}


def _servidor_a_mao(chamada: ast.Call) -> bool:
    funcao = chamada.func
    return ast.unparse(funcao) in CRIA_SERVIDOR or (isinstance(funcao, ast.Attribute) and funcao.attr == "accept")


def _violacoes(arvore: ast.AST) -> list[int]:
    return [no.lineno for no in ast.walk(arvore) if isinstance(no, ast.Call) and _servidor_a_mao(no)]


def test_servidor_de_socket_local_so_pelo_helper():
    violacoes = []
    for arquivo, rel in arquivos_dos_testes():
        texto = arquivo.read_text(encoding="utf-8")
        # Só a árvore do arquivo que cita a chamada: ler a suíte toda pela AST custaria ~2 s.
        if rel != HELPER and ("create_server" in texto or ".accept(" in texto):
            violacoes += [f"tests/{rel}:{linha}" for linha in _violacoes(ast.parse(texto))]
    assert not violacoes, "Servidor de socket fora de tests/_helpers.py (use servidor_local): " + ", ".join(violacoes)


def test_gate_do_servidor_local_ve_cada_forma():
    codigo = """
socket.create_server(("127.0.0.1", 0))
create_server(("127.0.0.1", 0))
conexao, _ = servidor.accept()
socket.create_connection(("127.0.0.1", 80))
loop.create_server(fabrica, "127.0.0.1", 0)
"""
    assert _violacoes(ast.parse(codigo)) == [2, 3, 4]
