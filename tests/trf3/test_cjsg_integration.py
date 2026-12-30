"""Live integration tests for TRF3 ``cjsg`` (busca de jurisprudência).

Marked ``integration`` and skipped by default. The portal sits behind the
Akamai bot manager: from datacenter or CI IPs it answers 403 ``Access Denied``
and the scraper raises ``BotChallengeBlockedError``; the ``anti_bot`` marker
turns that block into xfail (environmental failure, not a regression).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.trf3.cjsg_download import cjsg_n_results
from juscraper.courts.trf3.client import TRF3Scraper
from tests._baixar_um import baixar_um
from tests._filtros_ao_vivo import total_da_pagina_1
from tests._helpers import assert_no_mojibake, requer_tls_navegador

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot, requer_tls_navegador]

_DATAS: dict[str, Any] = {"data_julgamento_inicio": "2026-01-01", "data_julgamento_fim": "2026-06-30"}
SEMESTRE: dict[str, Any] = {**_DATAS, "turmas_recursais": False}


def test_cjsg_acordaos_duas_paginas() -> None:
    df = jus.scraper("trf3", sleep_time=1.0).cjsg("medicamento", paginas=range(1, 3), **SEMESTRE)
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 100
    assert df["processo"].is_unique
    assert (df["base"] == "acordaos").all()
    assert df["ementa"].notna().all()
    assert df["data_julgamento"].between(pd.Timestamp("2026-01-01").date(), pd.Timestamp("2026-06-30").date()).all()
    assert_no_mojibake(" ".join(df["ementa"]), contexto="ementas TRF3 cjsg (integração)")


@pytest.mark.parametrize("base", ["acordaos", "monocraticas"])
def test_cjsg_das_duas_instancias(base: str) -> None:
    """A primeira página do TRF3 e, depois dela, a das Turmas Recursais: as quatro bases do portal, nos dois casos."""
    df = jus.scraper("trf3", sleep_time=1.0).cjsg(
        "medicamento", paginas=1, base=base, segundo_grau=True, turmas_recursais=True, **_DATAS
    )
    assert df["instancia"].tolist() == ["segundo_grau"] * 50 + ["turma_recursal"] * 50
    assert df["base"].nunique() == 2
    assert df["ementa"].notna().all()
    assert df["relator"].notna().any()


def test_cjsg_filtro_relator_restringe() -> None:
    df = jus.scraper("trf3", sleep_time=1.0).cjsg("medicamento", relator="ANDRE NABARRETE", paginas=1, **SEMESTRE)
    assert len(df) > 0
    nomes = df["relator"].fillna("") + " " + df["relator_acordao"].fillna("")
    assert nomes.str.contains("NABARRETE").all()


def test_cjsg_filtro_orgao_primeira_secao() -> None:
    """The column value ``QUINTA TURMA - 1A. SEÇÃO`` selects the dropdown option.

    The search sends that option's pair, label ``5ª Turma`` and indexed name
    ``QUINTA TURMA - 1A``, so it also brings the recent documents labelled
    ``5ª Turma``, which the indexed name alone never finds.
    """
    df = jus.scraper("trf3", sleep_time=1.0).cjsg("medicamento", orgao_julgador="QUINTA TURMA - 1A. SEÇÃO", paginas=1)
    assert len(df) > 0
    assert df["orgao_julgador"].isin({"5ª Turma", "QUINTA TURMA - 1A. SEÇÃO"}).all()
    assert (df["orgao_julgador"] == "5ª Turma").any()


def test_cjsg_filtros_so_de_acordaos_restringem() -> None:
    """``numero_classe``, ``sistema_interamericano`` and ``legislacao`` reach the server.

    Measured on 2026-11-15: ``numclasse`` 1708075 finds ``Ap - APELAÇÃO CÍVEL
    - 1708075``; Corte IDH case 1 alone finds 7 documents (a search with no
    criterion is refused); the legislation panel's text for the Lei Pelé
    finds 4 documents.
    """
    trf3 = jus.scraper("trf3", sleep_time=1.0)

    df = trf3.cjsg(numero_classe="1708075", paginas=1, turmas_recursais=False)
    assert df["classe"].str.endswith(" - 1708075").any()

    # The case is the only criterion: had the server ignored it, the search would be refused.
    total = cjsg_n_results(trf3.cjsg_download(sistema_interamericano=1, paginas=1, turmas_recursais=False)[0])
    assert total is not None
    assert 0 < total < 1000
    # By name, the case resolves to the same option ID through the tab's dropdown.
    pelo_nome = trf3.cjsg_download(sistema_interamericano="fazenda brasil verde", paginas=1, turmas_recursais=False)
    assert cjsg_n_results(pelo_nome[0]) == total

    df = trf3.cjsg(legislacao="LEI PELÉ FED LEI 9615 1998", paginas=1, turmas_recursais=False)
    assert len(df) > 0
    assert (df["ementa"].fillna("") + df["inteiro_teor"].fillna("")).str.contains("9615").any()


# Filtros conferidos na auditoria de 17/12/2026 (#1127): o total da busca com o filtro cai em relação ao da
# mesma busca sem ele, e a página 1 com o filtro (50 documentos por página) só traz o valor na coluna. A busca
# sem filtro é "medicamento" em março de 2025, que tem o processo de ``numero_processo`` (julgado em
# 31/03/2025): 79 documentos em 18/12/2026.

MARCO_2025: dict[str, Any] = {
    "data_julgamento_inicio": "2025-03-01", "data_julgamento_fim": "2025-03-31", "paginas": 1, "tamanho_pagina": 50,
    "turmas_recursais": False,
}


@pytest.fixture(scope="module")
def trf3() -> TRF3Scraper:
    return jus.scraper("trf3", sleep_time=1.0)


@pytest.fixture(scope="module")
def total_marco_2025(trf3: TRF3Scraper) -> int:
    brutos = trf3.cjsg_download("medicamento", **MARCO_2025)
    return total_da_pagina_1(cjsg_n_results, brutos)


def test_cjsg_filtro_classe(trf3: TRF3Scraper, total_marco_2025: int) -> None:
    """Na auditoria, 85 de 201; em 18/12/2026, 41 de 79, e as 41 linhas da página com a classe."""
    classe = "ApCiv - APELAÇÃO CÍVEL"
    com = trf3.cjsg_download("medicamento", classe=classe, **MARCO_2025)
    assert 0 < total_da_pagina_1(cjsg_n_results, com) < total_marco_2025
    assert set(trf3.cjsg_parse(com)["classe"]) == {classe}


def test_cjsg_filtro_ementa(trf3: TRF3Scraper, total_marco_2025: int) -> None:
    """Na auditoria, 65 de 201; em 18/12/2026, 27 de 79, e as 27 ementas da página com "forneciment"."""
    com = trf3.cjsg_download("medicamento", ementa="fornecimento", **MARCO_2025)
    assert 0 < total_da_pagina_1(cjsg_n_results, com) < total_marco_2025
    ementas = trf3.cjsg_parse(com)["ementa"]
    assert len(ementas) > 0
    assert ementas.str.contains("forneciment", case=False, na=False).all()


def test_cjsg_filtro_numero_processo(trf3: TRF3Scraper, total_marco_2025: int) -> None:
    """Na auditoria, 1 de 201. O processo tem dois acórdãos (24/05/2024 e 31/03/2025); março de 2025 traz um."""
    processo = "5007975-05.2023.4.03.6000"
    com = trf3.cjsg_download("medicamento", numero_processo=processo, **MARCO_2025)
    assert total_da_pagina_1(cjsg_n_results, com) == 1 < total_marco_2025
    assert set(trf3.cjsg_parse(com)["processo"]) == {processo}


def test_cjsg_filtro_indexacao(trf3: TRF3Scraper) -> None:
    """Só pelo total: a lista resumida não traz a indexação do documento.

    Sem data, "medicamento" tinha 10.136 documentos na auditoria (10.138 em 18/12/2026) e, com a indexação
    "SAÚDE", 1 nas duas datas. A busca é sem data, como na auditoria. Um documento só, para um tema tão largo,
    sugere que o campo casa a indexação inteira, e não uma palavra dela: o teste prova que o campo chega ao portal
    e restringe a busca, não o que ele casa.
    """
    sem = trf3.cjsg_download("medicamento", paginas=1, turmas_recursais=False)
    com = trf3.cjsg_download("medicamento", indexacao="SAÚDE", paginas=1, turmas_recursais=False)
    assert 0 < total_da_pagina_1(cjsg_n_results, com) < total_da_pagina_1(cjsg_n_results, sem)


@pytest.mark.parametrize(("ano", "extensao"), [(1995, ".pdf"), (2006, ".pdf"), (2012, ".html"), (2026, ".html")])
def test_baixar_acordaos_de_cada_acervo(trf3: TRF3Scraper, tmp_path: Path, ano: int, extensao: str) -> None:
    """Um ano de cada acervo (Ita, Sita, Gedpro e PJe): as duas primeiras linhas da busca, com o documento."""
    datas = {"data_julgamento_inicio": f"{ano}-05-02", "data_julgamento_fim": f"{ano}-05-31"}
    df = trf3.cjsg(paginas=1, turmas_recursais=False, **datas).head(2)
    caminho = baixar_um(
        trf3.baixar_acordaos, tmp_path, processo=df["processo"].iloc[0], data_publicacao=df["data_publicacao"].iloc[0]
    )
    baixados = trf3.baixar_acordaos(df, diretorio=tmp_path)
    assert baixados["caminho_acordao"].iloc[0] == caminho
    assert baixados["motivo_falha"].isna().all()
    assert baixados["caminho_acordao"].str.endswith(extensao).all()
