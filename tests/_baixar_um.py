"""O download em lote com uma linha só, para os contratos de cada documento.

A API pública só tem o lote, que não levanta a falha de uma linha: põe o motivo em
``motivo_falha``. :func:`baixar_um` devolve o caminho ou levanta a exceção da linha,
para o teste conferir a classe e a mensagem com ``pytest.raises``.
"""
from __future__ import annotations

import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

import pandas as pd

from juscraper.core.failures import COLUNA_MOTIVO_FALHA, motivo_do_item
from juscraper.utils import lote as _lote


def baixar_um(lote: Callable[..., pd.DataFrame], diretorio: str | Path | None = None, **linha: Any) -> str:
    """O caminho do documento de ``linha`` (coluna → valor), baixado por ``lote``, como ``tjba.baixar_acordaos``.

    Raises:
        Exception: A falha da linha, com o ``motivo_falha`` que o lote lhe deu já conferido.
    """
    erros: list[Exception] = []
    baixar_linha = _lote._baixar_linha  # noqa: SLF001 - o laço comum dos lotes, onde a exceção ainda existe

    def guardando_o_erro(baixar: Callable[[Any], str], *args: Any) -> Any:
        def baixar_e_guardar(item: Any) -> str:
            try:
                return baixar(item)
            except Exception as exc:
                erros.append(exc)
                raise

        return baixar_linha(baixar_e_guardar, *args)

    with mock.patch.object(_lote, "_baixar_linha", guardando_o_erro), warnings.catch_warnings():
        # O aviso agregado das falhas: aqui, a própria exceção sobe.
        warnings.filterwarnings("ignore", message=r"\w+\.baixar_\w+: 1 download")
        baixada = lote(pd.DataFrame({coluna: [valor] for coluna, valor in linha.items()}), diretorio).iloc[0]
    caminho = next(valor for coluna, valor in baixada.items() if str(coluna).startswith("caminho_"))
    if erros:
        (erro,) = erros
        assert (caminho, baixada[COLUNA_MOTIVO_FALHA]) == (None, motivo_do_item(erro))
        raise erro
    assert baixada[COLUNA_MOTIVO_FALHA] is None
    assert isinstance(caminho, str)
    return caminho
