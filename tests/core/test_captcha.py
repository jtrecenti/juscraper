"""Leitura de captcha de imagem pelo ``txtcaptcha`` (``core/captcha.py``), com a regressão #271 (CWE-377)."""
from __future__ import annotations

import ast
import os
import re
import sys
import tempfile
import types
from pathlib import Path
from typing import Any, TypeGuard

import pytest

from juscraper.core.captcha import decifrar_captcha, exigir_txtcaptcha
from tests._ast_do_pacote import arvores_do_pacote

PNG = b"\x89PNG\r\n\x1a\nimagem do captcha"
_AUSENTE = RuntimeError("instale o txtcaptcha")


def _txtcaptcha_falso(monkeypatch: pytest.MonkeyPatch, resposta: Any) -> list[dict[str, Any]]:
    """Põe um ``txtcaptcha`` falso em ``sys.modules`` e devolve o registro de cada chamada a ``decrypt``."""
    vistos: list[dict[str, Any]] = []

    def decrypt(caminhos: list[str], **opcoes: Any) -> Any:
        (caminho,) = caminhos
        vistos.append({
            "caminho": caminho,
            "conteudo": Path(caminho).read_bytes(),
            "opcoes": opcoes,
        })
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    monkeypatch.setitem(sys.modules, "txtcaptcha", types.SimpleNamespace(decrypt=decrypt))
    return vistos


def test_grava_em_temporario_atomico_e_apaga_depois(monkeypatch: pytest.MonkeyPatch) -> None:
    """#271: a imagem vai para um arquivo de nome imprevisível no tempdir, que existe na leitura e some depois."""
    vistos = _txtcaptcha_falso(monkeypatch, ["12345", "outra"])

    assert decifrar_captcha(PNG, ausente=_AUSENTE, prefixo="tjmg_captcha_", mask="[0-9]", length=5) == "12345"

    (visto,) = vistos
    caminho = Path(visto["caminho"])
    assert visto["conteudo"] == PNG
    assert visto["opcoes"] == {"mask": "[0-9]", "length": 5}
    assert os.path.realpath(caminho.parent) == os.path.realpath(tempfile.gettempdir())
    assert caminho.name.startswith("tjmg_captcha_")
    assert caminho.suffix == ".png"
    # O nome previsível de antes de #271 era ``tjmg_captcha_<timestamp>.png``.
    assert not re.fullmatch(r"tjmg_captcha_\d+\.png", caminho.name)
    assert not caminho.exists()


def test_apaga_o_temporario_quando_a_leitura_falha(monkeypatch: pytest.MonkeyPatch) -> None:
    vistos = _txtcaptcha_falso(monkeypatch, RuntimeError("modelo quebrado"))

    with pytest.raises(RuntimeError, match="modelo quebrado"):
        decifrar_captcha(PNG, ausente=_AUSENTE)

    assert not Path(vistos[0]["caminho"]).exists()


def test_leitura_fora_de_lista_vira_texto(monkeypatch: pytest.MonkeyPatch) -> None:
    _txtcaptcha_falso(monkeypatch, 12345)

    assert decifrar_captcha(PNG, ausente=_AUSENTE) == "12345"


def test_sem_txtcaptcha_levanta_o_erro_do_raspador(monkeypatch: pytest.MonkeyPatch) -> None:
    """Cada raspador mantém a exceção que publica (``ImportError`` no TRF6, ``RuntimeError`` no TJMG)."""
    # ``None`` em ``sys.modules`` faz o ``import`` levantar ``ImportError``.
    monkeypatch.setitem(sys.modules, "txtcaptcha", None)

    for chamada in (lambda: exigir_txtcaptcha(_AUSENTE), lambda: decifrar_captcha(PNG, ausente=_AUSENTE)):
        with pytest.raises(RuntimeError, match="instale") as erro:
            chamada()
        assert isinstance(erro.value.__cause__, ImportError)


def test_exigir_txtcaptcha_devolve_o_modulo(monkeypatch: pytest.MonkeyPatch) -> None:
    _txtcaptcha_falso(monkeypatch, ["1"])

    assert exigir_txtcaptcha(_AUSENTE) is sys.modules["txtcaptcha"]


def _importa_txtcaptcha(no: ast.AST) -> TypeGuard[ast.Import | ast.ImportFrom]:
    """``import txtcaptcha`` ou ``from txtcaptcha import ...``."""
    if isinstance(no, ast.Import):
        return any(alias.name.split(".")[0] == "txtcaptcha" for alias in no.names)
    return isinstance(no, ast.ImportFrom) and (no.module or "").split(".")[0] == "txtcaptcha"


def test_txtcaptcha_so_importado_no_helper() -> None:
    """Fora de ``core/captcha.py``, o raspador lê o captcha por ``decifrar_captcha``.

    O TRF6 e o TJMG tinham cada um a sua cópia do import, do arquivo
    temporário (#271) e da limpeza, já diferentes entre si.
    """
    fora = [
        f"{modulo}:{no.lineno}" for modulo, arvore in arvores_do_pacote().items() if modulo != "core/captcha.py"
        for no in ast.walk(arvore)
        if _importa_txtcaptcha(no)
    ]
    assert fora == []
