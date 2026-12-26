"""O cjpg do eSAJ tem um laço de páginas por caminho, e todos conferem cada página do mesmo jeito.

Sem ``retomada``, a primeira passada e as novas passam por
``PassadasDoCjpg._percorrer``; com ``retomada``, pelo laço comum
(``baixar_paginas_pedidas``). Os dois conferem a página com ``ITENS_DO_CJPG``,
que passa por ``_raise_page_error``: a página de erro ou captcha com HTTP 200
é recusada em todo caminho. Antes de #1089 fechar a área, as novas passadas
tinham laço próprio, cuja conferência não via a página de captcha, e só o
laço sem retomada refazia a busca perdida pela sessão. O gate de um laço e
uma conferência fica em ``tests/_esaj/test_cjpg_um_laco_de_paginas_gates.py``.
"""
from __future__ import annotations

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from tests._esaj._portal_cjpg import N, PortalFalso

PAGINA_2_DE_CAPTCHA = {1: list(range(10)), 2: ("captcha", list(range(10, 20))), 3: [20]}


@pytest.mark.parametrize(
    "caminho",
    [
        pytest.param({"paginas": range(1, 4)}, id="primeira-passada"),
        pytest.param({"retomada": "coleta"}, id="retomada"),
    ],
)
@responses.activate
def test_pagina_de_captcha_e_recusada_em_todo_caminho(caminho, tmp_path, mocker):
    """A nova passada tem o teste dela em ``test_cjpg_passadas.py``."""
    mocker.patch("time.sleep")
    if "retomada" in caminho:
        caminho = {"retomada": str(tmp_path / caminho["retomada"])}
    PortalFalso("tjsp", [PAGINA_2_DE_CAPTCHA])

    tjsp = jus.scraper("tjsp", download_path=str(tmp_path), sleep_time=0)
    dia = {"data_disponibilizacao_inicio": "04/09/2023", "data_disponibilizacao_fim": "04/09/2023"}
    busca = {"classe": 8657, **dia, **caminho}

    with pytest.raises(ColetaParcialError) as excecao:
        tjsp.cjpg(**busca)

    assert "aptcha" in str(excecao.value)
    assert len(excecao.value.resultado) == (N - 10 if "paginas" in caminho else 10)
