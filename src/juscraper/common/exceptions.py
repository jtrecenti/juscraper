"""Classes dos avisos sobre o escopo do ``cjsg``: em ``common``, porque os schemas dos raspadores também os emitem."""


class EscoposDiferentesWarning(UserWarning):
    """Aviso de que ``jus.cjsg`` junta tribunais que buscam conjuntos diferentes de decisões.

    As contagens por tribunal não são comparáveis (ver ``docs/varios-tribunais.md``). Subclasse de ``UserWarning``,
    para quem já sabe disso silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=EscoposDiferentesWarning)``.
    """


class MonocraticasDeForaWarning(UserWarning):
    """Aviso de que a busca do ``cjsg``, como pedida, deixa de fora decisões monocráticas que o portal tem.

    Sai no TJMT, com a contagem, e no TJBA. Subclasse de ``UserWarning``, para silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=MonocraticasDeForaWarning)``.
    """


class TermoSoNaEmentaWarning(UserWarning):
    """Aviso de que o termo é procurado na ementa, que monocráticas e sentenças quase nunca têm.

    Sai no ``cjsg`` do TJSC e do TJRN. Subclasse de ``UserWarning``, para silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=TermoSoNaEmentaWarning)``.
    """
