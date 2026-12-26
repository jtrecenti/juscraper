"""O que os métodos do TJSP que somam duas consultas dividem: a subpasta de cada uma e a falha da segunda."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from juscraper.common.sob_demanda import pd

from ...core.exceptions import ColetaParcialError
from ...core.failures import descrever_erro
from ...utils.pagination import levantar_coleta_parcial


def subpasta(retomada: str | Path | None, consulta: str) -> Path | None:
    """A subpasta de ``consulta`` (``"eproc"``, ``"cposg"``) na pasta de ``retomada``; ``None`` sem ela."""
    return None if retomada is None else Path(retomada) / consulta


def somar_a_segunda(
    primeira: pd.DataFrame,
    buscar: Callable[[], pd.DataFrame],
    juntar: Callable[[pd.DataFrame], pd.DataFrame],
    parou: str,
    linhas_de: str,
) -> pd.DataFrame:
    """``juntar`` das linhas que ``buscar`` traz, com as de ``primeira``, que já terminou.

    A falha em ``buscar`` sai como ``ColetaParcialError``, com as linhas de
    ``primeira`` (e as da segunda já baixadas) em ``.resultado``. ``parou`` e
    ``linhas_de`` completam a mensagem dela.
    """
    try:
        segunda = buscar()
    except ColetaParcialError as erro:
        erro.ajustar_resultado(juntar)
        raise
    except Exception as exc:
        mensagem = (
            f"TJSP: {parou} ({descrever_erro(exc)}). As linhas do {linhas_de} vão no atributo .resultado; com "
            "retomada=, a repetição baixa só o que falta."
        )
        levantar_coleta_parcial(lambda _: primeira, [primeira], exc, lambda: mensagem)
        raise
    return juntar(segunda)
