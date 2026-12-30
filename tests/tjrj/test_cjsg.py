"""Integration tests for the TJRJ jurisprudence scraper.

A página 1 de ``"dano moral"`` (2025) pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download`` são buscadas uma vez por módulo, nas fixtures; a página 1 crua
é também a busca sem filtro contra a qual os testes de filtro contam.
"""
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjrj.client import TJRJScraper
from juscraper.courts.tjrj.download import _RESPOSTA
from tests._baixar_um import baixar_um
from tests._filtros_ao_vivo import total_da_pagina_1
from tests.tjrj._acordao_contract import ACORDAO

BUSCA_2025: dict[str, Any] = {
    "pesquisa": "dano moral", "competencia": "1", "ano_inicio": 2025, "ano_fim": 2025, "turmas_recursais": False,
}


@pytest.fixture(scope="module")
def tjrj() -> TJRJScraper:
    return jus.scraper("tjrj")


@pytest.fixture(scope="module")
def pagina_1(tjrj: TJRJScraper) -> pd.DataFrame:
    return tjrj.cjsg(
        "dano moral", competencia=1, ano_inicio=2025, ano_fim=2025, turmas_recursais=False, paginas=1
    )


@pytest.fixture(scope="module")
def brutos_1_e_2(tjrj: TJRJScraper) -> list:
    brutos = tjrj.cjsg_download(**BUSCA_2025, paginas=range(1, 3))
    assert isinstance(brutos, list)
    return brutos


@pytest.fixture(scope="module")
def brutos_das_duas_instancias(tjrj: TJRJScraper) -> list:
    """A página 1 de cada instância, com um formulário só para as duas buscas."""
    brutos = tjrj.cjsg_download("dano moral", competencia=1, ano_inicio=2025, ano_fim=2025, paginas=1)
    assert isinstance(brutos, list)
    return brutos


@pytest.fixture(scope="module")
def brutos_so_acordaos(tjrj: TJRJScraper) -> list:
    brutos = tjrj.cjsg_download(**BUSCA_2025, tipo_monocratica=False, paginas=1)
    assert isinstance(brutos, list)
    return brutos


@pytest.mark.integration
def test_cjsg_busca_simples(pagina_1):
    df = pagina_1
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    for col in ("processo", "classe", "orgao_julgador", "relator", "ementa"):
        assert col in df.columns


@pytest.mark.integration
def test_cjsg_paginacao(tjrj: TJRJScraper, pagina_1, brutos_1_e_2):
    df1 = pagina_1
    df2 = tjrj.cjsg_parse(brutos_1_e_2)
    assert len(df2) > len(df1)
    assert set(df1["cod_documento"]) != set(df2["cod_documento"])


@pytest.mark.integration
def test_cjsg_download_parse_separados(tjrj: TJRJScraper, brutos_1_e_2):
    raw = brutos_1_e_2
    assert isinstance(raw, list)
    assert raw
    assert "DocumentosConsulta" in raw[0]
    df = tjrj.cjsg_parse(raw)
    assert not df.empty
    assert df["ementa"].str.len().max() > 0


@pytest.mark.integration
def test_cjsg_filtro_magistrado_codigo(tjrj: TJRJScraper):
    """Dois magistrados separados por ";", como o formulário: só eles na página 1 (com vírgula, HTTP 500)."""
    brutos = tjrj.cjsg_download(**BUSCA_2025, magistrado_codigo="13772;16602", paginas=1)
    df = tjrj.cjsg_parse(brutos)
    assert not df.empty
    relatores = df["relator"].str.upper()
    assert relatores.str.contains("ANA MARIA PEREIRA DE OLIVEIRA|ANTONIO MARREIROS", regex=True).all(), set(relatores)
    # Um pelo nome, como na coluna ``relator``, e o outro pelo código: a mesma busca.
    pelo_nome = tjrj.cjsg_download(
        **BUSCA_2025, magistrado_codigo="Des(a). Ana Maria Pereira de Oliveira;16602", paginas=1
    )
    assert total_da_pagina_1(_RESPOSTA, pelo_nome) == total_da_pagina_1(_RESPOSTA, brutos)
    pd.testing.assert_frame_equal(tjrj.cjsg_parse(pelo_nome), df)


