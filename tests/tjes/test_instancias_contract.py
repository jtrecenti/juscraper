"""As duas instâncias do ``cjsg`` do TJES, pela ``jurisdicao`` dos cores do PJe, e a coluna ``instancia`` (#1457)."""
from __future__ import annotations

from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts.tjes.schemas import InputCJSGTJES
from tests._helpers import gravar_instancia_como_a_0_7_0
from tests.tjes._cjsg_contract import TAMANHO_DOS_SAMPLES, _add_page

PAGINA_1 = "cjsg/results_normal_page_01.json"


@pytest.mark.parametrize("core", ["pje2g", "pje2g_mono"])
@pytest.mark.parametrize(
    ("filtros", "jurisdicao"),
    [
        ({}, None),
        ({"turmas_recursais": False}, "Tribunal de Justiça"),
        ({"segundo_grau": False}, "Turma Recursal"),
    ],
)
@responses.activate
def test_cada_escolha_custa_uma_busca(mocker, core, filtros, jurisdicao):
    """O mock só responde ao pedido com a ``jurisdicao`` esperada, ou sem nenhuma no padrão."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, PAGINA_1, core=core, jurisdicao=jurisdicao)

    jus.scraper("tjes").cjsg("dano moral", paginas=1, core=core, tamanho_pagina=TAMANHO_DOS_SAMPLES, **filtros)

    assert len(responses.calls) == 1


@responses.activate
def test_coluna_instancia_acompanha_a_jurisdicao(mocker):
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, PAGINA_1)

    df = jus.scraper("tjes").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    pares = set(zip(df["jurisdicao"], df["instancia"], strict=True))
    assert pares == {("Turma Recursal", "turma_recursal"), ("Tribunal de Justiça", "segundo_grau")}


@pytest.mark.parametrize(
    ("core", "sample", "instancia"),
    [
        ("legado", "results_legado_page_01", "segundo_grau"),
        ("turma_recursal_legado", "results_turma_recursal_legado_page_01", "turma_recursal"),
    ],
)
@responses.activate
def test_base_antiga_tem_uma_instancia_so_e_recusa_os_filtros(mocker, core, sample, instancia):
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, f"cjsg/{sample}.json", core=core)
    tjes = jus.scraper("tjes")

    df = tjes.cjsg("dano moral", paginas=1, core=core, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert set(df["instancia"]) == {instancia}
    mensagem = f"core='{core}' é a base antiga de uma instância só.* não combina com turmas_recursais"
    with pytest.raises(ValidationError, match=mensagem):
        tjes.cjsg("dano moral", paginas=1, core=core, turmas_recursais=False)


@pytest.mark.parametrize(
    ("antigo", "conselho", "instancias"),
    [
        ("Tribunal de Justiça", "use turmas_recursais=False", ("segundo_grau",)),
        ("Turma Recursal", "use segundo_grau=False", ("turma_recursal",)),
    ],
)
def test_jurisdicao_ainda_vale_com_aviso(antigo, conselho, instancias):
    with pytest.warns(DeprecationWarning, match=f"jurisdicao='{antigo}' está deprecado .* {conselho}"):
        inp = InputCJSGTJES(pesquisa="x", jurisdicao=antigo)

    assert inp.instancias == instancias
    assert inp.jurisdicao_da_instancia == antigo


def test_jurisdicao_de_outro_nome_ou_junto_do_nome_novo_levanta():
    with pytest.raises(ValidationError, match="Input should be 'Tribunal de Justiça' or 'Turma Recursal'"):
        InputCJSGTJES.model_validate({"pesquisa": "x", "jurisdicao": "Vitória"})
    with pytest.raises(ValidationError, match=r"jurisdicao é o nome antigo de .* não combina com turmas_recursais"):
        InputCJSGTJES(pesquisa="x", jurisdicao="Turma Recursal", turmas_recursais=True)


@pytest.mark.parametrize(
    ("antigo", "filtros"),
    [(None, {}), ("Tribunal de Justiça", {"turmas_recursais": False}), ("Turma Recursal", {"segundo_grau": False})],
)
@responses.activate
def test_pasta_da_0_7_0_continua_so_a_mesma_busca(mocker, tmp_path, antigo, filtros):
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, PAGINA_1, jurisdicao=antigo)
    tjes = jus.scraper("tjes")
    pedido: dict[str, Any] = {
        "pesquisa": "dano moral", "paginas": 1, "tamanho_pagina": TAMANHO_DOS_SAMPLES, "retomada": tmp_path,
    }
    antes = tjes.cjsg(**pedido, **filtros)
    gravar_instancia_como_a_0_7_0(tmp_path, nome="jurisdicao", valor=antigo)

    pd.testing.assert_frame_equal(tjes.cjsg(**pedido, **filtros), antes)
    assert len(responses.calls) == 1
    outra: dict[str, Any] = {"turmas_recursais": False} if not filtros else {}
    with pytest.raises(PastaRecusadaError, match="parâmetros que diferem"):
        tjes.cjsg(**pedido, **outra)
