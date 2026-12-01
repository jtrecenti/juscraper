"""Módulo de utilitários do juscraper. Contém funções auxiliares diversas."""

import re

from ..core.avisos import avisar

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


def sanitize_filename(filename: str) -> str:
    """Remove ou substitui caracteres de uma string que não são adequados para nomes de arquivo.

    Deprecada a partir da 0.7.0, com remoção prevista na 0.8.0, sem
    substituto: nenhuma parte do juscraper a usa. Emite ``DeprecationWarning``.

    Permite letras, números, espaços, hífens, underscores e pontos. Substitui sequências
    de caracteres inválidos por um único underscore. Remove underscores no início ou fim
    do nome.
    """
    avisar(
        "juscraper.utils.sanitize_filename está deprecada e vai deixar de existir, sem substituto. "
        "Se precisar dela, copie a função para o seu código.",
        DeprecationWarning,
    )
    # Remove caracteres inválidos, substituindo por underscore
    # Permite letras (incluindo acentuadas), números, espaços, hífens, underscores, pontos.
    # Caracteres como / \ : * ? " < > | são problemáticos
    filename = re.sub(r'[^a-zA-Z0-9_\-. ]', '_', filename)
    # Substitui múltiplos underscores (ou espaços que viraram underscores) por um único underscore
    filename = re.sub(r'_+', '_', filename)
    # Remove underscores no início ou fim do nome
    filename = filename.strip('_')
    if not filename:  # Se o nome do arquivo ficar vazio após a sanitização
        filename = "default_filename"
    return filename
