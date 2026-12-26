"""Testes offline dos helpers da bateria de release de filtro de data."""
from __future__ import annotations

import pandas as pd
import pytest

import juscraper as jus
from tests._helpers import run_filtro_data_unica, run_fim_da_janela, run_paginacao_data_unica

_LINHA = {"data_julgamento": "2025-02-20", "data_publicacao": "2025-03-11"}


class _SoPublicacao:
    """Tribunal que filtra só por publicação e devolve também a data de julgamento."""

    def cjsg(self, _pesquisa: str, **kwargs: str) -> pd.DataFrame:
        if any(chave.startswith("data_julgamento") for chave in kwargs):
            raise TypeError("data_julgamento_inicio não é aceito")
        return pd.DataFrame([_LINHA])


class _AmbasAsDatas:
    """Tribunal que aceita julgamento e publicação juntos."""

    def cjsg(self, _pesquisa: str, **_kwargs: str) -> pd.DataFrame:
        return pd.DataFrame([_LINHA])


def test_filtro_so_de_publicacao_valida_a_coluna_de_publicacao():
    """Com só o filtro de publicação aplicado, o julgamento pode ser anterior à janela."""
    run_filtro_data_unica(_SoPublicacao())


def test_filtro_com_julgamento_continua_validando_a_coluna_de_julgamento():
    with pytest.raises(AssertionError, match="data_julgamento"):
        run_filtro_data_unica(_AmbasAsDatas())


@pytest.mark.parametrize("bateria", [run_filtro_data_unica, run_paginacao_data_unica, run_fim_da_janela])
def test_bateria_nao_pede_a_data_pelo_nome_antigo(monkeypatch, bateria):
    """O TJPI aceita ``data_julgamento_*`` só como nome antigo da publicação (#1454)."""
    tjpi = jus.scraper("tjpi")
    pedidos: list[set[str]] = []

    def cjsg(_pesquisa: str, **kwargs: object) -> pd.DataFrame:
        if "data_juntada_inicio" in kwargs:
            raise TypeError("data_juntada_inicio não é aceito")
        pedidos.append(set(kwargs) - {"paginas"})
        return pd.DataFrame({"data_publicacao": ["2025-04-29"]})

    monkeypatch.setattr(tjpi, "cjsg", cjsg)
    bateria(tjpi)

    assert pedidos
    assert all(pedido == {"data_publicacao_inicio", "data_publicacao_fim"} for pedido in pedidos)
