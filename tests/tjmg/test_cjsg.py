"""Integration tests for the TJMG jurisprudence scraper."""
import importlib.util
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import juscraper as jus
from tests._baixar_um import baixar_um
from tests._filtros_ao_vivo import total_da_retomada

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("txtcaptcha") is None,
    reason=(
        "TJMG hits a numeric image captcha solved via txtcaptcha "
        '(extra opcional `[captcha]`; instale com `uv pip install -e ".[captcha]"`).'
    ),
)


@pytest.mark.integration
def test_cjsg_busca_simples():
    tjmg = jus.scraper("tjmg")
    df = tjmg.cjsg(
        pesquisa="dano moral presumido",
        paginas=1,
        data_julgamento_inicio="2025-01-01",
        data_julgamento_fim="2025-03-31",
    )
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    for col in ("processo", "relator", "tipo_ato", "ementa", "data_julgamento"):
        assert col in df.columns


@pytest.mark.integration
def test_cjsg_paginacao():
    tjmg = jus.scraper("tjmg")
    df1 = tjmg.cjsg(
        pesquisa="dano moral presumido",
        paginas=1,
        data_julgamento_inicio="2025-01-01",
        data_julgamento_fim="2025-03-31",
    )
    df2 = tjmg.cjsg(
        pesquisa="dano moral presumido",
        paginas=range(1, 3),
        data_julgamento_inicio="2025-01-01",
        data_julgamento_fim="2025-03-31",
    )
    assert len(df2) > len(df1)
    extra = set(df2["processo"]) - set(df1["processo"])
    assert extra


@pytest.mark.integration
def test_cjsg_download_parse_separados():
    tjmg = jus.scraper("tjmg")
    raw = tjmg.cjsg_download(
        pesquisa="dano moral presumido",
        paginas=1,
        data_julgamento_inicio="2025-01-01",
        data_julgamento_fim="2025-03-31",
    )
    assert isinstance(raw, list)
    assert raw
    assert "caixa_processo" in raw[0]
    df = tjmg.cjsg_parse(raw)
    assert not df.empty
    assert df["ementa"].str.len().max() > 0


@pytest.mark.integration
def test_cjsg_segue_a_busca_categorizada():
    """Com acórdãos de repetitivos no resultado, o portal responde com a busca categorizada."""
    df = jus.scraper("tjmg").cjsg(
        pesquisa="usucapiao",
        paginas=1,
        data_julgamento_inicio="2025-01-01",
        data_julgamento_fim="2025-12-31",
    )
    assert len(df) > 10  # a página 1 de cada lista: repetitivos e demais acórdãos
    assert df["processo"].is_unique


@pytest.mark.integration
def test_cjsg_download_sem_filtro_de_data_levanta_muitos_resultados():
    """Em 26/11/2026, "muitos resultados"; em 15/11/2026, ``ORA-20000``.

    O erro do banco fica coberto offline (``test_cjsg_busca_sem_lista_contract.py``).
    """
    with pytest.raises(ValueError, match="muitos resultados"):
        jus.scraper("tjmg").cjsg_download(pesquisa="dano moral", paginas=1)


# "dano moral" de 01 a 15/03/2024: 2.226 acórdãos (18/12/2026). Os filtros de seleção vão nas
# listas do formulário (``listaRelator`` etc.); as caixas soltas eram ignoradas, com os mesmos 2.226.
_QUINZENA: dict[str, Any] = {"paginas": 1, "data_julgamento_inicio": "2024-03-01", "data_julgamento_fim": "2024-03-15"}


@pytest.fixture(scope="module")
def total_da_quinzena(tmp_path_factory: pytest.TempPathFactory) -> int:
    pasta = tmp_path_factory.mktemp("tjmg") / "sem_filtro"
    return total_da_retomada(jus.scraper("tjmg").cjsg_download(pesquisa="dano moral", retomada=pasta, **_QUINZENA))


@pytest.mark.integration
def test_cjsg_filtro_pesquisar_por(tmp_path, total_da_quinzena):
    """Buscar no inteiro teor do acórdão traz mais resultados que só na ementa (2.226 para 4.346, 17/12/2026).

    O termo pode estar só no inteiro teor, que a tabela não traz: a conferência é só pelo total. A busca
    categorizada divide o total entre listas, e a soma delas vem da pasta de ``retomada``.
    """
    no_acordao = jus.scraper("tjmg").cjsg_download(
        pesquisa="dano moral", pesquisar_por="acordao", retomada=tmp_path / "acordao", **_QUINZENA,
    )
    assert total_da_retomada(no_acordao) > total_da_quinzena > 0


@pytest.mark.integration
def test_cjsg_filtro_relator(tmp_path, total_da_quinzena):
    """O nome como na coluna ``relator``: 33 de 2.226, 10 de 10 linhas dele (18/12/2026)."""
    tjmg = jus.scraper("tjmg")
    pasta = tjmg.cjsg_download(
        pesquisa="dano moral", relator="Des.(a) Newton Teixeira Carvalho", retomada=tmp_path / "r", **_QUINZENA,
    )
    assert 0 < total_da_retomada(pasta) < total_da_quinzena
    assert set(tjmg.cjsg_parse(pasta)["relator"]) == {"Des.(a) Newton Teixeira Carvalho"}


