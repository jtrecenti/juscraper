"""Captura das páginas dos testes de ``partes`` (``capture_cpopg_partes``): só a página pedida, sem as movimentações."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import responses

from juscraper.courts._esaj.base import EsajSearchScraper
from tests._helpers import classe_da_sigla, load_sample
from tests.fixtures.capture import _esaj_cpopg, _util, tjsp
from tests.fixtures.capture._esaj_cpopg import capture_cpopg_partes, com_mais_partes, com_reu_preso

BUSCA = f"{tjsp.ESAJ_BASE}cpopg/search.do"
CNJ = tjsp.CPOPG_CNJ_REU_PRESO


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """A gravação do arquivo pelo ``dump``."""
    mock = MagicMock()
    monkeypatch.setattr(_util, "escrever", mock)
    monkeypatch.setattr(_esaj_cpopg, "PAUSA", 0)
    return mock


@responses.activate
def test_grava_a_pagina(dump: MagicMock) -> None:
    responses.get(BUSCA, body=load_sample("tjsp", "cpopg/search_reu_preso.html"))

    capture_cpopg_partes("tjsp", CNJ, "search_reu_preso.html", com_reu_preso)

    (destino, conteudo), _ = dump.call_args
    assert destino.parts[-3:] == ("samples", "cpopg", "search_reu_preso.html")
    gravado = conteudo.decode("utf-8")
    assert gravado.count('class="reuPreso"') == load_sample("tjsp", "cpopg/search_reu_preso.html").count(
        'class="reuPreso"'
    )


@responses.activate
def test_tira_as_movimentacoes(dump: MagicMock) -> None:
    """O corpo das tabelas de movimentações sai: o contrato das partes não o lê."""
    html = load_sample("tjal", "cpopg/search_reu_preso.html").replace(
        '<tbody style="display: none;" id="tabelaTodasMovimentacoes">',
        '<tbody style="display: none;" id="tabelaTodasMovimentacoes">'
        '<tr class="containerMovimentacao"><td>Vítima Exemplar</td></tr>',
    )
    assert "Vítima Exemplar" in html
    classe: type[EsajSearchScraper] = classe_da_sigla("tjal")
    responses.get(f"{classe.BASE_URL}cpopg/search.do", body=html)

    capture_cpopg_partes("tjal", "0700717-44.2025.8.02.0072", "search_reu_preso.html", com_reu_preso)

    gravado = dump.call_args.args[1].decode("utf-8")
    assert "Vítima Exemplar" not in gravado
    assert '<tbody style="display: none;" id="tabelaTodasMovimentacoes"></tbody>' in gravado


@responses.activate
def test_pagina_sem_a_marca_interrompe(dump: MagicMock) -> None:
    pagina = load_sample("tjsp", "cpopg/search_reu_preso.html")
    responses.get(BUSCA, body=pagina.replace('class="reuPreso"', 'class="outra"'))

    with pytest.raises(RuntimeError, match="não traz a marca 'Réu Preso'"):
        capture_cpopg_partes("tjsp", CNJ, "search_reu_preso.html", com_reu_preso)
    dump.assert_not_called()


@responses.activate
def test_pagina_sem_mais_partes_que_a_principal_interrompe(dump: MagicMock) -> None:
    responses.get(BUSCA, body=load_sample("tjsp", "cpopg/show_outros_assuntos.html"))

    with pytest.raises(RuntimeError, match="a lista completa tem 0 partes e a principal, 2"):
        capture_cpopg_partes("tjsp", CNJ, "search_todas_as_partes.html", com_mais_partes)
    dump.assert_not_called()


@responses.activate
def test_reu_oculto_recusa_pagina_que_mostra_o_reu(dump: MagicMock) -> None:
    responses.get(BUSCA, body=load_sample("tjsp", "cpopg/search_reu_preso.html"))

    with pytest.raises(RuntimeError, match="a página mostra o réu"):
        capture_cpopg_partes("tjsp", CNJ, "search_reu_oculto.html", tjsp.com_reu_oculto)
    dump.assert_not_called()
