"""Leitura de captcha de imagem pelo ``txtcaptcha``, do extra opcional ``[captcha]`` (alias ``[tjmg]``).

O ``txtcaptcha`` lê a imagem de um arquivo, e não de bytes, então a imagem
passa por um arquivo temporário criado por ``tempfile.NamedTemporaryFile``:
criação atômica, nome imprevisível e sem seguir symlink criado antes no
diretório temporário (#271, CWE-377). O arquivo sai do disco depois da
leitura, mesmo quando ela falha.

Sem o pacote, sai :class:`~juscraper.core.exceptions.TxtcaptchaAusenteError`,
com o tribunal e o que instalar na mensagem.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any, cast

from .exceptions import TxtcaptchaAusenteError


def exigir_txtcaptcha(tribunal: str) -> ModuleType:
    """O módulo ``txtcaptcha``, ou ``TxtcaptchaAusenteError`` quando ele não está instalado.

    O raspador que precisa falhar antes de ir à rede chama esta função
    primeiro; :func:`decifrar_captcha` a chama de novo.

    Args:
        tribunal: Sigla do tribunal, que vai na mensagem do erro.

    Raises:
        TxtcaptchaAusenteError: O ``txtcaptcha`` não está instalado (com o
            ``ImportError`` original encadeado).
    """
    try:
        import txtcaptcha  # noqa: PLC0415 - extra opcional
    except ImportError as exc:
        raise TxtcaptchaAusenteError(tribunal) from exc
    return cast(ModuleType, txtcaptcha)  # o pacote não tem tipos (override do mypy)


def decifrar_captcha(png: bytes, *, tribunal: str, **opcoes: Any) -> str:
    """Lê o texto do captcha na imagem ``png`` com ``txtcaptcha.decrypt``.

    A leitura vazia (``[]`` ou ``[""]``) sai como ``""``, e quem chama a trata
    como código errado: o laço de tentativas pede outra imagem até
    ``CaptchaEsgotadoError``. O TRF6 e o TJMG mandam o código vazio ao portal,
    que o recusa como um código errado (conferido ao vivo em 02/12/2026);
    raspador novo cujo portal responda outra coisa ao código vazio precisa
    tratá-lo antes de enviar.

    Args:
        png: Os bytes da imagem.
        tribunal: Sigla do tribunal, que vai na mensagem do erro e no início
            do nome do arquivo temporário (``"tjmg_captcha_..."``).
        **opcoes: Repassadas a ``txtcaptcha.decrypt``, como ``mask`` e
            ``length``.

    Returns:
        A primeira leitura devolvida pelo ``txtcaptcha``.

    Raises:
        TxtcaptchaAusenteError: O ``txtcaptcha`` não está instalado.
    """
    txtcaptcha = exigir_txtcaptcha(tribunal)
    prefixo = f"{tribunal.lower()}_captcha_"
    with tempfile.NamedTemporaryFile(mode="wb", prefix=prefixo, suffix=".png", delete=False) as arquivo:
        arquivo.write(png)
        caminho = Path(arquivo.name)
    try:
        lidos = txtcaptcha.decrypt([str(caminho)], **opcoes)
    finally:
        caminho.unlink(missing_ok=True)
    if not isinstance(lidos, list):
        return str(lidos)
    return str(lidos[0]) if lidos else ""
