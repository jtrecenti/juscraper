"""Testes granulares do parser do cjsg do TJPE sobre samples reais."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from bs4 import BeautifulSoup

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjpe.parse import cjsg_parse
from tests._helpers import load_sample

# Uma página de acórdãos e as duas de monocráticas, capturadas ao vivo.
SAMPLES = (
    "cjsg/simples_resultado.html",
    "cjsg/monocraticas_resultado.html",
    "cjsg/monocraticas_pagina_02.xml",
)


def _rotulos_por_bloco(html: str) -> list[set[str]]:
    soup = BeautifulSoup(html, "html.parser")
    return [
        {label.get_text(strip=True) for label in tabela.find_all("label")}
        for tabela in soup.find_all("table", class_="tableDocumento")
    ]


def test_monocratica_sem_ementa_com_data_de_publicacao_e_decisao():
    """Monocrática sai com ementa ausente, ``data_publicacao`` e o texto em ``decisao``.

    O bloco das monocráticas não tem ``Ementa`` e traz ``Data da Publicação`` e
    ``Decisão``; o dos acórdãos traz ``Ementa``, ``Data da Publicação/Fonte`` e
    ``Acórdão``. A mistura dos dois (parse de páginas dos dois tipos) mantém o
    texto de cada um, com o do outro ausente.
    """
    paginas = [load_sample("tjpe", sample) for sample in SAMPLES]
    blocos = [rotulos for pagina in paginas for rotulos in _rotulos_por_bloco(pagina)]

    df = cjsg_parse(paginas)

    assert len(df) == len(blocos) == 15
    assert df["data_publicacao"].map(lambda d: isinstance(d, date)).all()
    for (_, linha), rotulos in zip(df.iterrows(), blocos, strict=True):
        if "Decisão" in rotulos:
            assert pd.isna(linha["ementa"])
            assert pd.isna(linha["acordao"])
            assert isinstance(linha["decisao"], str)
            assert linha["decisao"]
        else:
            assert "Ementa" in rotulos
            assert isinstance(linha["ementa"], str)
            assert linha["ementa"]
            assert isinstance(linha["acordao"], str)
            assert pd.isna(linha["decisao"])
    assert df["decisao"].notna().sum() == 10


def test_so_monocraticas_tem_colunas_na_ordem_dos_acordaos():
    """Só com monocráticas, ``ementa`` existe e as colunas seguem a ordem dos acórdãos.

    ``decisao``, que só as monocráticas têm, fica onde ``acordao`` fica nos
    acórdãos: depois de ``ementa`` e antes de ``meio_tramitacao``.
    """
    df = cjsg_parse([load_sample("tjpe", "cjsg/monocraticas_resultado.html")])

    assert df["ementa"].map(pd.isna).all()
    assert list(df.columns) == [
        "processo", "classe", "assunto", "relator", "data_publicacao",
        "ementa", "decisao", "meio_tramitacao", "url_inteiro_teor",
    ]
    assert df.loc[0, "data_publicacao"] == date(2023, 11, 1)
    assert df["decisao"].loc[0].startswith("À unanimidade de votos")


def test_url_do_inteiro_teor_pelo_indice_do_documento():
    """O link "Íntegra do Acórdão" sai do bloco da própria decisão, e não da posição dele na página.

    Antes, os links eram pareados às decisões pela ordem: sem o link da
    primeira, a primeira levava o da segunda, e cada uma o da seguinte.
    """
    pagina = load_sample("tjpe", "cjsg/simples_resultado.html")
    links = BeautifulSoup(pagina, "html.parser").find_all("a", id=lambda i: i and i.endswith(":inteiroTeor"))
    urls = ["https://www.tjpe.jus.br" + str(link["href"]) for link in links]
    assert len(urls) == 5
    sem_o_primeiro = pagina.replace(str(links[0]["href"]).replace("&", "&amp;"), "#", 1)
    assert sem_o_primeiro != pagina

    df = cjsg_parse([sem_o_primeiro])

    assert df["url_inteiro_teor"].isna().tolist() == [True, False, False, False, False]
    assert list(df["url_inteiro_teor"].iloc[1:]) == urls[1:]


@pytest.mark.parametrize(
    ("amostra", "coluna", "n_com_traco"),
    [
        ("cjsg/janela_monocraticas.html", "assunto", 1),
        ("cjsg/janela_resultado.html", "assunto", 1),
        ("cjsg/eletronico_pagina_02.xml", "relator", 3),
        ("cjsg/data_julgamento_resultado.html", "ementa", 1),
    ],
)
def test_traco_do_portal_e_campo_ausente(amostra, coluna, n_com_traco):
    """O "-" que o portal escreve no campo sem valor sai ``None``, como a célula em branco.

    Antes, saía o texto ``"-"`` nas colunas de texto, e só as de data o
    liam como ausente (``NaT``).
    """
    pagina = load_sample("tjpe", amostra)
    df = cjsg_parse([pagina])

    assert df[coluna].isna().sum() == n_com_traco
    assert not df.isin(["-"]).any().any()


def test_monocratica_eletronica_sem_data_no_portal():
    """O portal não publica data nas monocráticas eletrônicas: ``data_publicacao`` vem "-" e sai ``NaT``.

    É do portal (P8): o bloco também não traz ``Data de Julgamento``. Os
    acórdãos eletrônicos trazem a célula de ``Data da Publicação/Fonte`` em
    branco. As monocráticas físicas trazem a data.
    """
    pagina = load_sample("tjpe", "cjsg/um_documento_resultado.html")
    rotulo = BeautifulSoup(pagina, "html.parser").find("label", string=lambda t: t and "Data da Publica" in t)
    linha_do_rotulo = rotulo.find_parent("tr") if rotulo else None
    linha_do_valor = linha_do_rotulo.find_next_sibling("tr") if linha_do_rotulo else None
    assert linha_do_valor is not None
    assert linha_do_valor.get_text(strip=True) == "-"

    df = cjsg_parse([pagina], tipo_decisao="monocraticas")

    assert df["data_publicacao"].isna().all()
    assert "data_julgamento" not in df.columns
    assert cjsg_parse([load_sample("tjpe", "cjsg/eletronico_resultado.html")])["data_publicacao"].isna().all()
    assert cjsg_parse([load_sample("tjpe", "cjsg/janela_monocraticas.html")])["data_publicacao"].notna().all()


def test_bloco_fora_da_tabela_de_resultados_levanta():
    """O formulário de busca, que traz o rótulo ``Processo``, não vira uma linha: levanta ``PaginaInesperadaError``.

    Antes, o ``cjsg_parse`` sobre o formulário devolvia uma decisão com os
    campos do formulário.
    """
    with pytest.raises(PaginaInesperadaError, match="fora da tabela de resultados"):
        cjsg_parse([load_sample("tjpe", "cjsg/step_01_consulta.html")])
