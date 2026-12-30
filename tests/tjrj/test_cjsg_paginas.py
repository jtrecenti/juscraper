"""A paginação do ``cjsg`` do TJRJ: o portal conta processos em ``TotalDocs`` e pagina as decisões achadas.

O portal falso segue a regra medida ao vivo em 25/12/2026 (``download.py::_ha_mais``): a página ``p`` lê a janela de
20 decisões a partir da ``10 * (p - 1)`` (``ResultConsulta``), mostra os 10 primeiros processos dela, cada um pela
primeira decisão que tem, e responde HTTP 500 além da última.
"""
from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

import pandas as pd
import pytest
import requests

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError, RetryExhaustedError
from juscraper.courts.tjrj import download
from juscraper.utils.pagination.pasta import BANCO
from tests._conferencia import resposta_do_portal
from tests.tjrj._cjsg import sem_formulario


class PortalFalso:
    """As ``achadas`` são as decisões da busca, em ordem; a decisão ``103`` é a de número 3 do processo 10."""

    def __init__(self, achadas: list[int], *, falhar_na: int | None = None, total: int | None = None) -> None:
        self.achadas = achadas
        self.falhar_na = falhar_na
        self.total = len({achada // 10 for achada in achadas}) if total is None else total
        self.pedidas: list[int] = []

    @staticmethod
    def _decisao(codigo: int) -> dict:
        return {"CodDoc": codigo, "DescrTipDoc": "Acórdão", "TextoSemFormat": f"Ementa {codigo}", "IndSegJust": False}

    def _linha(self, processo: int) -> dict:
        decisoes = sorted(achada for achada in set(self.achadas) if achada // 10 == processo)
        return self._decisao(decisoes[0]) | {
            "NumProcCnj": f"proc-{processo}", "Decisoes": [self._decisao(codigo) for codigo in decisoes],
        }

    def __call__(self, _metodo: str, _url: str, **kwargs) -> requests.Response:
        pagina = kwargs["json"]["numPagina"] + 1
        self.pedidas.append(pagina)
        inicio = 10 * (pagina - 1)
        if pagina == self.falhar_na or (inicio >= len(self.achadas) and pagina > 1):
            raise RetryExhaustedError(500, 3)
        return resposta_do_portal({"d": self.pagina(pagina)})

    def pagina(self, numero: int) -> dict:
        """O objeto ``d`` da página ``numero``."""
        inicio = 10 * (numero - 1)
        janela = self.achadas[inicio:inicio + 20]
        processos = list(dict.fromkeys(achada // 10 for achada in janela))[:10]
        return {
            "TotalDocs": self.total,
            "DocumentosConsulta": [self._linha(processo) for processo in processos],
            "ResultConsulta": [{"CodDoc": codigo} for codigo in janela],
        }


def _intercaladas(n: int) -> list[int]:
    """Duas decisões de cada um de ``n`` processos: as segundas, mais novas, vêm todas antes das primeiras."""
    return [10 * p + 2 for p in range(1, n + 1)] + [10 * p + 1 for p in range(1, n + 1)]


def _buscar(portal: Callable[..., requests.Response], paginas: list | range | None = None, **kwargs) -> pd.DataFrame:
    with (
        sem_formulario(),
        mock.patch("juscraper.courts.tjrj.client.TJRJScraper._request_with_retry", side_effect=portal),
    ):
        filtros: dict[str, Any] = {"competencia": 1, "turmas_recursais": False, "ano_inicio": 2024, "ano_fim": 2024}
        filtros |= kwargs
        df: pd.DataFrame = jus.scraper("tjrj", sleep_time=0).cjsg("dano moral", paginas=paginas, **filtros)
        return df


# 16 processos em 32 decisões: o total dá 2 páginas, e a busca tem 4. A janela da página 3 (21 a 32) já traz as 12
# últimas, de 12 processos, e as 10 linhas dela deixam 2 de fora.
_ACHADAS = _intercaladas(16)
_PROCESSOS = {f"proc-{p}" for p in range(1, 17)}


def _achadas_que_o_total_corta() -> list[int]:
    """40 decisões de 20 processos, as duas de cada um seguidas: 4 páginas, e os 5 últimos processos só na terceira."""
    return [10 * p + d for p in range(1, 21) for d in (1, 2)]


def test_busca_inteira_passa_do_total_dividido_por_dez():
    """O total de 20 processos dá 2 páginas, e os últimos só vêm na 3; a 4 só os repetiria, e não é pedida."""
    portal = PortalFalso(_achadas_que_o_total_corta())

    df = _buscar(portal)

    assert portal.pedidas == [1, 2, 3]
    assert list(df["processo"]) == [f"proc-{p}" for p in range(1, 21)]


def test_ultima_pagina_com_processo_que_nenhuma_outra_mostrou():
    """21 decisões de 12 processos: a janela da página 2 chega ao fim da lista, mas as 10 linhas deixam um de fora."""
    portal = PortalFalso([10 + d for d in range(10)] + [10 * p for p in range(2, 13)])

    df = _buscar(portal)

    assert portal.pedidas == [1, 2, 3]
    assert list(df["processo"]) == [f"proc-{p}" for p in range(1, 13)]


def test_busca_que_ja_trouxe_todos_os_processos_para():
    """A lista tem 4 páginas, e as 2 primeiras já mostram os 16 processos do total."""
    portal = PortalFalso(_ACHADAS)

    df = _buscar(portal)

    assert portal.pedidas == [1, 2]
    assert set(df["processo"]) == _PROCESSOS


def test_paginas_explicitas_tiram_os_repetidos_e_alcancam_a_ultima():
    portal = PortalFalso(_ACHADAS)

    df = _buscar(portal, paginas=[3, 4])

    assert portal.pedidas == [1, 3, 4]  # a 1 abre a busca
    assert df["cod_documento"].is_unique
    assert set(df["processo"]) == {f"proc-{p}" for p in range(5, 17)}


def test_range_maior_que_a_busca_para_na_ultima_pagina(caplog):
    portal = PortalFalso(_ACHADAS)

    with caplog.at_level("WARNING", logger="juscraper.tjrj"):
        df = _buscar(portal, paginas=range(1, 5000))

    assert portal.pedidas == [1, 2, 3, 4]
    assert set(df["processo"]) == _PROCESSOS
    assert "TJRJ: página" in caplog.text


def test_pagina_1_com_menos_de_dez_processos_nao_e_erro():
    """20 decisões de 2 processos na frente: a página 1 traz 2 linhas, embora a busca tenha 12 processos."""
    achadas = [10 + d for d in range(10)] + [20 + d for d in range(10)] + [10 * p for p in range(3, 13)]
    portal = PortalFalso(achadas)

    df = _buscar(portal)

    assert set(df["processo"]) == {f"proc-{p}" for p in range(1, 13)}


@pytest.mark.parametrize("achadas", [
    [10 * p + d for d in range(9) for p in (1, 2, 3)],
    [10 * p + d for d in range(3) for p in range(1, 11)],
], ids=["3 processos de 9 decisões", "10 processos de 3"])
def test_paginas_seguidas_com_os_mesmos_processos_nao_sao_pagina_repetida(achadas):
    df = _buscar(PortalFalso(achadas))

    assert len(df) == len({achada // 10 for achada in achadas})


@pytest.mark.parametrize(("paginas", "pedidas", "n_processos"), [
    (range(6, 9), [1, 6, 2], 0),
    ([1, 50], [1, 50, 2], 10),
    (range(1, 100, 5), [1, 6, 2], 10),
], ids=["só além", "avulsa", "com passo"])
def test_pagina_alem_da_ultima_que_ninguem_anunciou_encerra_com_aviso(paginas, pedidas, n_processos):
    """O 500 vale como fim da busca porque a página 2, que o total garante, ainda responde."""
    portal = PortalFalso(_ACHADAS)

    with pytest.warns(UserWarning, match="com HTTP 500, como faz com as que passam da última"):
        df = _buscar(portal, paginas=paginas)

    assert portal.pedidas == pedidas
    assert len(df) == n_processos


def test_pagina_alem_da_ultima_nao_impede_a_menor_pedida_depois():
    portal = PortalFalso(_ACHADAS)

    with pytest.warns(UserWarning, match="à página 50 com HTTP 500"):
        df = _buscar(portal, paginas=[50, 60, 3])

    assert portal.pedidas == [1, 50, 2, 3]
    assert len(df) == 10


def test_pagina_alem_da_ultima_pedida_antes_da_1_nao_troca_a_ordem():
    with pytest.warns(UserWarning, match="à página 50 com HTTP 500"):
        df = _buscar(PortalFalso(_achadas_que_o_total_corta()), paginas=[50, 1, 2])

    assert list(df["processo"]) == list(_buscar(PortalFalso(_achadas_que_o_total_corta()), paginas=[1, 2])["processo"])


def test_falha_da_pagina_que_a_minima_anuncia_sobe():
    with pytest.raises(RetryExhaustedError):
        _buscar(PortalFalso(_ACHADAS, falhar_na=3), paginas=[3])


def test_pagina_anunciada_que_vem_vazia_levanta():
    portal = PortalFalso(_ACHADAS)
    original = portal.pagina

    def pagina_4_vazia(numero: int) -> dict:
        return {"TotalDocs": 16, "DocumentosConsulta": [], "ResultConsulta": []} if numero == 4 else original(numero)

    portal.pagina = pagina_4_vazia  # type: ignore[method-assign]  # troca a resposta de uma página só

    with pytest.raises(ColetaParcialError) as erro:
        _buscar(portal, paginas=[3, 4])

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)


@pytest.mark.parametrize("achadas", [[], [11], [10 * p for p in range(1, 11)], _intercaladas(9)])
def test_busca_de_uma_pagina_so_pede_uma(achadas):
    portal = PortalFalso(achadas)

    df = _buscar(portal)

    assert portal.pedidas == [1]
    assert len(df) == portal.total


def test_busca_que_nao_soma_o_total_avisa():
    with pytest.warns(UserWarning, match="informou 17 processos, e as páginas .* trouxeram 16"):
        _buscar(PortalFalso(_ACHADAS, total=17))


def test_teto_de_paginas_corta_e_avisa(monkeypatch):
    """O total cabe no teto, e as decisões, não: só a página do teto mostra que havia mais."""
    monkeypatch.setattr(download, "TETO_PAGINAS", 2)
    portal = PortalFalso(_achadas_que_o_total_corta())

    with pytest.warns(UserWarning, match="informou 20 processos, e as páginas .* trouxeram 15"):
        _buscar(portal)

    assert portal.pedidas == [1, 2]


def test_pagina_que_existe_alem_do_teto_e_recusada(monkeypatch):
    monkeypatch.setattr(download, "TETO_PAGINAS", 1)
    portal = PortalFalso(_ACHADAS)

    with pytest.raises(ValueError, match="só entrega a primeira página"):
        _buscar(portal, paginas=[2])


def test_falha_no_meio_devolve_o_que_veio_sem_repetidos():
    portal = PortalFalso(_achadas_que_o_total_corta(), falhar_na=3)

    with pytest.raises(ColetaParcialError) as erro:
        _buscar(portal)

    assert erro.value.resultado["cod_documento"].is_unique
    assert "faltam as páginas range(3, 2000)" in str(erro.value)
    assert "O portal não diz quantas páginas a busca tem" in str(erro.value)


def test_falha_depois_de_pagina_vazia_alem_da_ultima_diz_as_que_faltam():
    """5 páginas de uma decisão por processo; a 7, pedida primeiro, vem vazia em vez de responder HTTP 500."""
    portal = PortalFalso([10 * p for p in range(1, 51)], falhar_na=4)

    def pagina_7_vazia(metodo: str, url: str, **kwargs) -> requests.Response:
        return resposta_do_portal({"d": portal.pagina(7)}) if kwargs["json"]["numPagina"] == 6 else portal(
            metodo, url, **kwargs
        )

    with pytest.raises(ColetaParcialError) as erro:
        _buscar(pagina_7_vazia, paginas=[7, 5, 1, 4, 2])

    assert "a página 4 falhou" in str(erro.value)
    assert "faltam as páginas [4, 2]" in str(erro.value)


# ---------------------------------------------------------------------- retomada


def test_retomada_continua_ate_a_ultima_pagina_e_completa_nao_pede_nada(tmp_path: Path):
    pasta = tmp_path / "pasta"
    with pytest.raises(ColetaParcialError) as erro:
        _buscar(PortalFalso(_achadas_que_o_total_corta(), falhar_na=3), retomada=pasta)
    assert erro.value.resultado["cod_documento"].is_unique

    segunda = PortalFalso(_achadas_que_o_total_corta())
    df = _buscar(segunda, retomada=pasta)
    assert segunda.pedidas == [1, 3]
    assert list(df["processo"]) == [f"proc-{p}" for p in range(1, 21)]

    terceira = PortalFalso(_achadas_que_o_total_corta())
    assert _buscar(terceira, retomada=pasta).equals(df)
    assert terceira.pedidas == []


def test_retomada_conta_os_processos_ja_gravados_para_parar(tmp_path: Path):
    """40 processos nas 4 primeiras páginas, e as 2 últimas só os repetem: a retomada também para na 4."""
    achadas = [10 * p + 1 for p in range(1, 41)] + [10 * p + 2 for p in range(1, 21)]
    interrompida = PortalFalso(achadas, falhar_na=4)
    with pytest.raises(ColetaParcialError):
        _buscar(interrompida, retomada=tmp_path)

    segunda = PortalFalso(achadas)
    df = _buscar(segunda, retomada=tmp_path)

    assert segunda.pedidas == [1, 4]
    assert len(df) == 40


def _como_a_versao_anterior(pasta: Path, n_pags: int) -> None:
    """A pasta que a versão anterior dava por completa: só as ``n_pags`` do total, sem dizer se vem outra página."""
    with contextlib.closing(sqlite3.connect(pasta / BANCO)) as conn, conn:
        conn.execute("DELETE FROM unidades WHERE numero > ?", (n_pags,))
        conn.execute("UPDATE unidades SET cursor = NULL")


def test_pasta_dada_por_completa_pela_versao_anterior_se_completa(tmp_path: Path):
    pasta = tmp_path / "pasta"
    completa = _buscar(PortalFalso(_achadas_que_o_total_corta()), retomada=pasta)
    _como_a_versao_anterior(pasta, 2)

    portal = PortalFalso(_achadas_que_o_total_corta())
    df = _buscar(portal, retomada=pasta)

    assert portal.pedidas == [1, 2, 3]  # a 2, a última pelo total, é pedida de novo para dizer se vem outra
    assert df.equals(completa)


def test_pasta_da_versao_anterior_com_as_paginas_pedidas_esta_completa(tmp_path: Path):
    pasta = tmp_path / "pasta"
    _buscar(PortalFalso(_ACHADAS), paginas=[1, 2], retomada=pasta)
    _como_a_versao_anterior(pasta, 2)

    portal = PortalFalso(_ACHADAS)
    _buscar(portal, paginas=[1, 2], retomada=pasta)

    assert portal.pedidas == []


def test_retomada_pede_de_novo_a_pagina_que_passou_por_alem_da_ultima(tmp_path: Path):
    """O 500 da página 4, que existe, era passageiro: a pasta não guarda o fim da busca que ele fez supor."""
    pasta = tmp_path / "pasta"
    with pytest.warns(UserWarning, match="à página 4 com HTTP 500"):
        assert _buscar(PortalFalso(_ACHADAS, falhar_na=4), paginas=[4], retomada=pasta).empty

    assert not _buscar(PortalFalso(_ACHADAS), paginas=[4], retomada=pasta).empty


def test_pasta_com_paginas_alem_do_teto_nao_passa_por_completa(tmp_path: Path, monkeypatch):
    """A versão anterior gravava os totais e só depois levava o 500 da página além do teto."""
    pasta = tmp_path / "pasta"
    with pytest.raises(RetryExhaustedError):
        _buscar(PortalFalso(_ACHADAS, falhar_na=2), paginas=[2], retomada=pasta)
    monkeypatch.setattr(download, "TETO_PAGINAS", 1)

    with pytest.raises(ValueError, match="só entrega a primeira página"):
        _buscar(PortalFalso(_ACHADAS), paginas=[2], retomada=pasta)


def test_retomada_que_nao_soma_o_total_avisa(tmp_path: Path):
    with pytest.warns(UserWarning, match="informou 17 processos, e as páginas .* trouxeram 16"):
        _buscar(PortalFalso(_ACHADAS, total=17), retomada=tmp_path / "pasta")
