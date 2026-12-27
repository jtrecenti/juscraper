"""Avisos e erros do STJ."""
from __future__ import annotations


class PrimeiroDownloadWarning(UserWarning):
    """Aviso do tamanho do que vai ser baixado de um órgão que ainda não está no cache.

    Subclasse de ``UserWarning``, para silenciar só este aviso:
    ``warnings.filterwarnings("ignore", category=PrimeiroDownloadWarning)``.
    """


class OrgaoForaDoCacheError(LookupError):
    """A busca com ``atualizar=False`` pede um órgão cujos espelhos ainda não foram todos baixados."""
