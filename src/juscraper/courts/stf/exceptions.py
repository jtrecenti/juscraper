"""Avisos próprios do STF."""


class LinhaComVariasDecisoesWarning(UserWarning):
    """O ``listar_decisoes`` trouxe linhas que valem por mais de uma decisão.

    O STF junta decisões iguais numa linha só, a de um dos processos, e põe as outras
    numa lista "no mesmo sentido". O número de decisões está em ``n_decisoes``, e os
    outros processos, em ``processos_mesmo_sentido`` (ver ``docs/stf.md``).

    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=LinhaComVariasDecisoesWarning)``.
    """
