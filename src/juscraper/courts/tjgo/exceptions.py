"""Avisos do TJGO."""


class DecisoesNaoListadasWarning(UserWarning):
    """A coleta completa do ``cjsg`` trouxe menos decisões que o total que o portal informa.

    O Projudi conta decisões que não lista: as páginas vêm com menos itens que o tamanho pedido, e nenhuma outra página
    traz os que faltam (``docs/condutas-dos-sistemas.md``, "Decisão contada, mas não listada"). A
    mensagem diz as linhas trazidas e o total e, na busca com mais de 10.000 resultados, que o portal só entrega os
    10.000 primeiros. Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este
    aviso: ``warnings.filterwarnings("ignore", category=DecisoesNaoListadasWarning)``.
    """
