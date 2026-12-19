"""Contrato do ``auto_chunk`` nos portais com teto que dividem a busca por data no laço comum.

Cada tribunal entra com um ``CasoAutoChunk`` do contrato dele, com o portal de
mentira (os samples reais filtrados pelas datas do pedido) e o formato da
janela; o que é só do portal (a contagem, o teto próprio, a busca recusada)
fica no contrato do tribunal.
"""
import contextlib
import warnings
from datetime import date, datetime

import pytest
import requests

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from tests._helpers import CasoAutoChunk
from tests.tjba.test_cjsg_auto_chunk_contract import AUTO_CHUNK as TJBA
from tests.tjmg.test_cjsg_auto_chunk_contract import AUTO_CHUNK as TJMG
from tests.tjmt.test_cjsg_auto_chunk_contract import AUTO_CHUNK as TJMT
from tests.tjpa.test_cjsg_auto_chunk_contract import AUTO_CHUNK as TJPA
from tests.tjpb.test_cjsg_auto_chunk_contract import AUTO_CHUNK as TJPB
from tests.tjro.test_cjsg_auto_chunk_contract import AUTO_CHUNK as TJRO

CASOS = [TJPA, TJRO, TJBA, TJMT, TJPB, TJMG]

# O aviso da primeira divisão tem teste próprio em cada tribunal; aqui é esperado.
pytestmark = [
    pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning"),
    pytest.mark.usefixtures("txtcaptcha_falso"),  # o do TJMG; nos demais, não é usado
]


def _casos(campo: str) -> list:
    return [pytest.param(caso, id=caso.sigla) for caso in CASOS if getattr(caso, campo) is not None]


def _dia(texto: str) -> date:
    """A data de um filtro, em ISO ou em ``DD/MM/AAAA``."""
    return date.fromisoformat(texto) if "-" in texto else datetime.strptime(texto, "%d/%m/%Y").date()  # noqa: DTZ007 - data sem hora


def _portal(caso: CasoAutoChunk, mocker):
    return contextlib.contextmanager(caso.portal)(mocker)


@pytest.mark.parametrize("caso", _casos("janela"))
def test_datas_de_quem_chamou_limitam_a_divisao(caso, mocker):
    filtros, linhas = caso.janela
    inicio, fim = _dia(filtros[f"{caso.campo}_inicio"]), _dia(filtros[f"{caso.campo}_fim"])
    with _portal(caso, mocker) as portal:
        df = jus.scraper(caso.sigla).cjsg("dano moral", **filtros)

    assert len(df) == linhas
    assert len(portal.pedidos) > 1  # a janela de quem chamou passa do teto e é dividida
    assert all(inicio <= de and ate <= fim for de, ate in map(caso.datas, portal.pedidos))
    assert all(inicio <= dia <= fim for dia in df[caso.campo])


@pytest.mark.parametrize("caso", _casos("teto"))
def test_auto_chunk_false_para_no_teto_com_aviso(caso, mocker):
    filtros, aviso, linhas, pedidos = caso.teto
    with _portal(caso, mocker) as portal, pytest.warns(UserWarning, match=aviso):
        df = jus.scraper(caso.sigla).cjsg("dano moral", auto_chunk=False, **filtros)

    assert len(df) == linhas
    assert len(portal.pedidos) == pedidos


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize("caso", _casos("falha"))
def test_falha_depois_da_divisao_levanta_coleta_parcial_com_dataframe(caso, metodo, mocker):
    """As janelas mais recentes são baixadas; uma mais antiga cai, e o erro leva as primeiras.

    Pelo ``cjsg`` e pelo ``cjsg_download``, o erro leva as linhas já lidas,
    menos que as da busca inteira, e a queda da conexão como causa.
    """
    falhar, filtros = caso.falha
    with _portal(caso, mocker) as portal:
        with warnings.catch_warnings():  # a referência: os avisos dela (o dia acima do teto no TJBA) não importam aqui
            warnings.simplefilter("ignore", UserWarning)
            inteira = len(jus.scraper(caso.sigla).cjsg("dano moral", **filtros))
        portal.falhar = falhar
        with pytest.raises(ColetaParcialError, match=f"dividida por {caso.campo}") as erro:
            getattr(jus.scraper(caso.sigla), metodo)("dano moral", **filtros)

    resultado = erro.value.resultado
    fim = erro.value.falhas[0][1]
    assert fim is not None
    fim_da_janela_que_falhou = date.fromisoformat(fim)
    assert isinstance(erro.value.__cause__, requests.ConnectionError)
    assert 0 < len(resultado) < inteira
    assert {"processo", caso.campo} <= set(resultado.columns)
    assert resultado[caso.campo].min() > fim_da_janela_que_falhou
