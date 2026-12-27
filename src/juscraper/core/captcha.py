"""Leitura de captcha de imagem pelo ``txtcaptcha``, do extra opcional ``[captcha]``.

O ``txtcaptcha`` lê a imagem de um arquivo, e não de bytes, então a imagem
passa por um arquivo temporário criado por ``tempfile.NamedTemporaryFile``:
criação atômica, nome imprevisível e sem seguir symlink criado antes no
diretório temporário (#271, CWE-377). O arquivo sai do disco depois da
leitura, mesmo quando ela falha.

Sem o pacote, sai :class:`~juscraper.core.exceptions.TxtcaptchaAusenteError`,
com o tribunal e o que instalar na mensagem.

A leitura roda com o oneDNN (``mkldnn``) do torch desligado: com ele, o torch
2.16.0 num Mac Apple Silicon levantava ``RuntimeError: could not create a
primitive`` no modelo do ``txtcaptcha``, em toda imagem; sem ele, a mesma
imagem foi lida (21/12/2026, ``tests/tjmg/samples/cjsg/captcha.png``).
"""
from __future__ import annotations

import contextlib
import importlib.util
import sys
import tempfile
import threading
from collections.abc import Generator
from pathlib import Path
from types import ModuleType
from typing import Any, cast

from .exceptions import TxtcaptchaAusenteError, importando_extra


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
    with importando_extra(TxtcaptchaAusenteError(tribunal)):
        import txtcaptcha  # noqa: PLC0415 - extra opcional
    return cast(ModuleType, txtcaptcha)  # o pacote não tem tipos (override do mypy)


def txtcaptcha_instalado() -> bool:
    """Se o ``txtcaptcha`` está instalado, sem o importar (ele carrega o torch).

    Para o raspador que só às vezes precisa ler um captcha e segue sem ele.
    """
    if "txtcaptcha" in sys.modules:
        return sys.modules["txtcaptcha"] is not None
    return importlib.util.find_spec("txtcaptcha") is not None


# A chave do oneDNN é do processo: duas leituras em threads trocariam o valor uma da outra.
_ONEDNN = threading.Lock()


@contextlib.contextmanager
def _sem_onednn() -> Generator[None, None, None]:
    """Desliga o oneDNN do torch durante o bloco e devolve o valor de antes; uma leitura por vez.

    O torch é o que o ``txtcaptcha`` já carregou; sem ele em ``sys.modules``
    (o ``txtcaptcha`` falso dos testes), o bloco roda sem mudança.
    """
    torch = sys.modules.get("torch")
    if torch is None:
        yield
        return
    # ``torch.backends.mkldnn.flags`` avisaria de TF32 a cada leitura.
    mkldnn = torch.backends.mkldnn
    with _ONEDNN:
        antes = mkldnn.enabled
        mkldnn.enabled = False
        try:
            yield
        finally:
            mkldnn.enabled = antes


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
        with _sem_onednn():
            lidos = txtcaptcha.decrypt([str(caminho)], **opcoes)
    finally:
        caminho.unlink(missing_ok=True)
    if not isinstance(lidos, list):
        return str(lidos)
    return str(lidos[0]) if lidos else ""
