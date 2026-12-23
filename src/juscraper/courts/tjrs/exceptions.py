"""Avisos próprios do TJRS."""


class SemInteiroTeorDoEprocWarning(UserWarning):
    """A busca no inteiro teor do ``cjsg`` alcança o período do eproc, cujas decisões ela não acha.

    O portal só procura no texto das decisões do sistema anterior ao eproc
    (ver ``docs/condutas-dos-sistemas.md``).

    Subclasse de ``UserWarning``, para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=SemInteiroTeorDoEprocWarning)``.
    """
