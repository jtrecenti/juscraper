"""``txtcaptcha`` falso para os testes que leem captcha de imagem (fixture ``txtcaptcha_falso`` do ``conftest.py``).

O ``txtcaptcha`` real carrega um modelo do HuggingFace; nos testes offline,
``core/captcha.py`` importa este falso, posto em ``sys.modules``.
"""
from __future__ import annotations

import sys
import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest


@dataclass(frozen=True)
class LeituraDoCaptcha:
    """Uma chamada a ``decrypt``: o arquivo temporário, os bytes gravados nele e as opções."""

    caminho: Path
    conteudo: bytes
    opcoes: dict[str, Any]


class TxtcaptchaFalso:
    """Põe um ``txtcaptcha`` falso em ``sys.modules`` e registra cada chamada a ``decrypt``.

    Attributes:
        resposta: O que ``decrypt`` devolve (``["12345"]`` por padrão); uma
            exceção é levantada.
        chamadas: As leituras feitas, em ordem.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._monkeypatch = monkeypatch
        self.resposta: Any = ["12345"]
        self.chamadas: list[LeituraDoCaptcha] = []
        monkeypatch.setitem(sys.modules, "txtcaptcha", types.SimpleNamespace(decrypt=self._decrypt))

    def _decrypt(self, caminhos: list[str], **opcoes: Any) -> Any:
        (caminho,) = caminhos
        self.chamadas.append(LeituraDoCaptcha(Path(caminho), Path(caminho).read_bytes(), opcoes))
        if isinstance(self.resposta, Exception):
            raise self.resposta
        return self.resposta

    def ausente(self) -> None:
        """Simula o pacote não instalado: ``None`` em ``sys.modules`` faz o ``import`` levantar ``ImportError``."""
        self._monkeypatch.setitem(sys.modules, "txtcaptcha", None)