# Filtros conferidos na auditoria de 17/12/2026 (#1127). Cada um vai pelo ``cjsg_download``, que dá o total
# (``TotalDocs`` da página 1 crua) e a página 1 no mesmo pedido, contra a página 1 crua da busca sem filtro
# (fixture ``brutos_1_e_2``): em 18/12/2026, 95.065 sem filtro.


@pytest.mark.integration
def test_cjsg_instancias(tjrj: TJRJScraper, brutos_1_e_2: list, brutos_das_duas_instancias: list):
    """A 2ª instância e depois a Turma Recursal (1.985 em 18/12/2026), cada uma com os órgãos dela na página 1."""
    da_segunda, da_turma = brutos_das_duas_instancias
    assert total_da_pagina_1(_RESPOSTA, [da_segunda]) == total_da_pagina_1(_RESPOSTA, brutos_1_e_2)
    assert 0 < total_da_pagina_1(_RESPOSTA, [da_turma]) < total_da_pagina_1(_RESPOSTA, brutos_1_e_2)
    df = tjrj.cjsg_parse(brutos_das_duas_instancias)
    de_turma = df["orgao_julgador"].str.contains("TURMA RECURSAL", na=False)
    assert df["instancia"].tolist() == de_turma.map({False: "segundo_grau", True: "turma_recursal"}).tolist()
    assert set(df["instancia"]) == {"segundo_grau", "turma_recursal"}


@pytest.mark.integration
def test_cjsg_so_a_turma_recursal(tjrj: TJRJScraper, brutos_das_duas_instancias: list):
    com = tjrj.cjsg_download(
        "dano moral", competencia=1, ano_inicio=2025, ano_fim=2025, segundo_grau=False, paginas=1
    )
    assert total_da_pagina_1(_RESPOSTA, com) == total_da_pagina_1(_RESPOSTA, brutos_das_duas_instancias[1:])


@pytest.mark.integration
def test_cjsg_filtro_origem(tjrj: TJRJScraper, brutos_1_e_2: list):
    """Origem ``"2"``, o antigo 1º Tribunal de Alçada Cível, que as duas instâncias deixam de fora."""
    com = tjrj.cjsg_download("dano moral", ano_inicio=1995, ano_fim=1995, origem="2", paginas=1)
    assert 0 < total_da_pagina_1(_RESPOSTA, com) != total_da_pagina_1(_RESPOSTA, brutos_1_e_2)
    assert tjrj.cjsg_parse(com)["instancia"].isna().all()


@pytest.mark.integration
def test_cjsg_filtro_competencia(tjrj: TJRJScraper, brutos_1_e_2: list):
    """Competência ``"2"``, criminal: 3.665 em 18/12/2026, todos de câmaras criminais na página 1."""
    com = tjrj.cjsg_download(**BUSCA_2025 | {"competencia": "2"}, paginas=1)
    assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos_1_e_2)
    orgaos = tjrj.cjsg_parse(com)["orgao_julgador"]
    assert len(orgaos) > 0
    assert orgaos.str.upper().str.contains("CÂMARA CRIMINAL", na=False).all(), set(orgaos)


