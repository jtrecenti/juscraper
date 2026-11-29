"""Testes granulares dos helpers compartilhados da família ``_trf``.

A família serve TRF1, TRF5 e TJPE (PJe ConsultaPública em JSF). Os samples
em ``tests/_trf/samples/cpopg/`` são páginas de detalhe reais do PJe JSF,
capturadas do TRF3 antes de ele migrar para a API JSON. São as únicas com
dois sliders Richfaces (movimentações e documentos) na mesma página, o que
permite testar que cada extrator pega o seu.
"""
from __future__ import annotations

import re

import pytest

from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.courts._trf.download import (
    DOCUMENTOS,
    MOVIMENTACOES,
    MovsPagination,
    TabelaPaginada,
    _check_bot_challenge,
    extract_documento_urls,
    paginacao_da_tabela,
)
from tests._helpers import load_sample_bytes


def _detail(nome: str) -> str:
    return load_sample_bytes("_trf", f"cpopg/{nome}").decode("latin-1")


def _paginador(detail: str, tabela: TabelaPaginada) -> MovsPagination | None:
    """O slider que :func:`paginacao_da_tabela` acha para ``tabela``, o caminho de produção."""
    paginacao = paginacao_da_tabela(detail, tabela, "TRF3")
    assert paginacao is not None
    return paginacao.paginador


class _FakeResp:
    def __init__(self, status_code: int, content: bytes, url: str = "https://example.com/x") -> None:
        self.status_code = status_code
        self.content = content
        self.url = url


def test_akamai_block_raises_dedicated_exception() -> None:
    """403 ``Access Denied`` (Akamai) vira ``BotChallengeBlockedError`` com a referência."""
    resp = _FakeResp(
        403,
        b"<HTML><HEAD><TITLE>Access Denied</TITLE></HEAD><BODY><H1>Access Denied</H1>"
        b" Reference&#32;&#35;18&#46;27f62917&#46;1779623119&#46;a59b1f4c</BODY></HTML>",
    )
    with pytest.raises(BotChallengeBlockedError) as exc_info:
        _check_bot_challenge(resp, "TRF1")  # type: ignore[arg-type]
    err = exc_info.value
    assert err.tribunal == "TRF1"
    assert err.reference == "18.27f62917.1779623119.a59b1f4c"
    msg = str(err)
    assert "aguarde" in msg
    assert "VPN" in msg or "hotspot" in msg


def test_check_bot_challenge_ignores_legitimate_403() -> None:
    """403 sem ``Access Denied`` segue para ``raise_for_status``."""
    _check_bot_challenge(_FakeResp(403, b"<html>403 - not authorized</html>"))  # type: ignore[arg-type]


def test_check_bot_challenge_ignores_non_403() -> None:
    """Só 403 dispara a detecção."""
    _check_bot_challenge(_FakeResp(500, b"Access Denied"))  # type: ignore[arg-type]


def test_paginador_das_movimentacoes_e_o_das_movimentacoes_nao_o_dos_documentos() -> None:
    """Com dois sliders na página, a tabela das movimentações pega o das movimentações."""
    info = _paginador(_detail("detail_paginated.html"), MOVIMENTACOES)
    assert info is not None
    assert info.max_pages > 1
    assert info.container_id != info.form_id
    assert info.slider_input_name.startswith(info.form_id + ":")
    assert info.ajax_source_name.startswith(info.form_id + ":")
    assert info.view_state


@pytest.mark.parametrize("tabela", [MOVIMENTACOES, DOCUMENTOS], ids=["movimentacoes", "documentos"])
def test_mesclar_sem_paginas_extras_devolve_o_detalhe(tabela: TabelaPaginada) -> None:
    """Sem páginas extras, o HTML volta idêntico."""
    detail = _detail("detail_paginated.html")
    assert tabela.mesclar(detail, []) is detail


def test_paginador_dos_documentos_e_proprio() -> None:
    """Mais de 15 documentos expõem um slider próprio, distinto do das movimentações."""
    detail = _detail("detail_paginated.html")
    movs_info = _paginador(detail, MOVIMENTACOES)
    docs_info = _paginador(detail, DOCUMENTOS)
    assert movs_info is not None
    assert docs_info is not None
    assert docs_info.max_pages > 1
    assert movs_info.form_id != docs_info.form_id
    assert movs_info.slider_input_name != docs_info.slider_input_name


def test_documentos_sem_slider_ate_15() -> None:
    """Até 15 documentos, o PJe não renderiza o slider."""
    assert _paginador(_detail("detail_normal.html"), DOCUMENTOS) is None


def test_mesclar_documentos_acrescenta_no_tbody_dos_documentos() -> None:
    """``DOCUMENTOS.mesclar`` acrescenta as linhas no tbody dos documentos."""
    detail = _detail("detail_paginated.html")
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
