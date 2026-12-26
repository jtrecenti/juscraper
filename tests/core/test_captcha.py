"""Leitura de captcha de imagem pelo ``txtcaptcha`` (``core/captcha.py``), com a regressão #271 (CWE-377)."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import types

import pytest

from juscraper.core.captcha import decifrar_captcha, exigir_txtcaptcha
from juscraper.core.exceptions import ExtraAusenteError, TxtcaptchaAusenteError
from tests._ast_do_pacote import arvores_do_pacote_com, importa_modulo, nos_da_arvore
from tests._txtcaptcha_falso import TxtcaptchaFalso

PNG = b"\x89PNG\r\n\x1a\nimagem do captcha"


def test_grava_em_temporario_atomico_e_apaga_depois(txtcaptcha_falso: TxtcaptchaFalso) -> None:
    """#271: a imagem vai para um arquivo de nome imprevisível no tempdir, que existe na leitura e some depois."""
    txtcaptcha_falso.resposta = ["12345", "outra"]

    assert decifrar_captcha(PNG, tribunal="TJMG", mask="[0-9]", length=5) == "12345"

    (leitura,) = txtcaptcha_falso.chamadas
    assert leitura.conteudo == PNG
    assert leitura.opcoes == {"mask": "[0-9]", "length": 5}
    assert os.path.realpath(leitura.caminho.parent) == os.path.realpath(tempfile.gettempdir())
    assert leitura.caminho.name.startswith("tjmg_captcha_")
    assert leitura.caminho.suffix == ".png"
    # O nome previsível de antes de #271 era ``tjmg_captcha_<timestamp>.png``.
    assert not re.fullmatch(r"tjmg_captcha_\d+\.png", leitura.caminho.name)
    assert not leitura.caminho.exists()


def test_apaga_o_temporario_quando_a_leitura_falha(txtcaptcha_falso: TxtcaptchaFalso) -> None:
    txtcaptcha_falso.resposta = RuntimeError("modelo quebrado")

    with pytest.raises(RuntimeError, match="modelo quebrado"):
        decifrar_captcha(PNG, tribunal="TRF6")

    assert not txtcaptcha_falso.chamadas[0].caminho.exists()


def test_leitura_fora_de_lista_vira_texto(txtcaptcha_falso: TxtcaptchaFalso) -> None:
    txtcaptcha_falso.resposta = 12345

    assert decifrar_captcha(PNG, tribunal="TRF6") == "12345"


@pytest.mark.parametrize("resposta", [[], [""]], ids=["lista-vazia", "texto-vazio"])
def test_leitura_vazia_vira_codigo_vazio(txtcaptcha_falso: TxtcaptchaFalso, resposta: list[str]) -> None:
    """Sem leitura, o código vazio vai ao portal, que o recusa como errado, e o raspador pede outra imagem.

    Antes, ``[]`` levantava ``IndexError``, que no lote virava ``resposta_inesperada``
    em vez de ``captcha_esgotado``.
    """
    txtcaptcha_falso.resposta = resposta

    assert decifrar_captcha(PNG, tribunal="TRF6") == ""


def test_sem_txtcaptcha_levanta_o_erro_comum(txtcaptcha_falso: TxtcaptchaFalso) -> None:
    """Um erro só, que é ``ImportError`` (o do TRF6) e ``RuntimeError`` (o do TJMG), com o que instalar."""
    assert issubclass(TxtcaptchaAusenteError, ExtraAusenteError)
    assert issubclass(TxtcaptchaAusenteError, ImportError)
    assert issubclass(TxtcaptchaAusenteError, RuntimeError)
    txtcaptcha_falso.ausente()

    for chamada in (lambda: exigir_txtcaptcha("TRF6"), lambda: decifrar_captcha(PNG, tribunal="TRF6")):
        with pytest.raises(TxtcaptchaAusenteError) as erro:
            chamada()
        assert erro.value.tribunal == "TRF6"
        assert erro.value.name == "txtcaptcha"
        assert str(erro.value).startswith("TRF6: ")
        assert (erro.value.pacote, erro.value.extra) == ("txtcaptcha", "captcha")
        assert "pip install 'juscraper[captcha]'" in str(erro.value)
        assert isinstance(erro.value.__cause__, ImportError)
    assert txtcaptcha_falso.chamadas == []


def _onednn_durante_a_leitura(monkeypatch: pytest.MonkeyPatch) -> tuple:
    """Um torch falso com o oneDNN ligado e a lista do valor dele em cada ``decrypt`` do txtcaptcha falso."""
    mkldnn = types.SimpleNamespace(enabled=True)
    monkeypatch.setitem(sys.modules, "torch", types.SimpleNamespace(backends=types.SimpleNamespace(mkldnn=mkldnn)))
    durante: list[bool] = []
    txtcaptcha = sys.modules["txtcaptcha"]
    decrypt = txtcaptcha.decrypt

    def decrypt_anotado(*args, **kwargs):
        durante.append(mkldnn.enabled)
        return decrypt(*args, **kwargs)

    monkeypatch.setattr(txtcaptcha, "decrypt", decrypt_anotado)
    return mkldnn, durante


@pytest.mark.usefixtures("txtcaptcha_falso")
def test_le_com_o_onednn_desligado_e_o_devolve_depois(monkeypatch) -> None:
    """Com o oneDNN ligado, o torch 2.16.0 num Mac Apple Silicon não lia captcha ("could not create a primitive")."""
    mkldnn, durante = _onednn_durante_a_leitura(monkeypatch)

    assert decifrar_captcha(PNG, tribunal="TJMG") == "12345"

    assert durante == [False]
    assert mkldnn.enabled is True


def test_devolve_o_onednn_tambem_quando_a_leitura_falha(monkeypatch, txtcaptcha_falso: TxtcaptchaFalso) -> None:
    mkldnn, durante = _onednn_durante_a_leitura(monkeypatch)
    txtcaptcha_falso.resposta = RuntimeError("modelo quebrado")

    with pytest.raises(RuntimeError, match="modelo quebrado"):
        decifrar_captcha(PNG, tribunal="TJMG")

    assert durante == [False]
    assert mkldnn.enabled is True


@pytest.mark.usefixtures("txtcaptcha_falso")
def test_exigir_txtcaptcha_devolve_o_modulo() -> None:
    assert exigir_txtcaptcha("TJMG") is sys.modules["txtcaptcha"]


def test_txtcaptcha_so_importado_no_helper() -> None:
    """Fora de ``core/captcha.py``, o raspador lê o captcha por ``decifrar_captcha``.

    O TRF6 e o TJMG tinham cada um a sua cópia do import, do arquivo
    temporário (#271) e da limpeza, já diferentes entre si.
    """
    fora = [
        f"{modulo}:{no.lineno}"
        for modulo, arvore in arvores_do_pacote_com("txtcaptcha").items()
        if modulo != "core/captcha.py"
        for no in nos_da_arvore(arvore)
        if importa_modulo(no, "txtcaptcha")
    ]
    assert fora == []
