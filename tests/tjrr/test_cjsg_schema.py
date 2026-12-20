"""Validação do :class:`InputCJSGTJRR` antes de qualquer pedido."""
from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from juscraper.courts.tjrr.schemas import InputCJSGTJRR
from juscraper.schemas.mixins import MENSAGEM_UMA_DATA_SO


@pytest.mark.parametrize("numero", ["0854582-31.2024.8.23.0010", "08545823120248230010", "0010.24.123456-7"])
def test_numero_processo_cnj_ou_siscom(numero):
    assert InputCJSGTJRR(pesquisa="", numero_processo=numero).numero_processo == numero


@pytest.mark.parametrize(
    "numero",
    ["123", "0854582-31.2024.8", "sem digito", "proc 08545823120248230010", "0854582-31.2024.8.23.0010X"],
)
def test_numero_processo_com_outra_quantidade_de_digitos_levanta(numero):
    with pytest.raises(ValidationError, match="numero_processo"):
        InputCJSGTJRR(pesquisa="", numero_processo=numero)


def test_datas_de_julgamento_e_de_publicacao_juntas_levantam():
    """O portal tem um intervalo de datas só; o "Procedimento" diz a que data ele vale."""
    with pytest.raises(ValidationError, match=re.escape(MENSAGEM_UMA_DATA_SO)):
        InputCJSGTJRR(pesquisa="", data_julgamento_inicio="01/06/2025", data_publicacao_fim="30/06/2025")


@pytest.mark.parametrize("campo", ["relator", "orgao_julgador"])
@pytest.mark.parametrize("valor", [[""], ["FULANO", " "], ["FULANO", None]])
def test_item_vazio_na_lista_e_recusado(campo, valor):
    with pytest.raises(ValidationError, match=f"{campo} não aceita item vazio"):
        InputCJSGTJRR(pesquisa="x", **{campo: valor})


@pytest.mark.parametrize(("valor", "esperado"), [("ALMIRO PADILHA", ["ALMIRO PADILHA"]), (" ", None), ("", None)])
def test_relator_aceita_um_nome_solto(valor, esperado):
    """``relator="Fulano"`` vale ``["Fulano"]``, como no TJMG; o nome em branco é filtro ausente."""
    assert InputCJSGTJRR(pesquisa="x", relator=valor).relator == esperado
