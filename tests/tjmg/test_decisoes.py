"""Testes ao vivo das buscas do TJMG fora dos acórdãos: ``cjsg(base=...)``, ``cjpg`` e os arquivos delas."""
import importlib.util
from pathlib import Path

import pytest

import juscraper as jus
from juscraper.courts.tjmg.client import TJMGScraper
from juscraper.courts.tjmg.decisoes_parse import total_da_lista
from tests._baixar_um import baixar_um
from tests._filtros_ao_vivo import total_da_pagina_1

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        importlib.util.find_spec("txtcaptcha") is None, reason="o captcha do TJMG pede o extra [captcha]"
    ),
]

_JUNHO = {"data_publicacao_inicio": "2023-06-01", "data_publicacao_fim": "2023-06-05"}
_SENTENCAS_2016 = {"data_publicacao_inicio": "2016-03-01", "data_publicacao_fim": "2016-03-31"}
_SENTENCAS_2023 = {"data_publicacao_inicio": "2023-03-01", "data_publicacao_fim": "2023-06-30"}


@pytest.fixture(scope="module")
def tjmg() -> TJMGScraper:
    """Um raspador só: o captcha validado serve às buscas seguintes."""
    return jus.scraper("tjmg")


@pytest.mark.parametrize("base", ["monocraticas", "vice_presidencia"])
def test_cjsg_base_com_o_texto_na_lista(tjmg, base):
    df = tjmg.cjsg("município", 1, base=base, data_publicacao_inicio="2023-06-01", data_publicacao_fim="2023-06-30")
    assert len(df) == 50
    assert set(df["base"]) == {base}
    assert df["inteiro_teor"].str.len().min() > 200
    assert df["data_publicacao"].map(str).between("2023-06-01", "2023-06-30").all()


@pytest.mark.parametrize("base", ["turmas_recursais", "turmas_recursais_pje"])
def test_cjsg_turmas_e_o_arquivo_da_decisao(tjmg, base, tmp_path):
    """No PJe, parte dos arquivos é só a ementa, um HTML de menos de 1 KB."""
    datas = (
        {"data_publicacao_inicio": "2024-03-04", "data_publicacao_fim": "2024-03-04"}
        if base == "turmas_recursais_pje"
        else {"data_publicacao_inicio": "2023-03-01", "data_publicacao_fim": "2023-06-30"}
    )
    df = tjmg.cjsg("dano moral", 1, base=base, **datas)
    assert set(df["base"]) == {base}
    assert df["id_acordao"].is_unique

    baixados = tjmg.baixar_acordaos(df.head(1), diretorio=tmp_path)
    assert baixados["motivo_falha"].isna().all()
    assert Path(baixados["caminho_acordao"].iloc[0]).stat().st_size > 100


def test_cjsg_filtro_modo_busca(tjmg):
    """A frase exata traz menos que as palavras soltas."""
    todas, frase = (
        total_da_pagina_1(
            total_da_lista,
            tjmg.cjsg_download("servidor público município", 1, base="monocraticas", modo_busca=modo, **_JUNHO),
        )
        for modo in ("todas", "frase")
    )
    assert todas > frase


def test_cjsg_filtro_comarca(tjmg):
    """A comarca sai nos quatro últimos dígitos do CNJ: 0024 é Belo Horizonte, com 232 em 2022 (25/12/2026)."""
    datas = {"data_publicacao_inicio": "2022-01-01", "data_publicacao_fim": "2022-12-31"}
    sem = total_da_pagina_1(total_da_lista, tjmg.cjsg_download("dano moral", 1, base="turmas_recursais", **datas))
    brutos = tjmg.cjsg_download("dano moral", 1, base="turmas_recursais", comarca="Belo Horizonte", **datas)
    assert 0 < total_da_pagina_1(total_da_lista, brutos) < sem
    assert tjmg.cjsg_parse(brutos)["processo"].str.endswith(".0024").all()


def test_cjpg_filtro_modo_busca(tjmg):
    todas, frase = (
        total_da_pagina_1(total_da_lista, tjmg.cjpg_download("dano moral", 1, modo_busca=modo, **_SENTENCAS_2016))
        for modo in ("todas", "frase")
    )
    assert todas > frase > 0


def test_cjpg_filtros_comarca_e_orgao_julgador(tjmg):
    """O órgão restringe a comarca, e a comarca, a busca; o CNJ de Uberlândia termina em 0702."""
    datas = {"data_publicacao_inicio": "2016-01-01", "data_publicacao_fim": "2016-12-31"}
    comarca = tjmg.cjpg_download("dano moral", 1, comarca="Uberlândia", **datas)
    orgao = tjmg.cjpg_download("dano moral", 1, comarca="Uberlândia", orgao_julgador="1ª VARA CÍVEL", **datas)
    tudo = tjmg.cjpg_download("dano moral", 1, **datas)
    totais = [total_da_pagina_1(total_da_lista, brutos) for brutos in (orgao, comarca, tudo)]
    assert 0 < totais[0] < totais[1] < totais[2]
    assert tjmg.cjpg_parse(comarca)["processo"].str.endswith(".0702").all()


def test_cjpg_filtro_relator_e_o_arquivo_da_sentenca(tjmg, tmp_path):
    """O juiz como na coluna ``relator``; de março a junho de 2023, 17 sentenças de todos (25/12/2026)."""
    juiz = "AFONSO CARLOS PEREIRA DA SILVA"
    df = tjmg.cjpg("dano moral", relator=juiz, **_SENTENCAS_2023)
    assert 0 < len(df) < len(tjmg.cjpg("dano moral", **_SENTENCAS_2023))
    assert set(df["relator"]) == {juiz}

    baixados = tjmg.baixar_sentencas(df.head(1), diretorio=tmp_path)
    assert baixados["motivo_falha"].isna().all()
    caminho = Path(baixados["caminho_sentenca"].iloc[0])
    assert caminho.stat().st_size > 1000
    assert baixar_um(tjmg.baixar_sentencas, tmp_path, id_sentenca=df["id_sentenca"].iloc[0]) == str(caminho)
