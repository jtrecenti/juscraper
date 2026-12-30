"""Avisos próprios da família eSAJ."""


class BuscaVaziaRepetidaWarning(UserWarning):
    """A busca do ``cjpg`` voltou sem resultados e será repetida, com pausas, antes de o zero ser aceito.

    O portal às vezes responde zero a uma busca que tem decisões (ver
    ``docs/condutas-dos-sistemas.md``).

    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=BuscaVaziaRepetidaWarning)``.
    """


class ProcessoEmOutroSistemaWarning(UserWarning):
    """A consulta trouxe a cópia que ficou no eSAJ de processos que o tribunal levou para outro sistema.

    As movimentações param no dia da mudança, e a situação da cópia parece o fim do processo (ver
    ``docs/condutas-dos-sistemas.md``). A coluna ``outro_sistema`` marca essas linhas na tabela.
    No ``baixar_acordaos_por_processo``, que não tem a coluna, o aviso traz os processos ``sem_acordao``: a decisão
    pode estar no outro sistema.

    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=ProcessoEmOutroSistemaWarning)``.
    """
