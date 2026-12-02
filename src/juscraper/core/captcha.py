"""Leitura de captcha de imagem pelo ``txtcaptcha``, o extra opcional ``[tjmg]``.

O ``txtcaptcha`` lê a imagem de um arquivo, e não de bytes, então a imagem
passa por um arquivo temporário criado por ``tempfile.NamedTemporaryFile``:
criação atômica, nome imprevisível e sem seguir symlink criado antes no
diretório temporário (#271, CWE-377). O arquivo sai do disco depois da
leitura, mesmo quando ela falha.

Cada raspador confere antes o pacote com :func:`exigir_txtcaptcha`, com a
exceção e a mensagem que já publica, antes de ir à rede.
"""
from __future__ import annotations

import importlib
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any


def _importar_txtcaptcha() -> ModuleType:
    """O pacote ``txtcaptcha``, importado só quando um captcha vai ser lido (extra opcional)."""
    return importlib.import_module("txtcaptcha")


def exigir_txtcaptcha(ausente: Exception) -> None:
    """Levanta ``ausente`` (encadeando o ``ImportError``) quando o ``txtcaptcha`` não está instalado.

    Args:
        ausente: O erro que o raspador publica para o pacote ausente, com o
            que instalar na mensagem.
    """
    try:
        _importar_txtcaptcha()
    except ImportError as exc:
        raise ausente from exc


def decifrar_captcha(png: bytes, *, prefixo: str = "captcha_", **opcoes: Any) -> str:
    """Lê o texto do captcha na imagem ``png`` com ``txtcaptcha.decrypt``.

    Args:
        png: Os bytes da imagem.
        prefixo: Início do nome do arquivo temporário, que identifica o
            raspador no diretório temporário.
        **opcoes: Repassadas a ``txtcaptcha.decrypt``, como ``mask`` e
            ``length``.

    Returns:
        A primeira leitura devolvida pelo ``txtcaptcha``.

    Raises:
        ImportError: O ``txtcaptcha`` não está instalado; o raspador o confere
            antes por :func:`exigir_txtcaptcha`.
    """
    txtcaptcha = _importar_txtcaptcha()
    with tempfile.NamedTemporaryFile(mode="wb", prefix=prefixo, suffix=".png", delete=False) as arquivo:
        arquivo.write(png)
        caminho = Path(arquivo.name)
    try:
        lidos = txtcaptcha.decrypt([str(caminho)], **opcoes)
    finally:
        caminho.unlink(missing_ok=True)
    return str(lidos[0] if isinstance(lidos, list) else lidos)
