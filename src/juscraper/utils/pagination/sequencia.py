"""A pesquisa que o portal só responde em mais de uma busca, como a das duas instâncias do ``cjsg``."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, TypeVar

from ...core.exceptions import ColetaParcialError
from ...core.failures import descrever_erro
from ...core.tabelas import juntar_tabelas
from .parcial import levantar_coleta_parcial

if TYPE_CHECKING:
    import pandas as pd

    from .retomada import Retomada

_Pagina = TypeVar("_Pagina")


def baixar_em_sequencia(
    buscas: Mapping[str, Callable[[Retomada | None], list[_Pagina]]],
    ler: Callable[[list[_Pagina]], pd.DataFrame],
    *,
    tribunal: str,
    retomada: Retomada | None,
) -> list[_Pagina]:
    """As páginas de cada uma das ``buscas``, uma depois da outra; ``paginas=`` vale para cada uma.

    Uma busca só grava na raiz da pasta de ``retomada``, como antes de a pesquisa se dividir. Com mais de uma, cada
    uma tem a sua parte da pasta. A falha de uma busca leva em ``.resultado`` também as páginas das anteriores.

    Args:
        buscas: O nome de cada busca e a função que a baixa, com a parte da pasta que cabe a ela.
        ler: Lê as páginas baixadas, para o ``.resultado`` do erro.
        tribunal: Sigla, para a mensagem.
        retomada: A pasta da coleta; ``None`` sem ela.

    Raises:
        ColetaParcialError: Uma busca falhou depois de outra terminar, ou no meio dela. Uma nota diz qual falhou e
            as que não começaram.
        Exception: A falha que repetir não resolve, ou a que veio antes de qualquer página, sobe como veio.
    """
    if len(buscas) == 1:
        return next(iter(buscas.values()))(retomada)
    baixadas: list[_Pagina] = []
    nomes = list(buscas)
    for posicao, (nome, baixar) in enumerate(buscas.items(), start=1):
        try:
            baixadas += baixar(None if retomada is None else retomada.parte(nome))
        except Exception as exc:
            parou = f"{tribunal}: a coleta parou na busca {nome}"
            if faltam := nomes[posicao:]:
                parou += f", e não começou a busca {', '.join(faltam)}"
            _levar_as_anteriores(baixadas, ler, exc, parou)
            raise
    return baixadas


def _levar_as_anteriores(
    baixadas: list[_Pagina], ler: Callable[[list[_Pagina]], pd.DataFrame], exc: Exception, parou: str
) -> None:
    """Põe o que as buscas anteriores trouxeram no ``ColetaParcialError`` de ``exc``, ou levanta um com elas."""
    if isinstance(exc, ColetaParcialError):
        if baixadas:  # com a pasta, a lista vem vazia, e o ``.resultado`` já é o que ela guarda
            anteriores = ler(baixadas)
            exc.ajustar_resultado(lambda parcial: juntar_tabelas([anteriores, parcial], parcial))
        exc.add_note(f"{parou}.")
        return
    levantar_coleta_parcial(
        ler, baixadas, exc,
        lambda: f"{parou} ({descrever_erro(exc)}). As páginas das buscas anteriores estão, já lidas, no atributo "
        ".resultado do erro.",
    )
