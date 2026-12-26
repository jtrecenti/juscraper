"""Pasta completa volta sem requisição: a coleta já completa de ``retomada=`` só lê a pasta.

Para cada cenário de ``CENARIOS`` (``tests/_retomada_pasta_completa.py``), uma coleta pequena grava a pasta, a mesma
chamada é repetida e não pode pedir nada ao portal: nem a página, nem a sessão, nem o formulário, nem a lista de opções,
nem o token. O raspador que pede algo antes do laço (``coleta_completa`` antes de abrir a busca, ou o pedido de preparo
dentro do primeiro pedido de página) só o pede quando há página a pedir. Que todo método público com ``retomada`` tem
cenário, teste que o cobre ou motivo, confere ``tests/test_retomada_pasta_completa_gates.py``.

Nos downloads em lote (``DOWNLOADS_EM_LOTE``), o mesmo cenário confere também que a pasta completa volta de outra pasta
corrente e que o arquivo gravado que sumiu do destino é baixado de novo.
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd
import pytest
import responses

from tests._retomada_pasta_completa import CENARIOS, DOWNLOADS_EM_LOTE, caminhos_gravados

pytestmark = pytest.mark.usefixtures("txtcaptcha_falso")  # o do TJMG; nos demais, não é usado

_SEM_ARQUIVO = [chave for chave in CENARIOS if chave not in DOWNLOADS_EM_LOTE]


@pytest.mark.parametrize("chave", _SEM_ARQUIVO, ids=[".".join(chave) for chave in _SEM_ARQUIVO])
# O cenário do TJMG passa do teto de propósito, e a coleta que grava a pasta avisa da divisão.
@pytest.mark.filterwarnings("ignore:TJMG. a busca tem .* resultados:UserWarning")
@responses.activate
def test_pasta_completa_volta_sem_requisicao(chave, mocker, tmp_path):
    mocker.patch("time.sleep")
    chamar = CENARIOS[chave](mocker)
    pasta = tmp_path / "pasta"

    gravada = chamar(pasta)
    assert responses.calls, "a coleta que grava a pasta tem de pedir algo ao portal"
    responses.calls.reset()

    repetida = chamar(pasta)

    assert not responses.calls, [f"{c.request.method} {c.request.url}" for c in responses.calls]
    if isinstance(gravada, dict):  # o cpopg devolve as tabelas por nome
        assert list(repetida) == list(gravada)
        assert all(repetida[nome].equals(tabela) for nome, tabela in gravada.items())
    else:
        assert repetida.equals(gravada) if isinstance(gravada, pd.DataFrame) else repetida == gravada


@pytest.mark.parametrize("chave", list(DOWNLOADS_EM_LOTE), ids=[".".join(chave) for chave in DOWNLOADS_EM_LOTE])
@responses.activate
def test_download_em_lote_completo_nao_pede_nada_e_baixa_de_novo_o_arquivo_apagado(
    chave, mocker, tmp_path, monkeypatch
):
    """A pasta completa volta sem pedido, de outra pasta corrente; o arquivo que sumiu é baixado de novo.

    Com ``diretorio`` relativo, o caminho vai absoluto para a pasta: sem isso, retomar de outra pasta corrente não
    acharia os arquivos. Sem o ``refazer`` do laço (``arquivo_sumiu``), a retomada devolveria o caminho do arquivo
    apagado, sem ``motivo_falha``.
    """
    mocker.patch("time.sleep")
    chamar = DOWNLOADS_EM_LOTE[chave](mocker)
    uma, outra = tmp_path / "uma", tmp_path / "outra"
    uma.mkdir()
    monkeypatch.chdir(uma)
    gravada = chamar(Path("pasta"))
    assert responses.calls, "a coleta que grava a pasta tem de pedir algo ao portal"
    caminhos = caminhos_gravados(gravada)
    assert caminhos, "a coleta que grava a pasta tem de gravar arquivo"
    assert all(Path(caminho).is_absolute() for caminho in caminhos)
    shutil.copytree(uma / "pasta", outra / "pasta")
    responses.calls.reset()

    monkeypatch.chdir(outra)
    pd.testing.assert_frame_equal(chamar(Path("pasta")), gravada)
    assert not responses.calls, [f"{c.request.method} {c.request.url}" for c in responses.calls]

    monkeypatch.chdir(uma)
    apagado = Path(caminhos[-1])
    conteudo = apagado.read_bytes()
    apagado.unlink()
    pd.testing.assert_frame_equal(chamar(Path("pasta")), gravada)
    assert responses.calls, "a retomada tem de pedir de novo o arquivo apagado"
    assert apagado.read_bytes() == conteudo
