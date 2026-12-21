"""Validação do :class:`InputCJSGTJRR` antes de qualquer pedido."""
from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from juscraper.courts.tjrr.schemas import DATA_MINIMA, InputCJSGTJRR
from juscraper.schemas.mixins import MENSAGEM_UMA_DATA_SO
from tests._helpers import load_sample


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


def test_data_minima_e_a_do_calendario_do_formulario():
    """O calendário do formulário gravado declara a data mais antiga nas duas datas do intervalo."""
    form = load_sample("tjrr", "cjsg/step_01_consulta.html")
    assert re.findall(r'minDate:"([^"]*)"', form) == [DATA_MINIMA.strftime(r"%d\/%m\/%Y")] * 2


@pytest.mark.parametrize(
    "campo", ["data_julgamento_inicio", "data_julgamento_fim", "data_publicacao_inicio", "data_publicacao_fim"]
)
def test_data_anterior_a_minima_do_portal_levanta(campo):
    """Com 31/12/2005 no início ou no fim, o portal devolve o formulário no lugar da busca (21/12/2026)."""
    with pytest.raises(ValidationError, match=rf"{campo} \(31/12/2005\) é anterior a 01/01/2006"):
        InputCJSGTJRR.model_validate({"pesquisa": "", campo: "31/12/2005"})


def test_data_minima_do_portal_passa():
    inp = InputCJSGTJRR(pesquisa="", data_julgamento_inicio="01/01/2006", data_julgamento_fim="31/01/2006")
    assert inp.data_julgamento_inicio == "01/01/2006"
