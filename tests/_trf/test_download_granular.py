"""Testes granulares dos helpers compartilhados da família ``_trf``.

A família serve TRF5 e TJPE (PJe ConsultaPública em JSF). Os samples
em ``tests/_trf/samples/cpopg/`` são páginas de detalhe reais do PJe JSF,
capturadas do TRF3 antes de ele migrar para a API JSON. São as únicas com
dois sliders Richfaces (movimentações e documentos) na mesma página, o que
permite testar que cada extrator pega o seu.
"""
from __future__ import annotations

import re

import pytest

from juscraper.courts._trf.download import (
    DOCUMENTOS,
    MOVIMENTACOES,
    MovsPagination,
    TabelaPaginada,
    extract_documento_urls,
    paginacao_da_tabela,
)
from tests._trf._samples import cpopg_html


def _paginador(detail: str, tabela: TabelaPaginada) -> MovsPagination | None:
    """O slider que :func:`paginacao_da_tabela` acha para ``tabela``, o caminho de produção."""
    paginacao = paginacao_da_tabela(detail, tabela, "TRF3")
    assert paginacao is not None
    paginador = paginacao.paginador
    assert paginador is None or isinstance(paginador, MovsPagination)
    return paginador


def test_paginador_das_movimentacoes_e_o_das_movimentacoes_nao_o_dos_documentos() -> None:
    """Com dois sliders na página, a tabela das movimentações pega o das movimentações."""
    info = _paginador(cpopg_html("_trf", "detail_paginated.html"), MOVIMENTACOES)
    assert info is not None
    assert info.max_pages > 1
    assert info.container_id != info.form_id
    assert info.slider_input_name.startswith(info.form_id + ":")
    assert info.ajax_source_name.startswith(info.form_id + ":")
    assert info.view_state


@pytest.mark.parametrize("tabela", [MOVIMENTACOES, DOCUMENTOS], ids=["movimentacoes", "documentos"])
def test_mesclar_sem_paginas_extras_devolve_o_detalhe(tabela: TabelaPaginada) -> None:
    """Sem páginas extras, o HTML volta idêntico."""
    detail = cpopg_html("_trf", "detail_paginated.html")
    assert tabela.mesclar(detail, []) is detail


def test_paginador_dos_documentos_e_proprio() -> None:
    """Mais de 15 documentos expõem um slider próprio, distinto do das movimentações."""
    detail = cpopg_html("_trf", "detail_paginated.html")
    movs_info = _paginador(detail, MOVIMENTACOES)
    docs_info = _paginador(detail, DOCUMENTOS)
    assert movs_info is not None
    assert docs_info is not None
    assert docs_info.max_pages > 1
    assert movs_info.form_id != docs_info.form_id
    assert movs_info.slider_input_name != docs_info.slider_input_name


def test_documentos_sem_slider_ate_15() -> None:
    """Até 15 documentos, o PJe não renderiza o slider."""
    assert _paginador(cpopg_html("_trf", "detail_normal.html"), DOCUMENTOS) is None


def test_mesclar_documentos_acrescenta_no_tbody_dos_documentos() -> None:
    """``DOCUMENTOS.mesclar`` acrescenta as linhas no tbody dos documentos."""
    detail = cpopg_html("_trf", "detail_paginated.html")
    page1_urls = extract_documento_urls(detail)
    m = re.search(
        r'<tbody[^>]*\bid="[^"]*:processoDocumentoGridTab:tb"[^>]*>.*?</tbody>',
        detail,
        re.DOTALL,
    )
    assert m is not None
    fake_page2 = m.group()
    merged = DOCUMENTOS.mesclar(detail, [fake_page2])
    assert len(merged) > len(detail)
    # Os ids repetidos da página forjada são deduplicados pelo extrator.
    assert len(extract_documento_urls(merged)) == len(page1_urls)


@pytest.mark.parametrize("tribunal", ["trf1", "trf5"])
def test_extract_documento_urls_acha_cada_peca_do_detalhe_uma_vez(tribunal: str) -> None:
    ids = [doc_id for _, doc_id in extract_documento_urls(cpopg_html(tribunal, "detail_normal.html"))]
    assert ids
    assert len(ids) == len(set(ids))
    assert extract_documento_urls("<html><body>nada</body></html>") == []
