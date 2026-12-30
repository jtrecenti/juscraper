"""Live integration tests for STF (need network; Playwright only if the WAF challenges)."""
import pytest

import juscraper as jus
from juscraper.courts.stf._tipos import ABAS
from juscraper.courts.stf.schemas import CLASSES
from tests._baixar_um import baixar_um

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def stf():
    return jus.scraper("stf")


_FACETA_DE_CLASSE = "processo_classe_processual_unificada_classe_sigla"


@pytest.fixture(scope="module")
def contagem(stf):
    """Em 26/12/2026, "pejotização" tinha 441 acórdãos e 3.491 monocráticas."""
    return stf.contar_decisoes("pejotização")


def test_contar_decisoes_ao_vivo(contagem):
    """Os dois tipos vêm no mesmo pedido, com mais monocráticas do que acórdãos."""
    assert list(contagem) == ["acordaos", "decisoes", "sumulas", "informativos"]
    assert 0 < contagem["acordaos"] < contagem["decisoes"]


@pytest.fixture(scope="module")
def facetas_no_inteiro_teor(stf):
    """As facetas das monocráticas; a de ``base`` conta também os acórdãos."""
    facetas = stf.listar_facetas("pejotização", base="decisoes", buscar_em="inteiro_teor")
    return facetas.set_index(["faceta", "valor"])["n"]


def test_contar_com_a_classe_ao_vivo(stf, facetas_no_inteiro_teor):
    """``RCL`` conta as ``Rcl``: a contagem é a que a faceta de classe dá para a sigla, na busca sem o filtro."""
    contagem = stf.contar_decisoes("pejotização", classe="RCL", buscar_em="inteiro_teor")

    assert contagem["decisoes"] == facetas_no_inteiro_teor[_FACETA_DE_CLASSE, "Rcl"] > 0


@pytest.mark.parametrize("base", ["decisoes", "acordaos"])
def test_siglas_das_classes_ao_vivo(stf, base):
    """Sigla nova no portal, que o schema recusaria: recapture ``collection/classes.json`` e a inclua."""
    df = stf.listar_facetas(base=base)
    assert set(df.loc[df["faceta"] == _FACETA_DE_CLASSE, "valor"]) <= {opcao.valor for opcao in CLASSES.opcoes}


def test_listar_decisoes_ao_vivo(stf):
    df = stf.listar_decisoes("pejotização", base="decisoes", classe="Rcl", paginas=1, tamanho_pagina=5)
    assert len(df) == 5
    assert set(df["base"]) == {"decisoes"}
    assert set(df["classe"]) == {"Rcl"}
    assert df["decisao_texto"].notna().all()


def test_filtro_buscar_em_ao_vivo(stf, contagem, facetas_no_inteiro_teor):
    """O inteiro teor soma o campo à busca: a contagem dos acórdãos sobe (18 para 107 em 17/12/2026).

    A página 1 confere o padrão da listagem: acórdãos, com o texto.
    """
    df = stf.listar_decisoes(
        "pejotização", buscar_em="inteiro_teor", paginas=1, tamanho_pagina=5,
        data_julgamento_inicio="01/01/2020", data_julgamento_fim="31/12/2024",
    )

    assert facetas_no_inteiro_teor["base", "acordaos"] > contagem["acordaos"]
    assert len(df) == 5
    assert set(df["base"]) == {"acordaos"}
    assert df["inteiro_teor"].str.contains("EXTRATO DE ATA", na=False).all()


def test_sem_o_inteiro_teor_ao_vivo(stf):
    """``incluir_inteiro_teor=False`` tira só a coluna do texto."""
    busca = {"paginas": 1, "tamanho_pagina": 2, "data_julgamento_inicio": "01/01/2024",
             "data_julgamento_fim": "31/01/2024"}
    com_texto = stf.listar_decisoes(**busca)
    sem_texto = stf.listar_decisoes(incluir_inteiro_teor=False, **busca)

    assert com_texto["inteiro_teor"].str.len().gt(1000).all()
    assert set(com_texto.columns) - set(sem_texto.columns) == {"inteiro_teor"}


