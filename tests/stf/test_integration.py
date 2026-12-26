"""Live integration tests for STF (need network; Playwright only if the WAF challenges)."""
import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.stf.schemas import CLASSES

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def stf():
    return jus.scraper("stf")


_FACETA_DE_CLASSE = "processo_classe_processual_unificada_classe_sigla"


def test_contar_decisoes_ao_vivo(stf):
    """``RCL`` conta as ``Rcl``: o total é o que a faceta de classe, que ignora o filtro, dá para a sigla."""
    df = stf.contar_decisoes("pejotização", classe="RCL")
    assert df.iloc[0]["faceta"] == "total"
    assert df.iloc[0]["n"] == df.loc[(df["faceta"] == _FACETA_DE_CLASSE) & (df["valor"] == "Rcl"), "n"].item() > 0


@pytest.mark.parametrize("base", ["decisoes", "acordaos"])
def test_siglas_das_classes_ao_vivo(stf, base):
    """Sigla nova no portal, que o schema recusaria: recapture ``collection/classes.json`` e a inclua."""
    df = stf.contar_decisoes(base=base)
    assert set(df.loc[df["faceta"] == _FACETA_DE_CLASSE, "valor"]) <= {opcao.valor for opcao in CLASSES.opcoes}


def test_listar_decisoes_ao_vivo(stf):
    df = stf.listar_decisoes("pejotização", classe="Rcl", paginas=1, tamanho_pagina=5)
    assert len(df) == 5
    assert set(df["classe"]) == {"Rcl"}
    assert df["decisao_texto"].notna().all()


def _total(contagem: pd.DataFrame) -> int:
    """O ``n`` da linha ``faceta="total"`` do ``contar_decisoes``."""
    return int(contagem.loc[contagem["faceta"] == "total", "n"].iloc[0])


@pytest.fixture(scope="module")
def contagem_acordaos(stf):
    """Contagem dos acórdãos de "pejotização": 18 na auditoria de 17/12/2026 (#1127), contra 625 decisões."""
    return stf.contar_decisoes("pejotização", base="acordaos")


def test_filtro_base_ao_vivo(contagem_acordaos):
    """A faceta ``base`` conta as duas bases sem o filtro; o total é o dos acórdãos, menor que o das decisões.

    A página 1 da base é conferida em :func:`test_filtro_buscar_em_ao_vivo`.
    """
    base = contagem_acordaos[contagem_acordaos["faceta"] == "base"].set_index("valor")["n"]

    assert 0 < _total(contagem_acordaos) == base["acordaos"] < base["decisoes"]


def test_filtro_buscar_em_ao_vivo(stf, contagem_acordaos):
    """O inteiro teor soma o campo à busca: o total sobe (18 para 107 em 17/12/2026).

    A conferência é só pelo total; a página 1 confere a ``base`` e o texto, que vem por padrão.
    """
    n = _total(stf.contar_decisoes("pejotização", base="acordaos", buscar_em="inteiro_teor"))
    df = stf.listar_decisoes(
        "pejotização", base="acordaos", buscar_em="inteiro_teor", paginas=1, tamanho_pagina=5,
        data_julgamento_inicio="01/01/2020", data_julgamento_fim="31/12/2024",
    )

    assert n > _total(contagem_acordaos)
    assert len(df) == 5
    assert set(df["base"]) == {"acordaos"}
    assert df["inteiro_teor"].str.contains("EXTRATO DE ATA", na=False).all()


def test_sem_o_inteiro_teor_ao_vivo(stf):
    """``incluir_inteiro_teor=False`` tira só a coluna do texto."""
    busca = {"base": "acordaos", "paginas": 1, "tamanho_pagina": 2, "data_julgamento_inicio": "01/01/2024",
             "data_julgamento_fim": "31/01/2024"}
    com_texto = stf.listar_decisoes(**busca)
    sem_texto = stf.listar_decisoes(incluir_inteiro_teor=False, **busca)

    assert com_texto["inteiro_teor"].str.len().gt(1000).all()
    assert set(com_texto.columns) - set(sem_texto.columns) == {"inteiro_teor"}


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
    assert stf.baixar_peca(baixadas["url_peca"].iloc[0], tmp_path) == baixadas["caminho_peca"].iloc[0]
