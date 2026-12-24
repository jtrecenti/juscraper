"""O ``inteiro_teor`` dos acórdãos e o texto com os termos destacados pela busca no cjsg do TJRR (#1326).

O acordeão "INTEIRO TEOR" de cada acórdão traz o texto inteiro numa ``div``
oculta. Os samples guardam a página como o portal a serviu, sem corte: o texto
vai até a assinatura do relator. Nos acórdãos de 2026 dos samples da busca
"dano moral", o texto vem sem ``<br>``; em ``inteiro_teor_com_quebras.html``,
de 2018, as linhas vêm separadas por ``<br>``.
"""
from __future__ import annotations

import pytest
from bs4 import BeautifulSoup

from juscraper.courts.tjrr.download import _extract_cdata
from juscraper.courts.tjrr.parse import cjsg_parse_manager
from tests._helpers import load_sample
from tests.tjrr._helpers import get_datatable_id


def _pagina(sample: str) -> str:
    html = load_sample("tjrr", f"cjsg/{sample}")
    return _extract_cdata(html, get_datatable_id("dataTablePesquisa")) if sample.endswith(".xml") else html


@pytest.mark.parametrize(
    ("sample", "com_texto"),
    [
        # O 10º acórdão de step_02_search.html e os 6 de step_03_pagina_02.xml sem texto estão em segredo de justiça.
        ("step_02_search.html", [True] * 9 + [False] * 11),
        ("single_page.html", [True] * 10 + [False] * 10),
        ("step_03_pagina_02.xml", [False, False, True, True, True, False, False, False, False, True]),
        ("inteiro_teor_com_quebras.html", [True, True]),
    ],
)
def test_inteiro_teor_nos_acordaos_fora_de_segredo(sample, com_texto):
    """Só os acórdãos fora de segredo de justiça trazem o texto; as monocráticas, só o PDF."""
    df = cjsg_parse_manager([_pagina(sample)])

    assert df["inteiro_teor"].notna().tolist() == com_texto


@pytest.mark.parametrize(
    ("sample", "linha", "comeco", "fim", "tamanho"),
    [
        (
            "step_02_search.html", 0,
            "PODER JUDICIÁRIO DO ESTADO DE RORAIMA CÂMARA CÍVEL - PROJUDI Praça do Centro Cívico",
            "Boa Vista/RR, 12 de novembro de 2026 Des. Parte Ficticia 12 Relator",
            28616,
        ),
        (
            "step_02_search.html", 3,
            "PODER JUDICIÁRIO DO ESTADO DE RORAIMA CÂMARA CÍVEL - PROJUDI",
            "Boa Vista/RR, 12 de novembro de 2026. Desa. Tânia Vasconcelos Relatora (Assinado Eletronicamente)",
            37800,
        ),
        (
            "step_03_pagina_02.xml", 2,
            "PODER JUDICIÁRIO DO ESTADO DE RORAIMA CÂMARA CRIMINAL - PROJUDI",
            "Relator (Assinado digitalmente – Sistema CNJ – PROJUDI)",
            21876,
        ),
        (
            "inteiro_teor_com_quebras.html", 0,
            "CÂMARA CÍVEL - PRIMEIRA TURMA\nEMBARGOS DE DECLARAÇÃO NA APELAÇÃO CÍVEL Nº 0801611-50.2016.8.23.0010",
            "21 de junho de 2018.\nDes. Almiro Padilha Relator (Assinado eletronicamente - PROJUDI)",
            10617,
        ),
        (
            "inteiro_teor_com_quebras.html", 1,
            "CÂMARA CÍVEL - PRIMEIRA TURMA\nAPELAÇÃO CÍVEL Nº 0801611-50.2016.8.23.0090\nORIGEM: 2ª VARA CÍVEL\n",
            "Boa Vista - RR, 22 de março de 2018.\nDes. Almiro Padilha\nRelator",
            11038,
        ),
    ],
    ids=["0849508", "0809167", "pagina_02", "embargos_2018", "apelacao_2018"],
)
def test_inteiro_teor_vai_ate_a_assinatura(sample, linha, comeco, fim, tamanho):
    r"""O texto sai inteiro, do cabeçalho à assinatura, sem HTML nem espaço não separável.

    O ``<br>`` vira quebra de linha, e as palavras dos dois lados dele não se
    colam ("CÍVEL - PRIMEIRA TURMA\nAPELAÇÃO", e não "TURMAAPELAÇÃO").
    """
    texto = str(cjsg_parse_manager([_pagina(sample)]).loc[linha, "inteiro_teor"])

    assert texto.startswith(comeco)
    assert texto.endswith(fim)
    assert len(texto) == tamanho
    assert "<" not in texto
    assert "\xa0" not in texto


def test_termos_destacados_ficam_separados():
    """O portal marca "dano" e "moral" com ``<mark>``; o espaço entre e em volta deles fica.

    Antes, a ``ementa`` saía "RESTITUIÇÃO SIMPLES.DANOMORALNÃO CONFIGURADO".
    """
    df = cjsg_parse_manager([load_sample("tjrr", "cjsg/step_02_search.html")])

    assert "VENDA CASADA. RESTITUIÇÃO SIMPLES. DANO MORAL NÃO CONFIGURADO. RECURSO" in str(df.loc[0, "ementa"])
    assert "houve dano moral. Pleiteia a anulação" in str(df.loc[0, "inteiro_teor"])
    assert "configuram dano moral indenizável" in str(df.loc[1, "ementa"])


def test_acordao_fora_de_segredo_sem_texto_avisa():
    """Sem a ``div`` oculta num acórdão fora de segredo de justiça, o portal mudou a página: aviso."""
    soup = BeautifulSoup(load_sample("tjrr", "cjsg/step_02_search.html"), "html.parser")
    oculta = soup.select_one('div.ui-accordion-content div[style^="display:none"]')
    assert oculta is not None
    oculta.decompose()

    with pytest.warns(UserWarning, match=r"1 acórdão\(s\) fora de segredo de justiça sem inteiro_teor"):
        df = cjsg_parse_manager([str(soup)])
    assert df["inteiro_teor"].notna().sum() == 8
