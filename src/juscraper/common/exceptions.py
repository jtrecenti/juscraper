"""Classes dos avisos sobre o escopo e a contagem da busca: em ``common``, porque os schemas também os emitem."""


class ContagemInexataWarning(UserWarning):
    """Aviso de que o total do ``count_only=True`` não é o número de linhas que a coleta completa traria.

    Diz se ele é um mínimo, um máximo ou uma aproximação, e por quê; o mesmo está em ``limite`` e ``ressalva`` do
    :class:`~juscraper.common.contagem_previa.TotalDeResultados`. Subclasse de ``UserWarning``, para silenciar só
    este aviso: ``warnings.filterwarnings("ignore", category=ContagemInexataWarning)``.
    """


class BuscaIncompletaWarning(UserWarning):
    """Aviso de que a busca alcança um período em que a busca do portal tinha poucas decisões ou nenhuma.

    Sai no ``cjsg`` dos tribunais com ``LACUNAS_CJSG`` e do STM, no ``cjpg`` do TJTO e no ``listar_decisoes`` do
    Falcão, com a data da medição, uma vez por chamada. Subclasse de ``UserWarning``, para silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=BuscaIncompletaWarning)``.
    """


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

    Sai no ``cjsg`` do TJSC, do TJRN, do TRF2 e do TRF4. Subclasse de ``UserWarning``, para silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=TermoSoNaEmentaWarning)``.
    """
