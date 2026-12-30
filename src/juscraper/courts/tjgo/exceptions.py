"""Avisos do TJGO."""


class AcervoIncompletoWarning(UserWarning):
    """A busca do Projudi só tem uma parte das decisões do TJGO, em todos os anos medidos.

    Sai em toda busca do ``cjsg``, porque nenhum filtro contorna a falta: o que o portal não recebeu não aparece nem
    pelo número do processo (``docs/condutas-dos-sistemas.md``, "Meses com quase nenhuma decisão, ou nenhuma").
    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=AcervoIncompletoWarning)``.
    """


class DecisoesNaoListadasWarning(UserWarning):
    """O ``cjsg`` trouxe menos decisões que as que o portal conta: na coleta completa ou na última página pedida.

    O Projudi conta decisões que não lista: as páginas vêm com menos itens que o tamanho pedido, e nenhuma outra página
    traz os que faltam (``docs/condutas-dos-sistemas.md``, "Decisão contada, mas não listada"). A
    mensagem diz as linhas trazidas e o total e, na busca com mais de 10.000 resultados, que o portal só entrega os
    10.000 primeiros. Com ``paginas``, o aviso só sai quando a última página da busca é pedida e vem sem nenhuma
    decisão; a mensagem diz quantas o portal conta nela.
    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=DecisoesNaoListadasWarning)``.
    """
