"""Junção das janelas de data de uma busca dividida: falha por janela, bloqueio e linhas repetidas.

Hoje só a divisão do eSAJ (``courts/_esaj/janelas.py``) a usa; fica em L3, e não na
família, porque ``juntar_janelas`` é o substituto documentado de ``run_chunked_search``
(guia de migração de ``docs/api-conventions.md``), reexportado de ``juscraper.utils.params``.
"""
from __future__ import annotations

from collections.abc import Callable

from juscraper.common.sob_demanda import pd

from ..core.exceptions import ColetaParcialError, causa_original
from ..core.failures import Destino, descrever_erro, destino_da_falha, falha_propaga, resumir_falhas
from ..core.tabelas import juntar_tabelas, sem_repetidos


def _pedir_janela(
    fetch_window: Callable[[str | None, str | None], pd.DataFrame],
    win_i: str | None,
    win_f: str | None,
    frames: list[pd.DataFrame],
) -> Exception | None:
    """Pede uma janela e põe em ``frames`` o que ela leu; devolve a falha dela, ``None`` sem falha.

    Raises:
        Exception: A falha que a matriz de falhas manda propagar, como veio.
    """
    try:
        frames.append(fetch_window(win_i, win_f))
    except ColetaParcialError as parcial:
        frames.append(parcial.resultado)  # janela que já falhou em parte não perde o que leu
        return parcial
    except Exception as exc:
        if falha_propaga(exc):
            raise
        return exc
    return None


def juntar_janelas(
    fetch_window: Callable[[str | None, str | None], pd.DataFrame],
    windows: list[tuple[str | None, str | None]],
    dedup_key: str | tuple[str, ...],
) -> pd.DataFrame:
    """Baixa janelas já calculadas e deduplica também o resultado de uma coleta parcial.

    A falha de uma janela entra no resumo final. Se o portal bloquear a
    coleta, as janelas seguintes entram na lista de falhas sem novo pedido.

    Raises:
        ColetaParcialError: Uma ou mais janelas falharam.
    """
    frames: list[pd.DataFrame] = []
    falhas: list[tuple[str | None, str | None, Exception]] = []
    for posicao, (win_i, win_f) in enumerate(windows):
        erro = _pedir_janela(fetch_window, win_i, win_f, frames)
        if erro is None:
            continue
        falhas.append((win_i, win_f, erro))
        # O bloqueio dentro da janela que falhou em parte (a falha original, em qualquer etapa da cadeia)
        # encerra as seguintes como o da janela inteira.
        if destino_da_falha(causa_original(erro)) is Destino.ENCERRA:
            falhas.extend((i, f, erro) for i, f in windows[posicao + 1:])
            break
    colunas = [dedup_key] if isinstance(dedup_key, str) else list(dedup_key)
    df = sem_repetidos(juntar_tabelas(frames, frames[0] if frames else pd.DataFrame(columns=colunas)), dedup_key)
    if falhas:
        resumo = resumir_falhas(
            [f"{i} a {f}: {descrever_erro(exc)}" for i, f, exc in falhas],
            f"de {len(windows)} janela(s)",
        )
        raise ColetaParcialError(
            f"auto_chunk: {resumo} As {len(windows) - len(falhas)} janela(s) que passaram, e o que as "
            "janelas com falha parcial leram, estão no atributo .resultado do erro; .falhas lista todas "
            "as que falharam.",
            resultado=df,
            falhas=falhas,
        ) from falhas[0][2]
    return df