def test_baixar_acordaos_ao_vivo(stf, tmp_path):
    """Um acórdão antigo, sem o texto na busca: o PDF vem com o cookie das peças."""
    pytest.importorskip("playwright")
    df = stf.listar_decisoes(classe="HC", data_julgamento_fim="31/12/1950", paginas=1, tamanho_pagina=1)

    baixados = stf.baixar_acordaos(df, tmp_path)

    assert len(baixados) == 1
    assert baixados["motivo_falha"].isna().all()
    # O PDF já gravado volta sem pedido.
    assert stf.baixar_acordaos(df, tmp_path)["caminho_acordao"].tolist() == baixados["caminho_acordao"].tolist()


def test_listar_e_baixar_pecas_ao_vivo(stf, tmp_path):
    """A ADI 3220 pela classe e número e a ADPF 623 pelo incidente: a lista e um PDF de cada."""
    pytest.importorskip("playwright")
    pecas = stf.listar_pecas(["ADI 3220", "5774620"])

    assert list(pecas["processo"].unique()) == ["ADI 3220", "ADPF 623"]
    assert set(pecas["situacao"]) == {"disponivel", "excluida", "indisponivel"}

    escolhidas = pecas[pecas["situacao"] == "disponivel"].groupby("processo").head(1)
    baixadas = stf.baixar_pecas(escolhidas, tmp_path)

    assert len(baixadas) == 2
    assert baixadas["motivo_falha"].isna().all()
    # O PDF já gravado volta sem pedido.
    assert baixar_um(
        stf.baixar_pecas, tmp_path, url_peca=baixadas["url_peca"].iloc[0]
    ) == baixadas["caminho_peca"].iloc[0]


def test_listar_informativos_ao_vivo(stf):
    """Em 27/12/2026, a planilha tinha 11.674 julgados, do nº 1 ao nº 1.241."""
    df = stf.listar_informativos()

    assert len(df) >= 11_674
    assert df["informativo"].min() == 1
    assert df["informativo"].max() >= 1_241
    assert df["data_julgamento"].isna().sum() <= 5


@pytest.mark.parametrize(("serie", "indicador", "ano", "total"), [
    ("movimento", "distribuidos", 2007, 112_938),
    ("classes", "protocolados", 2007, 108_038),
    ("controle_concentrado", "decisoes_finais", 2020, 732),
])
def test_listar_estatisticas_ao_vivo(stf, serie, indicador, ano, total):
    """Os números de anos encerrados, lidos nos arquivos em 27/12/2026; o STF pode corrigi-los."""
    df = stf.listar_estatisticas(serie)
    assert df.loc[(df["indicador"] == indicador) & (df["ano"] == ano), "n"].sum() == pytest.approx(total, rel=0.02)


def test_listar_noticias_ao_vivo(stf):
    """O julgamento da ADI 3510 (células-tronco) acabou em 29/05/2008; o termo é procurado na semana inteira."""
    df = stf.listar_noticias("ADI 3510", data_publicacao_inicio="26/05/2008", data_publicacao_fim="30/05/2008")

    assert len(df) >= 3
    assert df["texto"].str.contains("3510").any()
    assert df["data_publicacao"].astype(str).between("2008-05-26", "2008-05-30").all()


def test_consultar_processos_ao_vivo(stf):
    """A ADI 4, encerrada: as cinco abas batem com o sample, e o incidente que não existe sai numa linha."""
    with pytest.warns(UserWarning, match="nao_encontrado"):
        tabelas = stf.consultar_processos(["ADI 4", "999999999"], abas=list(ABAS))

    assert {nome: len(tabela) for nome, tabela in tabelas.items()} == {
        "processos": 2, "partes": 3, "andamentos": 34, "decisoes": 2, "deslocamentos": 13,
    }
    assert tabelas["processos"]["id_cnj"].iloc[0] == "0004038-46.1988.0.01.0000"
    assert tabelas["andamentos"]["data"].notna().all()


def test_audiencias_ao_vivo(stf, tmp_path):
    """As 51 audiências numeradas até 27/12/2026 seguem na lista, sem buraco, e um documento se baixa."""
    audiencias = stf.listar_audiencias()

    assert set(range(1, 52)) <= set(audiencias["numero"].dropna())
    assert audiencias[["data_inicio", "data_fim"]].notna().all(axis=None)
    da_primeira = audiencias[audiencias["numero"] == 1]
    caminho = baixar_um(stf.baixar_documentos_audiencias, tmp_path, url_documento=da_primeira["url_documento"].iloc[0])
    baixado = stf.baixar_documentos_audiencias(da_primeira, tmp_path)
    assert baixado["motivo_falha"].isna().all()
    assert baixado["caminho_documento"].iloc[0] == caminho
