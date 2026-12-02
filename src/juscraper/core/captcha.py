"""Leitura de captcha de imagem pelo ``txtcaptcha``, o extra opcional ``[tjmg]``.

O ``txtcaptcha`` lê a imagem de um arquivo, e não de bytes, então a imagem
passa por um arquivo temporário criado por ``tempfile.NamedTemporaryFile``:
criação atômica, nome imprevisível e sem seguir symlink criado antes no
diretório temporário (#271, CWE-377). O arquivo sai do disco depois da
leitura, mesmo quando ela falha.

Sem o pacote, sai o erro que cada raspador publica (``ausente``), com o que
instalar na mensagem.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any, cast


def exigir_txtcaptcha(ausente: Exception) -> ModuleType:
    """O módulo ``txtcaptcha``; levanta ``ausente`` (encadeando o ``ImportError``) quando ele não está instalado.

    O raspador que precisa falhar antes de ir à rede chama esta função
    primeiro; :func:`decifrar_captcha` a chama de novo.

    Args:
        ausente: O erro que o raspador publica para o pacote ausente, com o
            que instalar na mensagem.
    """
    try:
        import txtcaptcha  # noqa: PLC0415 - extra opcional
    except ImportError as exc:
        raise ausente from exc
    return cast(ModuleType, txtcaptcha)  # o pacote não tem tipos (override do mypy)


def decifrar_captcha(png: bytes, *, ausente: Exception, prefixo: str = "captcha_", **opcoes: Any) -> str:
    """Lê o texto do captcha na imagem ``png`` com ``txtcaptcha.decrypt``.

    Args:
        png: Os bytes da imagem.
        ausente: O erro levantado quando o ``txtcaptcha`` não está instalado
            (ver :func:`exigir_txtcaptcha`).
        prefixo: Início do nome do arquivo temporário, que identifica o
            raspador no diretório temporário.
        **opcoes: Repassadas a ``txtcaptcha.decrypt``, como ``mask`` e
            ``length``.

    Returns:
        A primeira leitura devolvida pelo ``txtcaptcha``.
    """
    txtcaptcha = exigir_txtcaptcha(ausente)
    with tempfile.NamedTemporaryFile(mode="wb", prefix=prefixo, suffix=".png", delete=False) as arquivo:
        arquivo.write(png)
        caminho = Path(arquivo.name)
    try:
        lidos = txtcaptcha.decrypt([str(caminho)], **opcoes)
    finally:
        caminho.unlink(missing_ok=True)
    return str(lidos[0] if isinstance(lidos, list) else lidos)
