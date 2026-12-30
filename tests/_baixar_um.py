"""O download em lote com uma linha só, para os contratos de cada documento.

A API pública só tem o lote, que não levanta a falha de uma linha: põe o motivo em
``motivo_falha`` e a exceção no log. :func:`baixar_um` devolve o caminho ou levanta
essa exceção, para o teste conferir a classe e a mensagem com ``pytest.raises``.
"""
from __future__ import annotations

import logging
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd

from juscraper.core.failures import COLUNA_MOTIVO_FALHA, motivo_do_item


class _FalhasDoLote(logging.Handler):
    """Guarda as exceções que o laço dos lotes (``utils/lote.py``) registra."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.erros: list[Exception] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.funcName == "_baixar_linha" and isinstance(record.args, tuple):
            self.erros += [arg for arg in record.args if isinstance(arg, Exception)]


def baixar_um(lote: Callable[..., pd.DataFrame], diretorio: str | Path | None = None, **linha: Any) -> str:
    """O caminho do documento de ``linha`` (coluna → valor), baixado por ``lote``, como ``tjba.baixar_acordaos``.

    Raises:
        Exception: A falha da linha, a mesma que o lote registrou, com o ``motivo_falha`` conferido.
    """
    falhas = _FalhasDoLote()
    raiz = logging.getLogger("juscraper")
    nivel = raiz.level
    raiz.addHandler(falhas)
    raiz.setLevel(logging.INFO)
    try:
        with warnings.catch_warnings():
            # O aviso agregado das falhas: aqui, a própria exceção sobe.
            warnings.filterwarnings("ignore", message=r"\w+\.baixar_\w+: 1 download")
            baixada = lote(pd.DataFrame({coluna: [valor] for coluna, valor in linha.items()}), diretorio).iloc[0]
    finally:
        raiz.setLevel(nivel)
        raiz.removeHandler(falhas)
    caminho = next(valor for coluna, valor in baixada.items() if str(coluna).startswith("caminho_"))
    if falhas.erros:
        (erro,) = falhas.erros
        assert (caminho, baixada[COLUNA_MOTIVO_FALHA]) == (None, motivo_do_item(erro))
        raise erro
    assert baixada[COLUNA_MOTIVO_FALHA] is None
    assert isinstance(caminho, str)
    return caminho
