"""A separação do "Classe/Assunto" do cjsg do eSAJ pela lista de classes do portal (#1466)."""
from __future__ import annotations

import warnings

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts._esaj.classes import com_classe_e_assunto, separar_classe_e_assunto
from tests._helpers import caminho_do_sample, ler_html, trocar_todas, valores_das_linhas


@pytest.mark.parametrize(
    ("texto", "classe", "assunto"),
    [
        ("Apelação Cível / Condomínio", "Apelação Cível", "Condomínio"),
        ("Apelação Cível / Obrigação de Fazer / Não Fazer", "Apelação Cível", "Obrigação de Fazer / Não Fazer"),
        ("Recurso Inominado Cível / Rescisão / Resolução", "Recurso Inominado Cível", "Rescisão / Resolução"),
        # As duas seguintes, do cjsg do TJSP em 26/12/2026, na busca pela classe.
        ("Apelação / Remessa Necessária / Remoção", "Apelação / Remessa Necessária", "Remoção"),
        (
            "Apelação / Remessa Necessária / Gratificação Incorporada / Quintos e Décimos / VPNI",
            "Apelação / Remessa Necessária",
            "Gratificação Incorporada / Quintos e Décimos / VPNI",
        ),
        ("Apelação / Remessa Necessária", "Apelação / Remessa Necessária", None),
        ("Apelação Cível", "Apelação Cível", None),
        # Classe fora da lista: só a barra única separa.
        ("Classe Nova / Condomínio", "Classe Nova", "Condomínio"),
        ("Classe Nova / Esbulho / Turbação / Ameaça", None, None),
        ("Classe Nova", None, None),
        # "Arresto" e "Arresto / Hipoteca Legal" são classes.
        ("Arresto / Hipoteca Legal / Condomínio", None, None),
    ],
)
def test_separa_onde_a_classe_da_lista_termina(texto, classe, assunto):
    assert separar_classe_e_assunto(texto) == (classe, assunto)


@pytest.mark.parametrize("tribunal", ["tjac", "tjsp"])
def test_o_que_nao_se_separa_fica_vazio_com_um_aviso_so(tribunal, tmp_path):
    """Duas páginas, um aviso, com a contagem da tabela inteira; ``classe_assunto`` fica como veio."""
    original = jus.scraper(tribunal).cjsg_parse(caminho_do_sample(tribunal, "cjsg/results_normal_page_01.html"))
    classe = original["classe"].iloc[0]
    n = int((original["classe"] == classe).sum())
    alterada = trocar_todas(ler_html(tribunal, "cjsg/results_normal_page_01.html", encoding="latin1"),
                            classe, "Classe Nova / Outra")
    for numero in (1, 2):
        (tmp_path / f"cjsg_0000{numero}.html").write_bytes(alterada.encode("latin1"))

    with pytest.warns(UserWarning, match=f"{2 * n} de {2 * len(original)} linha") as avisos:
        tabela = jus.scraper(tribunal).cjsg_parse(tmp_path)

    assert len(avisos) == 1
    sem_separar = tabela[tabela["classe"].isna()]
    assert len(sem_separar) == 2 * n
    assert sem_separar["assunto"].isna().all()
    assert sem_separar["classe_assunto"].str.startswith("Classe Nova / Outra / ").all()


def test_sem_aviso_quando_tudo_se_separa():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        tabela = jus.scraper("tjac").cjsg_parse(caminho_do_sample("tjac", "cjsg/results_normal_page_01.html"))
    assert tabela["classe"].notna().all()


def test_separa_tambem_a_pagina_antiga_da_retomada():
    """A pasta de ``retomada`` guarda a tabela lida; a página da 0.7.0 vem sem ``classe`` e ``assunto``."""
    textos = ["Apelação Cível / Obrigação de Fazer / Não Fazer", None]
    antiga = pd.DataFrame({"processo": ["1", "2"], "classe_assunto": textos, "relator": ["A", "B"]})
    esperada = [["Apelação Cível", "Obrigação de Fazer / Não Fazer"], [None, None]]

    tabela = com_classe_e_assunto(antiga)

    assert list(tabela.columns) == ["processo", "classe_assunto", "classe", "assunto", "relator"]
    assert valores_das_linhas(tabela, ["classe", "assunto"]) == esperada
    assert "classe" not in antiga


def test_a_classe_de_rotulo_proprio_nao_e_trocada():
    """A linha com rótulo ``Classe:`` mantém a classe dele; ``assunto`` sai do texto ``Classe/Assunto:`` (#12)."""
    tabela = pd.DataFrame({
        "classe": ["Apelação", "Habeas Corpus"],
        "classe_assunto": ["Apelação Cível / Condomínio", None],
    })
    separada = com_classe_e_assunto(tabela)

    assert list(separada.columns) == ["classe", "classe_assunto", "assunto"]
    assert valores_das_linhas(separada, ["classe", "assunto"]) == [["Apelação", "Condomínio"], ["Habeas Corpus", None]]
