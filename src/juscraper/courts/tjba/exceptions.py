"""Avisos do TJBA."""


class AcordaosDoSajForaWarning(UserWarning):
    """A busca do ``cjsg`` sem as monocráticas deixa de fora os acórdãos do SAJ, que o portal rotula assim.

    São as decisões das Câmaras publicadas de 2012 a junho de 2022 (ver ``docs/condutas-dos-sistemas.md``, "Acórdão
    sem o voto, e acórdão com rótulo de monocrática"). Subclasse de ``UserWarning``, para quem já sabe disso silenciar
    só este aviso: ``warnings.filterwarnings("ignore", category=AcordaosDoSajForaWarning)``.
    """


class DecisoesRepetidasWarning(UserWarning):
    """A tabela do ``cjsg`` traz a mesma decisão mais de uma vez.

    A que vem duas vezes na mesma página é cópia: o portal guarda em dobro muitas decisões do SAJ e do Projudi, e
    nenhuma outra ficou de fora por isso (``docs/condutas-dos-sistemas.md``, "A mesma decisão guardada duas vezes").
    A que vem em páginas diferentes pode ser cópia ou ter tomado o lugar de outra, porque o portal desempata de um
    jeito diferente a cada pedido as decisões publicadas no mesmo dia ("Ordem que se embaralha entre as páginas").
    A mensagem conta as duas à parte, salvo na tabela lida de uma pasta de ``retomada``. Subclasse de
    ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=DecisoesRepetidasWarning)``.
    """


class DecisoesNaoServidasWarning(UserWarning):
    """A coleta completa do ``cjsg`` não explica todo o total que o portal informa.

    O portal desempata de um jeito diferente a cada pedido as decisões publicadas no mesmo dia, e o raspador pede as
    páginas de novo até as decisões distintas e as cópias da mesma página somarem o total; duas passadas seguidas sem
    decisão nova as encerram. O que sobra são cópias separadas em páginas diferentes ou decisões que ficaram de fora
    (``docs/condutas-dos-sistemas.md``, "A mesma decisão guardada duas vezes"). Com ``tamanho_pagina=1000``, as
    cópias caem quase todas na mesma página e são reconhecidas. Subclasse de ``UserWarning``, para silenciar só este
    aviso:
    ``warnings.filterwarnings("ignore", category=DecisoesNaoServidasWarning)``.
    """
