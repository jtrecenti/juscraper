"""O ``cjsg`` de cada portal lê as respostas reais gravadas: busca de duas páginas, de uma e sem resultado.

Cada portal entra em :data:`PORTAIS` com o registro dos mocks (o pedido de
abertura, quando há, e o de cada página, com o corpo ou a query exatos), as
colunas mínimas e as linhas de cada sample. Os samples têm os mesmos nomes em
todos os portais: ``results_normal_page_01`` e ``_02`` da busca "dano moral",
``single_page`` de uma busca de página única e ``no_results`` da busca sem
resultado. O que é só de um portal (cabeçalhos, URL por página, ementa
completa) fica no ``test_cjsg_contract.py`` dele; TJMT, TJPE, TJRR, TRF3 e STM,
de samples com outros nomes ou buscas, ficam fora da tabela, com contratos
próprios.
"""
from __future__ import annotations

import pytest
import responses

import juscraper as jus
from tests._cjsg_samples_contract import CENARIOS, PORTAIS, rodar
from tests._esaj import cjsg as esaj


@pytest.mark.parametrize("cenario", list(CENARIOS))
@pytest.mark.parametrize("sigla", list(PORTAIS))
@pytest.mark.usefixtures("txtcaptcha_falso")  # o TJMG resolve um captcha antes da busca
@responses.activate
def test_cjsg_le_os_samples(sigla, cenario, mocker):
    """Colunas mínimas, todas as linhas dos samples e, na busca paginada, o processo de cada linha."""
    mocker.patch("time.sleep")
    portal = PORTAIS[sigla]

    df = rodar(sigla, cenario)

    assert set(df.columns) >= portal.colunas
    assert len(df) == {"paginado": portal.linhas[0], "unica": portal.linhas[1], "vazio": 0}[cenario]
    if cenario == "paginado":  # página de resultados comuns: cada linha com o seu processo
        assert (df["processo"].fillna("").astype(str) != "").all()
        assert df["processo"].nunique() > 1


@pytest.mark.parametrize(
    ("sigla", "pesquisa", "linhas"),
    [
        ("tjac", "usucapiao rural familia", 5),
        # O formulário do TJAL só mostra a caixa de acórdãos, mas o eSAJ
        # responde à busca com ``tipoDecisaoSelecionados=D`` com a aba de monocráticas.
        ("tjal", "usucapiao predio rural", 2),
        ("tjam", "usucapiao predio rural", 1),
        ("tjce", "usucapiao predio rural", 9),
        ("tjms", "usucapiao", 6),
    ],
)
@responses.activate
def test_esaj_monocraticas_de_uma_pagina(sigla, pesquisa, linhas, mocker, tmp_path):
    """Busca de monocráticas: ``D`` no POST e no GET, e um GET só, porque o total cabe em uma página.

    A contagem pelo input ``-D`` está em ``TestCJSGNResultsInputDeclarado``.
    """
    mocker.patch("time.sleep")
    esaj.add_post(sigla, pesquisa, tipo_decisao="monocratica")
    esaj.add_get(sigla, 1, "cjsg/monocratica_single_page.html", tipo_decisao="monocratica")

    df = jus.scraper(sigla, download_path=str(tmp_path)).cjsg(pesquisa, tipo_decisao="monocratica")

    assert set(df.columns) >= esaj.COLUNAS
    assert len(df) == linhas
    assert len(responses.calls) == 2
