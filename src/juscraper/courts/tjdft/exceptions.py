"""Avisos próprios do TJDFT."""


class MonocraticasSemDataDeJulgamentoWarning(UserWarning):
    """O filtro por data de julgamento deixa de fora todas as decisões monocráticas do TJDFT.

    A API não preenche a data de julgamento delas (ver
    ``docs/condutas-dos-sistemas.md``).

    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=MonocraticasSemDataDeJulgamentoWarning)``.
    """
