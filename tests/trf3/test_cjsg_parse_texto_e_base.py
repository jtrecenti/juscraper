"""Texto dos blocos e base de cada página na lista resumida do ``cjsg`` do TRF3."""

from __future__ import annotations

import pytest

from juscraper.courts.trf3.cjsg_parse import cjsg_parse_manager
from tests._helpers import load_sample

PAGINAS_COM_DOCUMENTOS = [
    "acordaos_2012.html",
    "monocraticas_page_01.html",
    "monocraticas_turmas_recursais_page_01.html",
    "results_normal_page_01.html",
    "results_normal_page_02.html",
    "single_page.html",
    "turmas_recursais_page_01.html",
]


def test_br_seguidos_viram_uma_linha_em_branco() -> None:
    """Os ``<br>`` em sequência entre os parágrafos da ementa viram uma linha em branco, não várias."""
    df = cjsg_parse_manager([load_sample("trf3", "cjsg/single_page.html")])

    # No HTML, três ``<br>`` separam a linha do fiscal da lei do título "Ementa".
    assert "FISCAL DA LEI: MINISTERIO PUBLICO FEDERAL - PR/SP\n\nEmenta\n\nPROCESSO CIVIL." in df.iloc[0]["ementa"]


@pytest.mark.parametrize("nome", PAGINAS_COM_DOCUMENTOS)
def test_nenhum_bloco_tem_mais_de_uma_linha_em_branco_seguida(nome: str) -> None:
    """Em todas as páginas capturadas, ementa e inteiro teor não têm duas linhas em branco seguidas."""
    df = cjsg_parse_manager([load_sample("trf3", f"cjsg/{nome}")])

    textos = [t for coluna in ("ementa", "inteiro_teor") for t in df[coluna] if isinstance(t, str)]
    assert textos
    assert not any("\n\n\n" in t for t in textos)


def test_titulo_de_base_desconhecida_deixa_base_vazia_e_le_os_documentos() -> None:
    """Uma base com título que o parser não conhece sai ``None``, sem derrubar a leitura da página."""
    html = load_sample("trf3", "cjsg/results_normal_page_01.html")
    assert "Pesquisa de Jurisprudência - Base TRF3" in html
    html = html.replace("Pesquisa de Jurisprudência - Base TRF3", "Pesquisa de Jurisprudência - Base Nova")

    df = cjsg_parse_manager([html])

    assert len(df) == 10
    assert df["base"].isna().all()
    assert df["processo"].notna().all()
