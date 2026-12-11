"""Os leitores de pasta do eSAJ dão o mesmo resultado em qualquer ordem da listagem do sistema de arquivos.

O ``rglob`` devolve os arquivos na ordem do sistema de arquivos: o APFS do Mac
lista em ordem, e o ext4 do CI, não. A ordem dos arquivos lidos decidia a
ordem das linhas e, no ``basicos`` do ``cpopg``, a das colunas que só alguns
processos têm (o ``processo_principal`` do incidente), e o contrato que
compara o ``cpopg`` com e sem ``retomada`` falhou uma vez no CI por isso. Cada
teste lê a mesma pasta com a listagem em ordem e invertida.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import pandas as pd
import pytest

from juscraper.courts._esaj.cpopg_parse import cpopg_parse_manager
from juscraper.courts._esaj.parse import cjsg_parse_manager
from juscraper.courts.tjsp.cposg_parse import cposg_parse_manager
from tests._helpers import load_sample_bytes

PRIMEIRO, SEGUNDO = "00000000000000000001", "00000000000000000002"
_RGLOB = Path.rglob
T = TypeVar("T")


def _copiar(origem: str, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(load_sample_bytes("tjsp", origem))


def _nas_duas_ordens(ler: Callable[[], T], monkeypatch: pytest.MonkeyPatch) -> tuple[T, T]:
    """``ler()`` com a listagem em ordem e com ela invertida."""

    def ler_listando(*, invertida: bool) -> T:
        monkeypatch.setattr(Path, "rglob", lambda self, padrao: iter(sorted(_RGLOB(self, padrao), reverse=invertida)))
        return ler()

    return ler_listando(invertida=False), ler_listando(invertida=True)


@pytest.mark.filterwarnings("ignore:.*não traz as movimentações")
def test_cpopg_parse_nao_depende_da_ordem_da_listagem(tmp_path, monkeypatch):
    """O incidente traz ``processo_principal``, que o principal não tem: a coluna fica no mesmo lugar."""
    _copiar("cpopg/show_principal.html", tmp_path / "cpopg" / PRIMEIRO / f"{PRIMEIRO}_A.html")
    _copiar("cpopg/show_incidente.html", tmp_path / "cpopg" / SEGUNDO / f"{SEGUNDO}_B.html")

    em_ordem, invertida = _nas_duas_ordens(
        lambda: cpopg_parse_manager(str(tmp_path), metodo="TJSPScraper.cpopg_parse"), monkeypatch,
    )

    assert isinstance(em_ordem, dict)
    assert isinstance(invertida, dict)
    for nome, tabela in em_ordem.items():
        pd.testing.assert_frame_equal(tabela, invertida[nome])
    assert list(em_ordem["basicos"].columns)[-4:] == ["area", "controle", "processo_principal", "motivo_falha"]


@pytest.mark.filterwarnings("ignore:.*não traz as movimentações")
def test_cposg_parse_nao_depende_da_ordem_da_listagem(tmp_path, monkeypatch):
    _copiar("cposg/search_listagem.html", tmp_path / "cposg" / PRIMEIRO / f"{PRIMEIRO}_A.html")
    _copiar("cposg/show_com_incidentes.html", tmp_path / "cposg" / SEGUNDO / f"{SEGUNDO}_B.html")

    em_ordem, invertida = _nas_duas_ordens(lambda: cposg_parse_manager(str(tmp_path)), monkeypatch)

    assert isinstance(em_ordem, pd.DataFrame)
    pd.testing.assert_frame_equal(em_ordem, invertida)


def test_cjsg_parse_do_esaj_nao_depende_da_ordem_da_listagem(tmp_path, monkeypatch):
    _copiar("cjsg/results_normal_page_01.html", tmp_path / "cjsg_00001.html")
    _copiar("cjsg/results_normal_page_02.html", tmp_path / "cjsg_00002.html")

    em_ordem, invertida = _nas_duas_ordens(lambda: cjsg_parse_manager(tmp_path), monkeypatch)

    assert isinstance(em_ordem, pd.DataFrame)
    assert len(em_ordem)
    pd.testing.assert_frame_equal(em_ordem, invertida)
