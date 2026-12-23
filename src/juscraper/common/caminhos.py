"""Validação de componentes de caminho vindos de respostas de portais."""
from __future__ import annotations

import re

_SAFE_PATH_COMPONENT_RE = re.compile(r"[A-Za-z0-9._-]+")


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