@pytest.mark.integration
def test_cjsg_filtro_tipo_acordao(tjrj: TJRJScraper):
    """Sem os acórdãos, a busca criminal cai de 3.665 para 2 (18/12/2026), e a página 1 encolhe junto.

    A coluna ``tipo_documento`` não confere este filtro. Na busca cível, a página 1 sem ele já vem só com
    monocráticas; e os poucos documentos que sobram sem os acórdãos vêm rotulados "Acórdão" (os 2 da busca
    criminal; em 2024, o 5371347 na página 1 da cível). A base é então a criminal, de acórdãos, e a conferência
    é que a página traz tantas linhas quanto o total que sobra: a página que ignorasse o filtro viria cheia.
    """
    sem = tjrj.cjsg_download(**BUSCA_2025 | {"competencia": "2"}, paginas=1)
    com = tjrj.cjsg_download(**BUSCA_2025 | {"competencia": "2"}, tipo_acordao=False, paginas=1)
    total_com = total_da_pagina_1(_RESPOSTA, com)
    assert 0 < total_com < total_da_pagina_1(_RESPOSTA, sem)
    assert len(tjrj.cjsg_parse(com)) == min(total_com, len(tjrj.cjsg_parse(sem)))


@pytest.mark.integration
def test_cjsg_filtro_tipo_monocratica(tjrj: TJRJScraper, brutos_1_e_2: list, brutos_so_acordaos: list):
    """Sem as monocráticas ficam só os acórdãos: 87.872 em 18/12/2026; a página sem o filtro é de monocráticas."""
    com = brutos_so_acordaos
    assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos_1_e_2)
    # A linha mostra a primeira decisão do processo, que pode ser uma monocrática; a que casou está em ``decisoes``.
    for decisoes in tjrj.cjsg_parse(com)["decisoes"]:
        assert "Acórdão" in {decisao["tipo_documento"] for decisao in decisoes}


@pytest.mark.integration
def test_cjsg_busca_inteira_traz_todos_os_processos(tjrj: TJRJScraper):
    """A coleta soma o ``TotalDocs`` do portal, sem repetir processo: 58 em 7 páginas, em 25/12/2026.

    O total dividido por 10 dá 6 páginas, que trazem 49 processos.
    """
    brutos = tjrj.cjsg_download(
        "enfiteuse laudêmio", competencia=1, ano_inicio=2023, ano_fim=2024, tipo_monocratica=False
    )
    total = total_da_pagina_1(_RESPOSTA, brutos)
    assert len(brutos) > total / 10
    df = tjrj.cjsg_parse(brutos)
    assert df["cod_documento"].is_unique
    assert len(df) == total


@pytest.mark.integration
def test_cjsg_sem_ano_nem_competencia_traz_todos(tjrj: TJRJScraper):
    """Sem filtro, uma busca por competência de cada instância, em todos os anos, com poucos processos em cada."""
    brutos = tjrj.cjsg_download("interceptação telefônica usucapião")
    assert isinstance(brutos, list)
    assert [pagina["Competencia"] for pagina in brutos] == ["Cível", "Criminal", "Cível", "Criminal", "Fazendária"]
    df = tjrj.cjsg_parse(brutos)
    assert {"Cível", "Criminal"} <= set(df["competencia"])
    assert len(df) == sum(pagina["TotalDocs"] for pagina in brutos)
    assert min(data.year for data in df["data_julgamento"]) <= 2019


@pytest.mark.integration
def test_cjsg_filtro_orgao_codigo(tjrj: TJRJScraper, brutos_1_e_2: list):
    """Órgão 12290, a 17ª Câmara de Direito Privado: 4.260 em 18/12/2026, só ela na página 1."""
    com = tjrj.cjsg_download(**BUSCA_2025, orgao_codigo="12290", paginas=1)
    assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos_1_e_2)
    assert set(tjrj.cjsg_parse(com)["orgao_julgador"]) == {
        "DECIMA SETIMA CAMARA DE DIREITO PRIVADO (ANTIGA 26ª CÂMARA CÍVEL)"
    }


