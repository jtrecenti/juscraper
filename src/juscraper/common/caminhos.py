"""Caminhos: componentes vindos de respostas de portais e a entrada dos ``*_parse``."""
from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

_T = TypeVar("_T")

_SAFE_PATH_COMPONENT_RE = re.compile(r"[A-Za-z0-9._-]+")


def pasta_de_cache(nome: str) -> Path:
    """A pasta padrão do cache ``nome``: ``$XDG_CACHE_HOME/juscraper/<nome>``, ou ``~/.cache/juscraper/<nome>``."""
    base = os.environ.get("XDG_CACHE_HOME")
    return (Path(base) if base else Path("~/.cache").expanduser()) / "juscraper" / nome


def safe_path_component(value: object, *, field: str = "identificador") -> str:
    r"""Valida que ``value`` é seguro como um único componente de path.

    Identificadores vindos de respostas de tribunais (``cdProcesso``,
    ``cdAcordao``, ``processo.codigo``) são tratados como não confiáveis:
    um valor com separador de path (``/``, ``\\``), segmento ``..`` ou
    vazio nunca é legítimo — significa resposta maliciosa, MITM ou bug
    upstream — e deve falhar alto em vez de gravar fora do diretório de
    download (path traversal). Refs #269.

    Note:
        O retorno é seguro apenas como componente de path (uso em
        ``os.path.join``/``open``). Não use como argumento de linha de
        comando: um valor legítimo pode começar com ``-`` (ex.: ``"-rf"``)
        e ser interpretado como flag por um shell.

    Args:
        value: identificador bruto (str ou coercível para str).
        field: nome do campo, usado na mensagem de erro.

    Returns:
        O ``value`` como ``str`` quando seguro.

    Raises:
        ValueError: quando ``value`` não é feito só de ``[A-Za-z0-9._-]`` (um ``\n`` no fim
            também reprova) ou é ``"."`` / ``".."``.
    """
    s = str(value)
    if not _SAFE_PATH_COMPONENT_RE.fullmatch(s) or s in (".", ".."):
        raise ValueError(
            f"{field} inválido para uso em path: {value!r}. "
            "Esperado apenas caracteres alfanuméricos, '.', '-' e '_'."
        )
    return s


def ler_arquivo_ou_pasta(path: str | Path, ler_arquivo: Callable[[Path], _T], ler_pasta: Callable[[Path], _T]) -> _T:
    """O ``ler_arquivo`` de ``path``, quando é um arquivo, ou o ``ler_pasta``, quando é uma pasta.

    É a entrada de caminho dos ``*_parse`` que aceitam um arquivo baixado ou a
    pasta deles: o caminho que não existe não chega ao ``ler_pasta``, que o
    leria como uma pasta sem arquivo e devolveria a tabela vazia.

    Raises:
        FileNotFoundError: Quando ``path`` não existe ou não é arquivo nem
            pasta acessível.
    """
    caminho = Path(path)
    if caminho.is_file():
        return ler_arquivo(caminho)
    if caminho.is_dir():
        return ler_pasta(caminho)
    raise FileNotFoundError(f"Caminho não encontrado ou inacessível: {caminho}")
