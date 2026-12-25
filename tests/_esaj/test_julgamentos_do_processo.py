"""A tabela "Julgamentos" da página do 2º grau, com um leitor só para o ``cposg`` do TJSP e o acórdão por processo.

A lista vazia é também o resultado do processo ainda não julgado, e desliga a
conferência que recusa o acórdão de outro julgamento: por isso o teste direto.
"""
from datetime import date

import pytest

from juscraper.core.html import parse_html
from juscraper.courts._esaj.processo import datas_dos_julgamentos
from juscraper.courts._esaj.secoes import Julgamento, julgamentos_do_processo
from tests._helpers import load_sample, trocar_todas

ESTILO = 'style="margin-left:15px; margin-top:1px;"'


@pytest.mark.parametrize(
    ("tribunal", "sample", "datas"),
    [
        ("tjac", "acordao/dois_acordaos/search.html", [date(2026, 10, 27), date(2026, 4, 21)]),
        ("tjam", "acordao/monocratica_e_acordao/show_P00008FVA0000.html", [date(2021, 3, 4), date(2021, 7, 15)]),
        ("tjam", "acordao/monocratica_e_acordao/show_P0000BOPW0000.html", []),
        ("tjsp", "cposg/show_com_incidentes.html", [date(2019, 8, 1)]),
    ],
)
def test_datas_dos_julgamentos_nas_paginas_reais(tribunal, sample, datas):
    pagina = load_sample(tribunal, sample)
    assert datas_dos_julgamentos(pagina) == datas
    assert datas_dos_julgamentos(trocar_todas(pagina, ESTILO, "")) == datas


def test_linha_na_tabela_do_cabecalho_e_linha_de_pauta():
    """A linha na mesma tabela do cabeçalho é lida; a de pauta sai na lista, e não entre as datas."""
    pagina = (
        "<html><body><table><tr><td>Data</td><td>Situação do julgamento</td><td>Decisão</td></tr>"
        "<tr><td></td><td></td><td></td></tr>"
        "<tr><td>01/10/2026</td><td>Adiado</td><td></td></tr>"
        "<tr><td>08/10/2026</td><td>Julgado virtualmente</td><td>V. U.</td></tr></table></body></html>"
    )
    assert julgamentos_do_processo(parse_html(pagina)) == [
        Julgamento("01/10/2026", "Adiado", ""),
        Julgamento("08/10/2026", "Julgado virtualmente", "V. U."),
    ]
    assert datas_dos_julgamentos(pagina) == [date(2026, 10, 8)]
