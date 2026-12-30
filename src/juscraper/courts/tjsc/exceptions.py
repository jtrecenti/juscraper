"""Avisos do TJSC."""


class PrimeiroGrauDesdeNovembroWarning(UserWarning):
    """A busca alcança novembro de 2026 em diante, quando as decisões de varas e juizados entraram em massa.

    O salto na contagem é do portal, e não do tribunal (``docs/condutas-dos-sistemas.md``, "O primeiro grau que entra
    na busca de um mês para o outro"). Sai na busca de todos os tipos de documento, no inteiro teor ou sem termo; na
    ementa, que esses documentos quase nunca têm, não. Subclasse de ``UserWarning``, para quem já sabe disso silenciar
    só este aviso: ``warnings.filterwarnings("ignore", category=PrimeiroGrauDesdeNovembroWarning)``.
    """
