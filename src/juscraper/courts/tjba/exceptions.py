"""Avisos do TJBA."""


class AcordaosDoSajForaWarning(UserWarning):
    """A busca do ``cjsg`` sem as monocráticas deixa de fora os acórdãos do SAJ, que o portal rotula assim.

    São as decisões das Câmaras publicadas de 2012 a junho de 2022 (ver ``docs/condutas-dos-sistemas.md``, "Acórdão
    sem o voto, e acórdão com rótulo de monocrática"). Subclasse de ``UserWarning``, para quem já sabe disso silenciar
    só este aviso: ``warnings.filterwarnings("ignore", category=AcordaosDoSajForaWarning)``.
    """


class DecisoesRepetidasWarning(UserWarning):
    """A tabela do ``cjsg`` traz a mesma decisão mais de uma vez, e outra decisão pode ter ficado de fora.

    O portal desempata de um jeito diferente a cada pedido as decisões publicadas no mesmo dia (ver
    ``docs/condutas-dos-sistemas.md``, "Ordem que se embaralha entre as páginas"). Subclasse de
    ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=DecisoesRepetidasWarning)``.
    """


class DecisoesNaoServidasWarning(UserWarning):
    """A coleta completa do ``cjsg`` ficou com menos decisões distintas que o total que o portal informa.

    O portal desempata de um jeito diferente a cada pedido as decisões publicadas no mesmo dia, e o raspador pede as
    páginas de novo até somarem o total; duas passadas seguidas sem decisão nova as encerram. Em 14/03/2024, o portal
    informa 1.020 decisões e serve 1.016 (``docs/condutas-dos-sistemas.md``, "Ordem que se embaralha entre as
    páginas"). Subclasse de ``UserWarning``, para silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=DecisoesNaoServidasWarning)``.
    """
