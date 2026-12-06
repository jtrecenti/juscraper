"""Funções auxiliares de download (gravação em disco, etc.)."""
from __future__ import annotations

import contextlib
from pathlib import Path

from juscraper.core.failures import MOTIVO_ERRO_DE_GRAVACAO, ErroComMotivo


class ErroDeGravacaoError(OSError, ErroComMotivo):
    """O ``OSError`` de :func:`gravar_arquivo`, com os mesmos ``errno``, mensagem e arquivo.

    Separa a falha de disco dos outros ``OSError`` de um download (as exceções
    do ``requests`` também herdam dele), para os lotes que a convertem em
    linha com :data:`~juscraper.core.failures.MOTIVO_ERRO_DE_GRAVACAO`, o
    ``motivo`` da classe. O erro original fica em ``__cause__``.
    """

    motivo = MOTIVO_ERRO_DE_GRAVACAO


def temporario(destino: Path) -> Path:
    """O arquivo temporário em que :func:`gravar_arquivo` grava antes de renomear para ``destino``."""
    return destino.with_suffix(".tmp")


def gravar_arquivo(conteudo: bytes, destino: Path) -> Path:
    """Grava ``conteudo`` em ``destino`` por arquivo temporário renomeado.

    Um erro no meio (disco cheio, sem permissão) não deixa arquivo truncado
    nem apaga o que já estava em ``destino``. Cria as pastas de ``destino``
    que faltam.

    Raises:
        ErroDeGravacaoError: O ``OSError`` da criação das pastas ou da gravação.
    """
    provisorio = temporario(destino)
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        provisorio.write_bytes(conteudo)
        provisorio.replace(destino)
    except OSError as exc:
        with contextlib.suppress(OSError):
            provisorio.unlink(missing_ok=True)
        raise erro_de_gravacao(exc) from exc
    return destino


def gravar_textos(destinos: dict[Path, str]) -> None:
    """Grava cada texto no seu destino, em UTF-8: todos ou nenhum.

    Todos os temporários (o destino com o sufixo trocado por ``.tmp``) são
    gravados antes da primeira renomeação: um erro de disco no segundo não
    deixa o primeiro com o nome final, lido depois como o conjunto inteiro.
    Cria as pastas que faltam.

    Raises:
        ErroDeGravacaoError: O ``OSError`` da criação das pastas, da gravação
            ou da renomeação; os temporários são apagados.
    """
    temporarios = {destino: temporario(destino) for destino in destinos}
    try:
        for destino, texto in destinos.items():
            destino.parent.mkdir(parents=True, exist_ok=True)
            temporarios[destino].write_text(texto, encoding="utf-8")
        for destino, provisorio in temporarios.items():
            provisorio.replace(destino)
    except OSError as exc:
        for provisorio in temporarios.values():
            with contextlib.suppress(OSError):
                provisorio.unlink(missing_ok=True)
        raise erro_de_gravacao(exc) from exc


def erro_de_gravacao(exc: OSError) -> ErroDeGravacaoError:
    """O :class:`ErroDeGravacaoError` com o ``errno``, a mensagem e o arquivo de ``exc``; levantar ``from exc``."""
    erro = ErroDeGravacaoError(*exc.args)
    if exc.filename is not None:
        # ``args`` não traz o arquivo, que entra na mensagem.
        erro.filename, erro.filename2 = exc.filename, exc.filename2
    return erro
