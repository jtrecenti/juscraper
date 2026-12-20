"""Testes de ``juscraper.utils.facetas``: a escolha da faceta, o que fica fora dela e a conferência do pedaço."""
import pytest

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.utils.facetas import Faceta, FacetaQueNaoFechaError, conferir_pedaco, escolher_faceta


def test_escolhe_a_primeira_faceta_completa_de_campo_livre():
    facetas = [
        Faceta("relator", {"X": 5, "Y": 3}, completa=False),
        Faceta("orgao", {"A": 8}, completa=True),  # um valor só não parte
        Faceta("classe", {"c": 4, "d": 4}, completa=True),
        Faceta("assunto", {"s": 4, "t": 4}, completa=True),
    ]

    escolhidas = [escolher_faceta(facetas, usados, aceitar_incompleta=True) for usados in (set(), {"classe"})]
    assert [faceta.campo if faceta else None for faceta in escolhidas] == ["classe", "assunto"]


def test_sem_completa_a_incompleta_so_se_aceita():
    facetas = [Faceta("relator", {"X": 5, "Y": 3, "Z": 0}, completa=False), Faceta("orgao", {"A": 8}, completa=True)]

    assert escolher_faceta(facetas, set(), aceitar_incompleta=False) is None
    escolhida = escolher_faceta(facetas, set(), aceitar_incompleta=True)
    assert escolhida is not None
    assert escolhida.valores == {"X": 5, "Y": 3}  # o valor sem resultado não vira pedaço


@pytest.mark.parametrize(
    ("total", "completa", "fora"), [(10, False, 2), (7, False, 0), (None, True, 0), (None, False, None)]
)
def test_fora_da_faceta(total, completa, fora):
    assert Faceta("relator", {"X": 5, "Y": 3}, completa=completa).fora(total) == fora


def test_conferencia_exata_sem_teto():
    conferir_pedaco("o pedaço", 70, 70, tribunal="TJXX", itens="decisões")
    mensagem = "a faceta contou 70 decisões para o pedaço, e a busca filtrada por ela trouxe 71"
    with pytest.raises(FacetaQueNaoFechaError, match=mensagem) as erro:
        conferir_pedaco("o pedaço", 70, 71, tribunal="TJXX", itens="decisões")
    assert isinstance(erro.value, PaginaInesperadaError)
    assert erro.value.etapa == "divisão por faceta"


@pytest.mark.parametrize(("esperado", "total", "fecha"), [(6, 7, True), (6, 10, False), (6, 0, False), (0, 0, True)])
def test_conferencia_com_teto_tolera_o_indice_que_muda(esperado, total, fecha):
    """Com teto, só o pedaço no teto, ou vazio quando a faceta contou algum, mostra o filtro ignorado."""
    if fecha:
        conferir_pedaco("'relator=X'", esperado, total, tribunal="TJXX", itens="decisões", teto=10)
    else:
        with pytest.raises(FacetaQueNaoFechaError):
            conferir_pedaco("'relator=X'", esperado, total, tribunal="TJXX", itens="decisões", teto=10)
