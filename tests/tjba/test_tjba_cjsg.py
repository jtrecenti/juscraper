"""Integration tests for the TJBA scraper."""
import warnings
from typing import Any

import pandas as pd
import pytest
import requests

from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjba import download
from juscraper.courts.tjba.client import TJBAScraper
from juscraper.courts.tjba.download import COLUNAS_DA_DECISAO
from tests._cjsg_integracao import CJSGComum


def _por_decisao(df: pd.DataFrame) -> pd.DataFrame:
    """As linhas na ordem da chave da decisão."""
    return df.sort_values(COLUNAS_DA_DECISAO, kind="stable").reset_index(drop=True)


@pytest.mark.integration
class TestCJSGTJBA(CJSGComum):
    """Tests for TJBA cjsg."""

    raspador = TJBAScraper
    colunas_minimas = ("processo", "relator", "orgao_julgador", "ementa", "data_publicacao")

    def test_filtro_data(self, scraper: TJBAScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_publicacao_inicio="2024-01-01",
            data_publicacao_fim="2024-06-30",
            paginas=1,
        )
        assert len(df) > 0

    def test_numero_recurso(self, scraper: TJBAScraper, pagina_1):
        """A busca por número traz só as decisões do processo pedido.

        O número sai de uma busca ao vivo, porque um processo fixo pode sair
        da base do TJBA.
        """
        assert len(pagina_1) > 0, "a busca que fornece o número veio vazia"
        processo = pagina_1["processo"].iloc[0]
        assert isinstance(processo, str)
        assert processo

        df = scraper.cjsg("", numero_recurso=processo, paginas=1)
        assert len(df) >= 1
        assert (df["processo"] == processo).all()

    def test_retomada_da_divisao_interrompida_no_meio_de_uma_janela(self, scraper: TJBAScraper, tmp_path, monkeypatch):
        """A divisão por data com ``retomada``, interrompida no meio de uma janela e retomada.

        O teto real (10.000) pediria mil páginas para dividir; com 60, a busca de dois dias (82 decisões em
        09/12/2026) se parte num dia por janela, cerca de 11 pedidos. A queda cai na primeira página 2 (a
        terceira) de uma janela, qualquer que seja ela. A retomada conta de novo a janela
        interrompida (a página 0 dela) e não pede de novo nenhuma outra página gravada.

        As duas coletas se comparam pela chave da decisão, e não pela ordem: o portal ordena as decisões da mesma data
        de publicação de um jeito diferente a cada pedido (em 16/12/2026, três processos trocaram de lugar entre
        duas coletas iguais; ver ``docs/condutas-dos-sistemas.qmd``). Se o portal repetir uma decisão entre as
        páginas de uma delas, outra fica de fora, e a comparação vira ``xfail``; os pedidos são conferidos antes.
        """
        monkeypatch.setattr(download, "MAX_RESULTS", 60)
        busca: dict[str, Any] = {
            "tamanho_pagina": 10, "data_publicacao_inicio": "2025-11-03", "data_publicacao_fim": "2025-11-04",
        }
        with warnings.catch_warnings():  # o aviso da divisão, que tem teste próprio
            warnings.simplefilter("ignore", UserWarning)
            sem_retomada = scraper.cjsg("dano moral", **busca)
        pedidos: list[tuple[str, str, int]] = []
        cair = [True]  # a primeira página 2 (a terceira de uma janela) cai, com as duas anteriores gravadas
        original = scraper._request_with_retry  # noqa: SLF001 - a queda simulada entra no pedido do raspador

        def contar(*args, **kwargs):
            variaveis = kwargs["json"]["variables"]
            filtro = variaveis["decisaoFilter"]
            pedidos.append((filtro["dataInicial"][:10], filtro.get("dataFinal", "")[:10], variaveis["pageNumber"]))
            if cair and variaveis["pageNumber"] == 2:
                raise requests.ConnectionError("queda simulada")
            return original(*args, **kwargs)

        monkeypatch.setattr(scraper, "_request_with_retry", contar)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with pytest.raises(ColetaParcialError, match="mesma retomada="):
                scraper.cjsg("dano moral", retomada=tmp_path, **busca)
        gravados, interrompida = set(pedidos[:-1]), pedidos[-1]
        assert interrompida[2] == 2
        pedidos.clear()
        cair.clear()

        df = scraper.cjsg("dano moral", retomada=tmp_path, **busca)

        contagem = (*interrompida[:2], 0)
        assert pedidos[:2] == [contagem, interrompida]
        assert set(pedidos) & gravados == {contagem}
        pedidos.clear()
        assert scraper.cjsg_download("dano moral", retomada=tmp_path, **busca) == str(tmp_path)
        assert pedidos == []  # a coleta completa não pede nada
        assert len(df) == len(sem_retomada)  # a repetição do portal toma o lugar de outra; a da retomada somaria linhas
        if df.duplicated(COLUNAS_DA_DECISAO).any() or sem_retomada.duplicated(COLUNAS_DA_DECISAO).any():
            # A decisão repetida tomou o lugar de outra, e as coletas não se comparam (ver condutas-dos-sistemas).
            pytest.xfail("o portal repetiu decisões entre as páginas de uma das coletas")
        pd.testing.assert_frame_equal(_por_decisao(df), _por_decisao(sem_retomada))
