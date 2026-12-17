"""Avisos do TJBA."""


class DecisoesRepetidasWarning(UserWarning):
    """A tabela do ``cjsg`` traz a mesma decisão mais de uma vez, e outra decisão pode ter ficado de fora.

    O portal desempata de um jeito diferente a cada pedido as decisões publicadas no mesmo dia (ver
    ``docs/condutas-dos-sistemas.qmd``, "Ordem que se embaralha entre as páginas"). Subclasse de
    ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=DecisoesRepetidasWarning)``.
    """
