"""O cjpg do eSAJ tem um laço de páginas por caminho, e todos conferem cada página do mesmo jeito.

Sem ``retomada``, a primeira passada e as novas passam por
``PassadasDoCjpg._percorrer``; com ``retomada``, pelo laço comum
(``baixar_paginas_pedidas``). Os dois conferem a página com ``ITENS_DO_CJPG``,
que passa por ``_raise_page_error``: a página de erro ou captcha com HTTP 200
é recusada em todo caminho. Antes de #1089 fechar a área, as novas passadas
tinham laço próprio, cuja conferência não via a página de captcha, e só o
laço sem retomada refazia a busca perdida pela sessão.
"""
from __future__ import annotations

import warnings

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_com_escopo
from tests._esaj._portal_cjpg import N, PortalFalso

LACOS = {
    "ConferenciaDePaginas": ["courts/_esaj/cjpg_passadas.py:PassadasDoCjpg._percorrer"],
    "paginas_restantes": ["courts/_esaj/cjpg_passadas.py:PassadasDoCjpg._percorrer"],
    "conferir_itens": ["courts/_esaj/cjpg_passadas.py:PassadasDoCjpg._guardar_lida"],
    "baixar_paginas_pedidas": ["courts/_esaj/cjpg_download.py:cjpg_download"],
}
"""Onde o cjpg monta a conferência, percorre as páginas e confere cada uma: um lugar para cada."""


def test_um_laco_de_paginas_e_uma_conferencia_no_cjpg():
    arvores = arvores_do_pacote()
    achados: dict[str, list[str]] = {}
    for rel in sorted(rel for rel in arvores if rel.startswith("courts/_esaj/cjpg")):
        for escopo, no, _ in nos_com_escopo(arvores[rel]):
            if (nome := nome_chamado(no)) in {*LACOS, "conferir"}:
                achados.setdefault(nome or "", []).append(f"{rel}:{escopo}")
    assert achados == LACOS, (
        "O cjpg ganhou outro laço de páginas ou outra conferência: passe as páginas por "
        "PassadasDoCjpg._percorrer (sem retomada) ou pelo laço comum (com retomada), conferidas por ITENS_DO_CJPG."
    )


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
    busca = {"classe": 8657, "data_julgamento_inicio": "04/09/2023", "data_julgamento_fim": "04/09/2023", **caminho}

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with pytest.raises(ColetaParcialError) as excecao:
            tjsp.cjpg(**busca)

    assert "aptcha" in str(excecao.value)
    assert len(excecao.value.resultado) == (N - 10 if "paginas" in caminho else 10)
