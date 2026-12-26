"""A pesquisa que o portal só responde em mais de uma busca, como a das duas instâncias do ``cjsg``."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from typing import TYPE_CHECKING, TypeVar

from ...core.exceptions import ColetaParcialError
from ...core.failures import descrever_erro, texto_do_erro
from ...core.tabelas import juntar_tabelas
from .parcial import levantar_coleta_parcial

if TYPE_CHECKING:
    import pandas as pd

    from .retomada import Retomada

_Busca = TypeVar("_Busca")
_Pagina = TypeVar("_Pagina")


def baixar_em_sequencia(
    buscas: Mapping[str, _Busca],
    baixar: Callable[[_Busca, Retomada | None], list[_Pagina]],
    ler: Callable[[list[_Pagina]], pd.DataFrame],
    *,
    tribunal: str,
    retomada: Retomada | None,
) -> list[_Pagina]:
    """As páginas de cada uma das ``buscas``, uma depois da outra; ``paginas=`` vale para cada uma.

    Uma busca só grava na raiz da pasta de ``retomada``, como antes de a pesquisa se dividir. Com mais de uma, cada
    uma tem a sua parte da pasta. A falha de uma busca leva em ``.resultado`` também as páginas das anteriores.

    Args:
        buscas: O nome de cada busca e o que a distingue das outras, como a origem ou os campos da instância.
        baixar: Baixa as páginas de uma busca, com a parte da pasta que cabe a ela.
        ler: Lê as páginas baixadas, para o ``.resultado`` do erro.
        tribunal: Sigla, para a mensagem.
        retomada: A pasta da coleta; ``None`` sem ela.

    Raises:
        ColetaParcialError: Uma busca falhou depois de outra terminar, ou no meio dela. A mensagem diz qual falhou e
            as que não começaram.
        Exception: A falha que repetir não resolve, ou a que veio antes de qualquer página, sobe como veio.
    """
    if len(buscas) == 1:
        return baixar(next(iter(buscas.values())), retomada)
    baixadas: list[_Pagina] = []
    nomes = list(buscas)
    for posicao, (nome, busca) in enumerate(buscas.items(), start=1):
        try:
            baixadas += baixar(busca, None if retomada is None else retomada.parte(nome))
        except Exception as exc:
            parou = f"{tribunal}: a coleta parou na busca {nome}"
            if faltam := nomes[posicao:]:
                parou += f", e não começou a busca {', '.join(faltam)}"
            if isinstance(exc, ColetaParcialError):
                resultado = partial(_com_as_anteriores, ler, baixadas, exc)
                mensagem = f"{parou}. {texto_do_erro(exc)}"
                raise ColetaParcialError(mensagem, resultado=resultado, falhas=exc.falhas) from exc
            mensagem = (
                f"{parou} ({descrever_erro(exc)}). As páginas das buscas anteriores estão, já lidas, no atributo "
                ".resultado do erro."
            )
            levantar_coleta_parcial(ler, baixadas, exc, partial(str, mensagem))
            exc.add_note(f"{parou}.")
            raise
    return baixadas


def _com_as_anteriores(
    ler: Callable[[list[_Pagina]], pd.DataFrame], anteriores: list[_Pagina], exc: ColetaParcialError
) -> pd.DataFrame:
    """O parcial de ``exc`` depois das páginas das buscas anteriores, que com a pasta já estão nele."""
    if not anteriores:
        return exc.resultado
    return juntar_tabelas([ler(anteriores), exc.resultado], exc.resultado)
