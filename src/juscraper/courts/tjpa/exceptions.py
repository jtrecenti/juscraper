"""Avisos próprios do TJPA."""


class FiltroDeDataIncompletoWarning(UserWarning):
    """O filtro de data deixa de fora decisões que o índice do TJPA guarda sem essa data.

    O índice grava a data ausente como 01/01/1970: as decisões monocráticas
    julgadas desde 2022 não têm data de julgamento, e a maior parte das
    decisões não tem data de publicação (sondagem de 18/12/2026). A busca com
    ``data_julgamento_*`` (com decisões monocráticas no ``tipo``) ou com
    ``data_publicacao_*`` traz só as que têm a data.

    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=FiltroDeDataIncompletoWarning)``.
    """
