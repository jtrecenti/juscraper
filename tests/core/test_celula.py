"""Contratos da leitura de célula da tabela de entrada (``juscraper.common.celula``)."""
import pytest

from juscraper.common.celula import celula_vazia, texto_da_celula
from tests.core._celula import CELULAS


@pytest.mark.parametrize(("valor", "vazia", "texto"), CELULAS)
def test_celula_da_tabela_de_entrada(valor, vazia, texto):
    assert celula_vazia(valor) is vazia
    assert texto_da_celula(valor) == texto
