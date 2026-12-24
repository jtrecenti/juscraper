"""Pasta completa volta sem requisição: a coleta já completa de ``retomada=`` só lê a pasta.

Para cada cenário de ``CENARIOS`` (``tests/_retomada_pasta_completa.py``), uma coleta pequena grava a pasta, a mesma
chamada é repetida e não pode pedir nada ao portal: nem a página, nem a sessão, nem o formulário, nem a lista de opções,
nem o token. O raspador que pede algo antes do laço (``coleta_completa`` antes de abrir a busca, ou o pedido de preparo
dentro do primeiro pedido de página) só o pede quando há página a pedir. Que todo método público com ``retomada`` tem
cenário, teste que o cobre ou motivo, confere ``tests/test_retomada_pasta_completa_gates.py``.
"""
from __future__ import annotations

import pandas as pd
import pytest
import responses

from tests._retomada_pasta_completa import CENARIOS

pytestmark = pytest.mark.usefixtures("txtcaptcha_falso")  # o do TJMG; nos demais, não é usado


@pytest.mark.parametrize("chave", list(CENARIOS), ids=[".".join(chave) for chave in CENARIOS])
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
