"""``exigir_inteiro_positivo``: ``None`` só passa com ``aceita_none=True``."""
import pytest

from juscraper.core.base import exigir_inteiro_positivo


def test_none_e_recusado_por_padrao():
    with pytest.raises(TypeError, match=r"^max_retries deve ser um inteiro maior que zero, não None\.$"):
        exigir_inteiro_positivo("max_retries", None)


def test_none_passa_com_aceita_none():
    exigir_inteiro_positivo("teto", None, aceita_none=True)


@pytest.mark.parametrize(("valor", "erro"), [(0, ValueError), ("2", TypeError)])
def test_aceita_none_nao_dispensa_a_conferencia_do_valor(valor, erro):
    with pytest.raises(erro, match=r"^teto deve ser None ou um inteiro maior que zero"):
        exigir_inteiro_positivo("teto", valor, aceita_none=True)


def test_inteiro_positivo_passa():
    exigir_inteiro_positivo("teto", 1)
