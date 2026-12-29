"""Avisos próprios do DataJud."""


class NumerosNaoEncontradosWarning(UserWarning):
    """Parte dos números pedidos em ``numero_processo`` não veio do ``listar_processos``.

    O DataJud não tem todos os processos, e a falta varia com o tribunal e com o ano
    (ver ``docs/condutas-dos-sistemas.md``).

    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=NumerosNaoEncontradosWarning)``.
    """