@pytest.mark.integration
def test_cjsg_filtro_classe(tmp_path, total_da_quinzena):
    """A classe sai na coluna ``tipo_ato``: 1.939 de 2.226, 10 de 10 "Apelação Cível" (18/12/2026)."""
    tjmg = jus.scraper("tjmg")
    pasta = tjmg.cjsg_download(pesquisa="dano moral", classe="Apelação Cível", retomada=tmp_path / "c", **_QUINZENA)
    assert 0 < total_da_retomada(pasta) < total_da_quinzena
    assert set(tjmg.cjsg_parse(pasta)["tipo_ato"]) == {"Apelação Cível"}


@pytest.mark.integration
def test_cjsg_filtro_orgao_julgador(tmp_path, total_da_quinzena):
    """Os órgãos somam: 24 na 1ª Câmara Cível, 41 com a 2ª (18/12/2026). A tabela não traz o órgão."""
    tjmg = jus.scraper("tjmg")
    uma = tjmg.cjsg_download(
        pesquisa="dano moral", orgao_julgador="1ª CÂMARA CÍVEL", retomada=tmp_path / "um", **_QUINZENA,
    )
    duas = tjmg.cjsg_download(
        pesquisa="dano moral", orgao_julgador=["1ª CÂMARA CÍVEL", "2ª CÂMARA CÍVEL"], retomada=tmp_path / "dois",
        **_QUINZENA,
    )
    assert 0 < total_da_retomada(uma) < total_da_retomada(duas) < total_da_quinzena


@pytest.mark.integration
def test_cjsg_filtro_assunto(tmp_path, total_da_quinzena):
    """O caminho do assunto no formulário: 11 de 2.226 (18/12/2026). A tabela não traz o assunto."""
    pasta = jus.scraper("tjmg").cjsg_download(
        pesquisa="dano moral",
        assunto="ADMINISTRATIVO E OUTRAS MATÉRIAS DE PÚBLICO > Responsabilidade da Administração > "
        "Indenização por Dano Moral",
        retomada=tmp_path / "a",
        **_QUINZENA,
    )
    assert 0 < total_da_retomada(pasta) < total_da_quinzena


@pytest.mark.integration
def test_cjsg_relator_sem_palavras():
    """O relator basta ao formulário sem as palavras: 114 acórdãos na quinzena, todos dele (18/12/2026)."""
    df = jus.scraper("tjmg").cjsg(pesquisa="", relator="Newton Teixeira Carvalho", **_QUINZENA)
    assert len(df) > 0
    assert set(df["relator"]) == {"Des.(a) Newton Teixeira Carvalho"}


@pytest.mark.integration
def test_baixar_acordaos_da_busca(tmp_path):
    """O inteiro teor das duas primeiras linhas chega inteiro: do ``%PDF-`` ao ``%%EOF``."""
    tjmg = jus.scraper("tjmg")
    df = tjmg.cjsg(pesquisa="dano moral", **_QUINZENA).head(2)
    baixados = tjmg.baixar_acordaos(df, diretorio=tmp_path)
    assert baixados["motivo_falha"].isna().all()
    for caminho in baixados["caminho_acordao"]:
        pdf = Path(caminho).read_bytes()
        assert pdf.startswith(b"%PDF-")
        assert b"%%EOF" in pdf[-1024:]


@pytest.mark.integration
def test_baixar_acordao_separa_os_do_mesmo_recurso(tmp_path):
    """O recurso 1.0024.09.755692-2/001 tem dois acórdãos, que só o último número do ``id_acordao`` separa."""
    tjmg = jus.scraper("tjmg")
    um, outro = (
        Path(baixar_um(tjmg.baixar_acordaos, tmp_path, id_acordao=f"9-1-24-755692-1-{n}")).read_bytes() for n in (0, 1)
    )
    assert um != outro


@pytest.mark.integration
def test_cjsg_termo_com_acento_acha_o_mesmo_que_sem_acento(tmp_path):
    """O portal ignora o acento, desde que o receba em ISO-8859-1; em UTF-8, a busca voltava vazia."""
    setembro = {"data_julgamento_inicio": "01/09/2024", "data_julgamento_fim": "30/09/2024"}
    tjmg = jus.scraper("tjmg")

    com, sem = (
        total_da_retomada(tjmg.cjsg_download(pesquisa=termo, paginas=1, retomada=tmp_path / termo, **setembro))
        for termo in ("usucapião", "usucapiao")
    )

    assert com == sem > 100


@pytest.mark.integration
@pytest.mark.parametrize(
    ("numero", "minimo"),
    [("0214365-85.2013.8.13.0518", 1), ("0002215-93.2017.8.13.0331", 3)],
)
def test_cjsg_numero_processo(numero, minimo):
    """A página do acórdão, quando ele é um só, e a lista, quando são vários; o processo pode ganhar outros."""
    df = jus.scraper("tjmg").cjsg("", numero_processo=numero)

    assert len(df) >= minimo
    assert set(df["processo"]) == {numero}
    assert df["id_acordao"].is_unique
