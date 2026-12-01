"""Polos, MPF e perito do TRF6 ``cpopg`` na tabela de partes; os polos pela posição, qualquer que seja o rótulo."""
from __future__ import annotations

import pytest

from juscraper.courts.trf6.parse import parse_detail
from tests.trf6._mock import detalhe, sem, sem_faixa_dupla


@pytest.mark.parametrize(
    ("sample", "passivo"),
    [
        # Procedimento comum: AUTOR | RÉU.
        ("detail_normal.html", "SUBPROCURADORIA REGIONAL FEDERAL DA 6 REGIÃO"),
        # O mesmo processo, já em cumprimento de sentença: EXEQUENTE | EXECUTADO.
        ("detail_cumprimento_sentenca.html", "NPREV - ATUAÇÃO PREVIDENCIÁRIA PRIORITÁRIA"),
    ],
)
def test_polos_pela_posicao(sample, passivo):
    record = parse_detail(detalhe(sample))

    assert [p["descricao"] for p in record["polo_ativo"]] == [
        "- SANDRA MARCIA TOSTES (017.**********) | ALESSANDRA APARECIDA ESTEVAO SOARES MG142599"
    ]
    (polo_passivo,) = record["polo_passivo"]
    assert polo_passivo["descricao"].startswith("- INSTITUTO NACIONAL DO SEGURO SOCIAL")
    assert passivo in polo_passivo["descricao"]
    assert record["mpf"]
    assert record["perito"]


@pytest.mark.parametrize(
    ("sample", "rotulo", "polo_lido", "polo_vazio"),
    [
        ("detail_cumprimento_sentenca.html", "AUTOR", "polo_ativo", "polo_passivo"),
        ("detail_normal.html", "RÉU", "polo_passivo", "polo_ativo"),
    ],
)
def test_sem_faixa_dupla_vale_o_rotulo(sample: str, rotulo: str, polo_lido: str, polo_vazio: str) -> None:
    """Sem a faixa de dois rótulos, a faixa ``AUTOR`` dá o polo ativo e a ``RÉU``, o passivo."""
    record = parse_detail(sem_faixa_dupla(rotulo, sample))

    assert [p["descricao"].split(" (")[0] for p in record[polo_lido]] == ["- SANDRA MARCIA TOSTES"]
    assert record[polo_vazio] == []


def test_faixa_dupla_de_mpf_e_perito_nao_e_a_dos_polos():
    html = detalhe("detail_normal.html").replace(
        '<th class="infraTh" width="50%">AUTOR</th><th class="infraTh" width="50%">RÉU</th>',
        '<th class="infraTh" width="50%">MPF</th><th class="infraTh" width="50%">PERITO</th>',
    )
    record = parse_detail(html)
    assert record["polo_ativo"] == []
    assert record["polo_passivo"] == []


def test_sem_mpf_nem_perito_saem_listas_vazias() -> None:
    """Sem as faixas de MPF e de perito, as colunas saem ``[]``, e não ``None``."""
    html = detalhe("detail_normal.html")
    html = sem(r'<tr><th class="infraTh" colspan=2>MPF</th></tr>.*?</tr>', html)
    html = sem(r'<tr><th class="infraTh" colspan=2>PERITO</th></tr>.*?</tr>', html)

    record = parse_detail(html)

    assert record["mpf"] == []
    assert record["perito"] == []
    assert record["polo_ativo"]


def test_sem_tabela_de_partes_todos_os_polos_vazios() -> None:
    tabela = r'<table class="infraTable " summary="Partes e Representantes">.*?</table>'
    html = sem(tabela, detalhe("detail_normal.html"))

    record = parse_detail(html)

    assert [record[k] for k in ("polo_ativo", "polo_passivo", "mpf", "perito")] == [[], [], [], []]
    assert record["processo"] == "1005229-55.2023.4.06.3801"