@pytest.mark.integration
def test_cjsg_orgao_pelo_nome_nas_duas_instancias(tjrj: TJRJScraper):
    """O nome que só o formulário da Turma Recursal tem dá o mesmo que o código 681, também na 2ª instância (zero)."""
    busca = BUSCA_2025 | {"turmas_recursais": True}
    pelo_codigo = tjrj.cjsg_download(**busca, orgao_codigo="681", paginas=1)
    pelo_nome = tjrj.cjsg_download(**busca, orgao_codigo="Capital 1a. Turma Recursal dos Jui Esp Civeis", paginas=1)
    assert isinstance(pelo_nome, list)
    assert isinstance(pelo_codigo, list)
    assert [pagina["TotalDocs"] for pagina in pelo_nome] == [pagina["TotalDocs"] for pagina in pelo_codigo]
    df = tjrj.cjsg_parse(pelo_nome)
    assert set(df["orgao_julgador"]) == {"CAPITAL 1a. TURMA RECURSAL DOS JUI ESP CIVEIS"}
    pd.testing.assert_frame_equal(df, tjrj.cjsg_parse(pelo_codigo))


@pytest.mark.integration
@pytest.mark.parametrize(
    ("busca", "codigo", "nome"),
    [
        ({"competencia": "2"}, "449", "Primeira Câmara Criminal"),
        (
            {"competencia": "3", "segundo_grau": False, "turmas_recursais": True},
            "6739", "Capital 1 Turma Recursal dos Jui Esp Fazenda Pub.",
        ),
    ],
)
def test_cjsg_orgao_de_outra_competencia_pelo_nome(tjrj: TJRJScraper, busca: dict[str, Any], codigo: str, nome: str):
    """O órgão que o formulário só mostra com a competência escolhida dá o mesmo pelo nome e pelo código."""
    pelo_codigo = tjrj.cjsg_download(**BUSCA_2025 | busca, orgao_codigo=codigo, paginas=1)
    pelo_nome = tjrj.cjsg_download(**BUSCA_2025 | busca, orgao_codigo=nome, paginas=1)
    assert total_da_pagina_1(_RESPOSTA, pelo_nome) == total_da_pagina_1(_RESPOSTA, pelo_codigo) > 0
    df = tjrj.cjsg_parse(pelo_nome)
    assert df["orgao_julgador"].nunique() == 1
    pd.testing.assert_frame_equal(df, tjrj.cjsg_parse(pelo_codigo))


@pytest.mark.integration
def test_cjsg_codigo_que_nao_existe_avisa(tjrj: TJRJScraper):
    """O portal devolve zero, sem erro, para o código que não existe (26/12/2026)."""
    with pytest.warns(UserWarning, match="orgao_codigo 999999 não está no combo"):
        assert tjrj.cjsg(**BUSCA_2025, orgao_codigo="999999", paginas=1).empty


@pytest.mark.integration
@pytest.mark.parametrize("busca", ["brutos_so_acordaos", "brutos_1_e_2", "brutos_das_duas_instancias"])
def test_baixar_acordaos(tjrj: TJRJScraper, tmp_path, request, busca):
    """O PDF da primeira decisão (acórdão, monocrática e voto) chega inteiro: do ``%PDF-`` ao ``%%EOF``."""
    # A última linha é da última busca: a Turma Recursal, nas duas instâncias.
    df = tjrj.cjsg_parse(request.getfixturevalue(busca))
    resultado = tjrj.baixar_acordaos(df[df["arq_ged"].notna()].tail(1), diretorio=tmp_path)
    assert list(resultado["motivo_falha"]) == [None]
    pdf = Path(resultado["caminho_acordao"].iloc[0]).read_bytes()
    assert pdf.startswith(b"%PDF-")
    assert b"%%EOF" in pdf[-1024:]


@pytest.mark.integration
def test_baixar_acordao(tjrj: TJRJScraper, tmp_path):
    """A chave de um acórdão de 2024 segue valendo sem refazer a busca."""
    caminho = baixar_um(tjrj.baixar_acordaos, tmp_path, arq_ged=ACORDAO)
    assert Path(caminho).read_bytes().startswith(b"%PDF-")
