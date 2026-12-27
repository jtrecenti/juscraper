"""Testes ao vivo do ``cjsg`` do TSE: abrem o Chrome da máquina para o hCaptcha (precisam de rede e de tela)."""
import os
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus
from juscraper.common.datas import ler_data_br
from juscraper.courts.tse.client import HCAPTCHA_DO_TSE

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"),
        reason="o cjsg do TSE abre uma janela do Chrome, e esta máquina não tem tela",
    ),
]


@pytest.fixture(scope="module")
def tse():
    """Um raspador para o módulo; o Chrome dos tokens abre aqui, fora dos testes, e fecha no fim do módulo."""
    pytest.importorskip("playwright", reason="o cjsg do TSE precisa do extra navegador")
    with jus.scraper("tse") as tse:
        tse._gerador_de_token(HCAPTCHA_DO_TSE)()  # noqa: SLF001 - abre o Chrome antes do primeiro teste
        yield tse


# O repasse avisa quando a decisão que o desempate deixou de fora não vem em nenhuma passada.
@pytest.mark.filterwarnings("ignore:TSE.*passada.*ficou de fora:UserWarning")
def test_cjsg_busca_inteira_do_tse_sem_decisao_repetida(tse):
    """Em páginas de 10, a busca (68 decisões em 23/12/2026) passa por 7 páginas; o desempate muda a cada pedido."""
    df = tse.cjsg(
        "propaganda antecipada",
        tamanho_pagina=10,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/12/2024",
    )

    assert len(df) > 20
    assert df["codigo_decisao"].is_unique
    assert set(df["siglaTribunalJE"]) == {"TSE"}
    assert all(date(2024, 1, 1) <= valor <= date(2024, 12, 31) for valor in df["data_julgamento"])
    assert set(df["tipo_decisao_portal"]) <= {"Acórdão", "Resolução", "Decisão sem resolução"}


def test_cjsg_de_um_tre_com_tipos_e_data_de_publicacao(tse):
    df = tse.cjsg(
        "abuso de poder",
        paginas=1,
        tamanho_pagina=20,
        tribunal="tre-sp",
        tipo_decisao=["Acórdão", "Decisão monocrática"],
        data_publicacao_inicio="01/02/2025",
        data_publicacao_fim="28/02/2025",
        buscar_em="inteiro_teor",
    )

    assert len(df) > 0
    assert set(df["siglaTribunalJE"]) == {"TRE-SP"}
    assert set(df["tipo_decisao_portal"]) <= {"Acórdão", "Decisão monocrática"}
    # O filtro vale para alguma das publicações; ``data_publicacao`` é a primeira delas.
    for publicacoes in df["publicacoes"]:
        datas = [data for p in publicacoes if (data := ler_data_br(p["dataPublicacao"]))]
        assert any(date(2025, 2, 1) <= data <= date(2025, 2, 28) for data in datas), datas


def test_cjsg_sem_termo_lista_a_classe_inteira(tse):
    """As consultas julgadas em 2020, 92 em 26/12/2026: o portal as guarda como ``CTA`` e ``CtaEl``."""
    df = tse.cjsg(
        "",
        classe="Consulta",
        tipo_decisao=["Acórdão", "Resolução", "Decisão monocrática", "Decisão sem resolução"],
        data_julgamento_inicio="01/01/2020",
        data_julgamento_fim="31/12/2020",
    )

    assert len(df) >= 90
    assert df["codigo_decisao"].is_unique
    assert set(df["siglaClasse"]) == {"CTA", "CtaEl"}


def test_cjsg_sem_resultado(tse):
    df = tse.cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert df.empty


def test_baixar_inteiros_teores_da_tabela_com_acordao_e_monocratica(tse, tmp_path):
    """A monocrática vem com o texto inteiro na busca e sem PDF; o acórdão, com o resultado e o PDF."""
    tabelas = [
        tse.cjsg(
            "propaganda",
            paginas=1,
            tamanho_pagina=1,
            tipo_decisao=tipo,
            data_julgamento_inicio="01/01/2024",
            data_julgamento_fim="31/12/2024",
        )
        for tipo in ("Acórdão", "Decisão monocrática")
    ]
    df = pd.concat(tabelas, ignore_index=True)

    with pytest.warns(UserWarning, match="nao_encontrado: a busca marca a decisão como sem PDF"):
        baixados = tse.baixar_inteiros_teores(df, tmp_path)

    assert baixados["temInteiroTeorPDF"].tolist() == ["true", "false"]
    assert baixados["motivo_falha"].tolist() == [None, "nao_encontrado"]
    assert Path(baixados["caminho_inteiro_teor"][0]).read_bytes().startswith(b"%PDF-")
    assert baixados["inteiro_teor"].notna().tolist() == [False, True]
    assert baixados["inteiro_teor"][1] == baixados["decisao"][1]


def test_sentenca_traz_o_texto_inteiro_e_nao_tem_pdf(tse):
    df = tse.cjsg(
        "propaganda",
        paginas=1,
        tamanho_pagina=3,
        tribunal="tres",
        tipo_decisao="Sentença",
        data_julgamento_inicio="01/03/2025",
        data_julgamento_fim="31/03/2025",
    )

    assert len(df) > 0
    assert set(df["temInteiroTeorPDF"]) == {"false"}
    assert df["inteiro_teor"].tolist() == df["decisao"].tolist()
    assert df["inteiro_teor"].str.len().min() > 500
