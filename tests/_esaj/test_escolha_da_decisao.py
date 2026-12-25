"""A escolha do documento da linha do cjsg, sem pedido (:mod:`juscraper.courts._esaj.escolha_da_decisao`).

As datas são de casos reais da sonda de 24/12/2026 (#1341).
"""

from datetime import date

import pytest

from juscraper.courts._esaj.escolha_da_decisao import DecisaoDaLinha, por_que_nao_e_o_acordao

CNJ = "0000000-00.2020.8.26.0000"


def _linha(julgamento, publicacao=None, tipo=None):
    return DecisaoDaLinha(CNJ, julgamento, publicacao, tipo)


def test_dias_da_monocratica_vao_da_publicacao_a_tres_dias_antes():
    # TJAC, 2014: monocrática de sexta publicada na segunda.
    linha = _linha(date(2014, 5, 26), date(2014, 8, 15), "monocratica")

    assert linha.dias_da_monocratica() == [date(2014, 8, 15), date(2014, 8, 14), date(2014, 8, 13), date(2014, 8, 12)]


def test_dias_da_monocratica_nao_vao_antes_do_julgamento():
    assert _linha(date(2014, 6, 30), date(2014, 7, 1)).dias_da_monocratica() == [date(2014, 7, 1), date(2014, 6, 30)]


@pytest.mark.parametrize("publicacao", [None, date(2026, 9, 28)], ids=["sem_publicacao", "publicacao_antes"])
def test_sem_publicacao_que_sirva_a_monocratica_so_pode_estar_no_dia_do_julgamento(publicacao):
    assert _linha(date(2026, 9, 29), publicacao, "monocratica").dias_da_monocratica() == [date(2026, 9, 29)]
    assert _linha(date(2026, 9, 29), publicacao).dia_da_publicacao is None


@pytest.mark.parametrize(
    ("linha", "documento", "julgados", "monocraticas", "motivo"),
    [
        # TJAC, 2014: a publicação é a de uma carga meses depois, e o acórdão é o do julgamento.
        (_linha(date(2014, 6, 23), date(2014, 9, 30), "acordao"), date(2014, 6, 25), [date(2014, 6, 23)], [], None),
        # TJSP: o acórdão da linha pede senha, e o achado é o dos embargos.
        (
            _linha(date(2023, 6, 29), date(2023, 9, 18), "acordao"),
            date(2023, 10, 24), [date(2023, 6, 29), date(2023, 10, 24)], [], "24/10/2023",
        ),
        # O mesmo, na tabela sem as duas colunas.
        (_linha(date(2023, 6, 29)), date(2023, 10, 24), [date(2023, 6, 29), date(2023, 10, 24)], [], "24/10/2023"),
        # A data do cjsg é anterior à do único julgamento; sem a publicação, o acórdão continua valendo.
        (_linha(date(2020, 4, 16)), date(2020, 7, 3), [date(2020, 7, 3)], [], None),
        # A publicação anterior ao julgamento não serve para conferir: vale como a ausente.
        (_linha(date(2020, 4, 16), date(2020, 4, 15)), date(2020, 7, 3), [date(2020, 7, 3)], [], None),
        # Com ela, o acórdão deveria estar no dia da publicação.
        (_linha(date(2020, 4, 16), date(2020, 5, 1)), date(2020, 7, 3), [date(2020, 7, 3)], [], "03/07/2020"),
        # Dois julgamentos depois da data: não há como saber de qual é a linha.
        (_linha(date(2025, 1, 2)), date(2025, 6, 2), [date(2025, 3, 1), date(2025, 6, 1)], [], "01/03/2025"),
        # TJAC 1000687-53.2023: monocrática de 30/06, agravo interno julgado em 27/07.
        (
            _linha(date(2023, 6, 30)),
            date(2023, 7, 27), [date(2023, 7, 27)], [date(2023, 6, 30)], "30/06/2023 há uma decisão monocrática",
        ),
        # Monocrática no dia de um julgamento: a linha pode ser a do acórdão.
        (_linha(date(2023, 6, 30)), date(2023, 7, 3), [date(2023, 6, 30)], [date(2023, 6, 30)], None),
        # Monocrática com a data do acórdão anterior, sem o tipo: a publicação a denuncia.
        (
            _linha(date(2017, 9, 12), date(2022, 4, 20)),
            date(2017, 9, 13), [date(2017, 9, 12)], [date(2022, 4, 20)], "20/04/2022, a data de publicação",
        ),
        # A linha que se diz acórdão não é recusada por isso.
        (
            _linha(date(2017, 9, 12), date(2022, 4, 20), "acordao"),
            date(2017, 9, 13), [date(2017, 9, 12)], [date(2022, 4, 20)], None,
        ),
        # Processo sem a tabela de julgamentos: nada desmente o acórdão.
        (_linha(date(2026, 5, 12)), date(2026, 5, 14), [], [], None),
    ],
)
def test_por_que_nao_e_o_acordao(linha, documento, julgados, monocraticas, motivo):
    recusa = por_que_nao_e_o_acordao(linha, documento, julgados, monocraticas)

    if motivo is None:
        assert recusa is None
    else:
        assert recusa is not None
        assert motivo in recusa
