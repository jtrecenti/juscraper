"""Avisos do TJBA."""


class DecisoesRepetidasWarning(UserWarning):
    """A tabela do ``cjsg`` traz a mesma decisão mais de uma vez, e outra decisão pode ter ficado de fora.

    O portal desempata de um jeito diferente a cada pedido as decisões publicadas no mesmo dia (ver
    ``docs/condutas-dos-sistemas.qmd``, "Ordem que se embaralha entre as páginas"). Subclasse de
    ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=DecisoesRepetidasWarning)``.
    """


class DecisoesNaoServidasWarning(UserWarning):
    """A coleta completa do ``cjsg`` ficou com menos decisões distintas que o total que o portal informa.

    O portal desempata de um jeito diferente a cada pedido as decisões publicadas no mesmo dia, e o raspador pede as
    páginas de novo até somarem o total; duas passadas seguidas sem decisão nova as encerram. Em 14/03/2024, o portal
    informa 1.020 decisões e serve 1.016 (``docs/condutas-dos-sistemas.qmd``, "Ordem que se embaralha entre as
    páginas"). Subclasse de ``UserWarning``, para silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=DecisoesNaoServidasWarning)``.
    """
