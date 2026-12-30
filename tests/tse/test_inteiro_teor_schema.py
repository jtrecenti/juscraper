"""Entrada de ``TSEScraper.baixar_inteiros_teores``, validada por ``InputBaixarInteirosTeoresTSE``.

O método valida a entrada pelo schema antes do primeiro pedido, com ou sem
``retomada``; a recusa do código solto (``TypeError``) é a do schema. Antes,
o schema só era montado com ``retomada``, e ``diretorio`` como ``Path`` era
recusado só com ela.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts.tse.schemas import InputBaixarInteirosTeoresTSE
from juscraper.utils.pagination import identidade_da_busca


@pytest.mark.parametrize(
    "codigo",
    ["2972172", b"2972172", bytearray(b"2972172"), memoryview(b"2972172"), 2972172, np.int64(2972172), 2972172.0],
)
def test_schema_recusa_codigo_solto_com_type_error(codigo):
    with pytest.raises(TypeError, match="passe uma lista com ele"):
        InputBaixarInteirosTeoresTSE(codigos_decisao=codigo)


@pytest.mark.parametrize("valor", [None, object()])
def test_schema_recusa_valor_que_nao_e_colecao_com_type_error(valor):
    with pytest.raises(TypeError, match="coleção de códigos"):
        InputBaixarInteirosTeoresTSE(codigos_decisao=valor)


def test_schema_recusa_dicionario_com_type_error():
    # Percorrido, daria as chaves como códigos.
    with pytest.raises(TypeError, match=r'df\["codigo_decisao"\]'):
        InputBaixarInteirosTeoresTSE(codigos_decisao={"codigo_decisao": [2972172]})  # type: ignore[arg-type]  # dicionário de propósito


@pytest.mark.parametrize(
    ("tabela", "codigos"),
    [(pd.DataFrame({"codigo_decisao": [2972172, "8"], "classe": ["RE", "AI"]}), [2972172, "8"]), (pd.DataFrame(), [])],
    ids=["cjsg", "vazia"],
)
def test_schema_le_os_codigos_do_dataframe(tabela, codigos):
    assert InputBaixarInteirosTeoresTSE(codigos_decisao=tabela).codigos_decisao == codigos


# A coleção sai de uma fábrica: um iterador no `parametrize` se esgotaria na primeira execução, e o mutmut roda os
# testes mais de uma vez no mesmo processo.
@pytest.mark.parametrize("colecao", [list, tuple, pd.Series, iter], ids=["lista", "tupla", "series", "iterador"])
def test_schema_guarda_a_colecao_como_lista(colecao):
    codigos = colecao([2972172, "8"])
    assert InputBaixarInteirosTeoresTSE(codigos_decisao=codigos).codigos_decisao == [2972172, "8"]


@pytest.mark.parametrize("diretorio", [None, "tse", Path("tse")])
def test_schema_aceita_diretorio_texto_ou_path(diretorio):
    assert InputBaixarInteirosTeoresTSE(codigos_decisao=[1], diretorio=diretorio).diretorio == diretorio


def test_schema_recusa_diretorio_de_outro_tipo():
    with pytest.raises(ValidationError, match="diretorio"):
        InputBaixarInteirosTeoresTSE(codigos_decisao=[1], diretorio=5)  # type: ignore[arg-type]  # diretório inválido de propósito


def test_busca_da_pasta_nao_repete_os_codigos():
    """Os códigos identificam a pasta pela impressão das linhas (``baixar_em_lote``), não pelo schema."""
    inp = InputBaixarInteirosTeoresTSE(codigos_decisao=[2972172, None], retomada="pasta")

    busca = identidade_da_busca(inp, tribunal="TSE", metodo="baixar_inteiros_teores")["busca"]

    assert "codigos_decisao" not in busca
    assert inp.codigos_decisao == [2972172, None]


@responses.activate
@pytest.mark.parametrize(
    "valor", [None, object(), {"codigo_decisao": [2972172]}, b"12", bytearray(b"12")]
)
def test_metodo_recusa_valor_que_nao_e_colecao_sem_pedido(valor):
    with pytest.raises(TypeError, match="coleção de códigos"):
        jus.scraper("tse").baixar_inteiros_teores(valor)

    assert len(responses.calls) == 0


@responses.activate
def test_metodo_recusa_dataframe_sem_a_coluna_dos_codigos_sem_pedido():
    with pytest.raises(ValidationError, match="precisa da coluna codigo_decisao"):
        jus.scraper("tse").baixar_inteiros_teores(pd.DataFrame({"processo": ["1"]}))

    assert len(responses.calls) == 0


@responses.activate
def test_metodo_recusa_diretorio_de_outro_tipo_sem_pedido():
    with pytest.raises(ValidationError, match="diretorio"):
        jus.scraper("tse").baixar_inteiros_teores([2972172], diretorio=5)  # type: ignore[arg-type]  # diretório inválido de propósito

    assert len(responses.calls) == 0


@responses.activate
def test_metodo_aceita_diretorio_path_com_retomada(tmp_path):
    # A célula vazia sai ``entrada_invalida`` sem pedido; antes, ``Path`` com ``retomada`` era recusado.
    with pytest.warns(UserWarning, match="entrada_invalida"):
        resultado = jus.scraper("tse").baixar_inteiros_teores(
            [None], diretorio=tmp_path, retomada=tmp_path / "pasta"  # type: ignore[list-item]  # célula vazia de propósito
        )

    assert resultado["motivo_falha"].tolist() == ["entrada_invalida"]
    assert len(responses.calls) == 0
