"""Gate de ``utils/params.py``: todo nome público está no ``__all__``.

O comportamento da normalização dos parâmetros fica em ``tests/utils/test_params_normalizacao.py``.
"""
from juscraper.utils import params
from tests._ast_do_pacote import arvores_do_pacote, nomes_publicos


def test_all_de_params_lista_todo_nome_publico():
    """Nome público novo em ``params.py`` precisa entrar no ``__all__``."""
    assert nomes_publicos(arvores_do_pacote()["utils/params.py"]) - set(params.__all__) == set()
