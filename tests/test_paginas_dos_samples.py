"""O fixture ``paginas_dos_samples`` não deixa nas classes o tamanho de página dos samples."""
from __future__ import annotations

import importlib

import pytest

from tests._helpers import classe_da_sigla


@pytest.mark.parametrize("tribunal", ["stm", "tjro", "tjsc", "tjto"])
def test_pasta_guarda_o_tamanho_do_pacote_mesmo_lida_num_teste_offline(tribunal):
    """O que a classe calcula na primeira leitura vale até o fim do processo, também nos testes sem o fixture."""
    dos_samples = importlib.import_module(f"juscraper.courts.{tribunal}.download").RESULTS_PER_PAGE

    opcoes = classe_da_sigla(tribunal)._opcoes_da_pasta  # noqa: SLF001 - o ponto do teste é o valor guardado na classe

    assert opcoes.identidade["tamanho_pagina"] > dos_samples
