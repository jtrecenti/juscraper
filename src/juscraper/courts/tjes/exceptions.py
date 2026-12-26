"""Avisos do TJES."""


class DecisoesRepetidasWarning(UserWarning):
    """O portal guarda em dobro parte das sentenças e das decisões monocráticas do PJe.

    As cópias têm o mesmo processo, o mesmo documento (``id_bin``) e o mesmo texto, com outro ``id``
    (``docs/condutas-dos-sistemas.md``, "A mesma decisão guardada duas vezes"). A coleta completa do ``cjpg`` e do
    ``cjsg`` (``paginas=None``) deixa uma linha de cada; com ``paginas=``, a tabela fica como o portal a entrega. A
    mensagem diz qual dos dois aconteceu, e quantas são. Subclasse de ``UserWarning``, para quem já sabe disso
    silenciar só este aviso: ``warnings.filterwarnings("ignore", category=DecisoesRepetidasWarning)``.
    """
