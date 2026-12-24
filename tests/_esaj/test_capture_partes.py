"""Captura das páginas dos testes de ``partes`` (``capture_cpopg_partes``): só a página pedida, sem nomes reais."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import responses

from juscraper.courts._esaj.base import EsajSearchScraper
from tests._helpers import classe_da_sigla, load_sample
from tests.fixtures.capture import _esaj_cpopg, _pseudonimizar, tjsp
from tests.fixtures.capture._esaj_cpopg import capture_cpopg_partes, com_mais_partes, com_reu_preso

BUSCA = f"{tjsp.ESAJ_BASE}cpopg/search.do"
CNJ = tjsp.CPOPG_CNJ_REU_PRESO
# Os nomes fictícios dos samples voltam a ser "reais" para a captura trocá-los de
# novo; nenhuma palavra deles aparece em outro ponto das páginas.
NOMES = {
    "Parte Ficticia 1": "Joana Exemplar Teixeira",
    "Parte Ficticia 2": "Carlos Modelo Prado",
    "Parte Ficticia 3": "Beatriz Amostra Lins",
    "Parte Ficticia 4": "Rui Quaresma Moreira",
    "Parte Ficticia 5": "Ana Ensaio Brito",
    "Advogado Ficticio 1": "Otavio Zanetti Quintela",
    "Advogado Ficticio 2": "Helena Fontoura Bastos",
}


@pytest.fixture
def dump(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """A gravação do arquivo pronto, depois da pseudonimização do ``dump``."""
    mock = MagicMock()
    monkeypatch.setattr(_pseudonimizar, "escrever", mock)
    monkeypatch.setattr(_esaj_cpopg, "PAUSA", 0)
    return mock


def _pagina_com_nomes(sigla: str = "tjsp") -> str:
    html = load_sample(sigla, "cpopg/search_reu_preso.html")
    for ficticio, real in NOMES.items():
        html = html.replace(ficticio, real)
    return html


@responses.activate
def test_grava_a_pagina_sem_os_nomes(dump: MagicMock) -> None:
    responses.get(BUSCA, body=_pagina_com_nomes())

    capture_cpopg_partes("tjsp", CNJ, "search_reu_preso.html", com_reu_preso)

    (destino, conteudo), _ = dump.call_args
    assert destino.parts[-3:] == ("samples", "cpopg", "search_reu_preso.html")
    gravado = conteudo.decode("utf-8")
    assert not [real for real in NOMES.values() if real in gravado]
    assert gravado.count('class="reuPreso"') == load_sample("tjsp", "cpopg/search_reu_preso.html").count(
        'class="reuPreso"'
    )


@responses.activate
def test_tira_as_movimentacoes(dump: MagicMock) -> None:
    """O corpo das tabelas de movimentações sai: o texto livre cita quem não está na tabela de partes."""
    html = _pagina_com_nomes("tjal").replace(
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
    responses.get(BUSCA, body=_pagina_com_nomes().replace('class="reuPreso"', 'class="outra"'))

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
def test_nome_que_sobra_na_pagina_interrompe(dump: MagicMock) -> None:
    """Uma parte citada só pelo sobrenome, fora da tabela de partes, não passa."""
    html = _pagina_com_nomes().replace("</body>", "<p>Certidão: intimado o Sr. Quintela.</p></body>")
    responses.get(BUSCA, body=html)

    with pytest.raises(RuntimeError, match=r"palavras dos nomes trocados: \['Quintela'\]"):
        capture_cpopg_partes("tjsp", CNJ, "search_reu_preso.html", com_reu_preso)
    dump.assert_not_called()


@responses.activate
def test_reu_oculto_recusa_pagina_que_mostra_o_reu(dump: MagicMock) -> None:
    responses.get(BUSCA, body=_pagina_com_nomes())

    with pytest.raises(RuntimeError, match="a página mostra o réu"):
        capture_cpopg_partes("tjsp", CNJ, "search_reu_oculto.html", tjsp.com_reu_oculto)
    dump.assert_not_called()


@responses.activate
def test_palavra_do_foro_fora_do_foro_interrompe(dump: MagicMock) -> None:
    """A cidade do foro só é tolerada no foro e na vara: no nome de uma parte, citada em outro ponto, recusa."""
    html = _pagina_com_nomes().replace("Rui Quaresma Moreira", "Rui Preto Moreira")
    html = html.replace("</body>", "<p>Certidão: intimado o Sr. Preto.</p></body>")
    responses.get(BUSCA, body=html)

    with pytest.raises(RuntimeError, match=r"palavras dos nomes trocados: \['Preto'\]"):
        capture_cpopg_partes("tjsp", CNJ, "search_reu_preso.html", com_reu_preso)
    dump.assert_not_called()


@responses.activate
def test_palavra_do_foro_so_no_foro_grava(dump: MagicMock) -> None:
    """A cidade do foro repetida no nome de uma parte passa quando só o foro a cita.

    O sample também cita a cidade nos dados da delegacia; ali ela sai trocada,
    para que só o foro a traga.
    """
    html = _pagina_com_nomes().replace("Rui Quaresma Moreira", "Rui Preto Moreira")
    html = html.replace("Rio Preto-SP", "Cidade Ficticia-SP").replace("RIO PRETO", "CIDADE FICTICIA")
    responses.get(BUSCA, body=html)

    capture_cpopg_partes("tjsp", CNJ, "search_reu_preso.html", com_reu_preso)

    gravado = dump.call_args.args[1].decode("utf-8")
    assert "Rui Preto Moreira" not in gravado
    assert "Foro de São José do Rio Preto" in gravado
