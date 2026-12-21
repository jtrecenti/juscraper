"""Offline contract tests for TJES cjsg."""
import datetime
import json

import pytest
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.parse_utils import normalizar_texto
from tests._helpers import load_sample

BASE = "https://sistemas.tjes.jus.br/consulta-jurisprudencia/api/search"


def _clausula(campo: str, nome: str) -> str:
    """O filtro na ``q``: o nome com e sem espaço nas pontas, fora da nota de relevância."""
    return f'{campo}:("{nome}" OR "{nome} " OR " {nome}" OR " {nome} ")^=0'


def _params(
    pesquisa: str,
    pagina: int,
    *,
    core: str = "pje2g",
    tamanho_pagina: int = 20,
    busca_exata: bool = False,
    data_inicio: str | None = None,
    data_fim: str | None = None,
    relator: str | None = None,
    orgao_julgador: str | None = None,
    classe: str | None = None,
    jurisdicao: str | None = None,
    comarca: str | None = None,
    assunto: str | None = None,
    ordenacao: str | None = None,
) -> dict:
    # Ver ``tjes.download._q``.
    filtros = {
        "magistrado": relator,
        "orgao_julgador": orgao_julgador,
        "classe_judicial": classe,
        "lista_assunto": assunto,
        "jurisdicao": jurisdicao,
        "comarca": comarca,
    }
    clausulas = [_clausula(campo, v) for campo, v in filtros.items() if v]
    if not pesquisa:
        q = " AND ".join(clausulas) or "*"
    else:
        termo = f'"{pesquisa}"' if busca_exata else pesquisa
        if clausulas or data_inicio or data_fim:
            termo = f"({termo})"
        q = " AND ".join([termo, *clausulas])
    params = {
        "core": core,
        "q": q,
        "page": str(pagina),
        "per_page": str(tamanho_pagina),
    }
    if data_inicio:
        params["dataIni"] = data_inicio
    if data_fim:
        params["dataFim"] = data_fim
    if ordenacao:
        params["sort"] = ordenacao
    return params


def _add_page(pesquisa: str, pagina: int, sample_path: str, **kwargs) -> None:
    responses.add(
        responses.GET,
        BASE,
        body=load_sample("tjes", sample_path),
        status=200,
        content_type="application/json",
        match=[query_param_matcher(_params(pesquisa, pagina, **kwargs))],
    )


def test_cjsg_rejects_pje1g_core(mocker):
    """Public cjsg rejects first-instance core, before the network; use cjpg instead."""
    scraper = jus.scraper("tjes")
    pedido = mocker.patch.object(scraper, "_request_with_retry")
    with pytest.raises(ValidationError, match=r"core='pje1g'.*use cjpg\(\)"):
        # Core de 1º grau de propósito.
        scraper.cjsg("direito", core="pje1g", paginas=1)
    pedido.assert_not_called()


@responses.activate
def test_cjsg_core_legado_preenche_colunas_canonicas(mocker):
    """No core ``legado``, processo, relator, ementa e datas vêm dos campos próprios do core."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_legado_page_01.json", core="legado")

    df = jus.scraper("tjes").cjsg("dano moral", paginas=1, core="legado")

    assert len(df) == 20
    for coluna in ("processo", "ementa", "relator", "orgao_julgador", "data_julgamento", "data_publicacao", "acordao"):
        assert df[coluna].notna().all(), coluna
    primeira = df.iloc[0]
    assert primeira["processo"] == "0014394-89.2014.8.08.0012"
    assert primeira["processo_antigo"] is None
    # A fonte junta o número antigo ao CNJ: "024.08.040308-2 | 0040308-32.2008.8.08.0024".
    com_antigo = df[df["processo"] == "0040308-32.2008.8.08.0024"].iloc[0]
    assert com_antigo["processo_antigo"] == "024.08.040308-2"
    assert primeira["relator"] == "SAMUEL MEIRA BRASIL JUNIOR"
    assert primeira["ementa"].strip().startswith("ACÓRDÃO")
    assert "EMENTA: APELAÇÃO CÍVEL" in primeira["ementa"]
    assert primeira["data_julgamento"] == datetime.date(2017, 4, 18)
    assert primeira["data_publicacao"] == datetime.date(2017, 4, 28)


@responses.activate
def test_cjsg_core_turma_recursal_legado_preenche_colunas_canonicas(mocker):
    """No core ``turma_recursal_legado``, processo, relator, classe, ementa e data vêm dos campos do core."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_turma_recursal_legado_page_01.json", core="turma_recursal_legado")

    df = jus.scraper("tjes").cjsg("dano moral", paginas=1, core="turma_recursal_legado")

    assert len(df) == 20
    for coluna in ("processo", "ementa", "relator", "orgao_julgador", "classe", "data_julgamento"):
        assert df[coluna].notna().all(), coluna
    primeira = df.iloc[0]
    # A fonte manda só os dígitos, sem os zeros à esquerda ("145275020158080545").
    assert primeira["processo"] == "0014527-50.2015.8.08.0545"
    assert primeira["relator"] == "PAULA CHEIM JORGE"
    assert primeira["classe"] == "Recurso Inominado"
    assert "ACÓRDÃO" in primeira["ementa"]
    assert primeira["data_julgamento"] == datetime.date(2017, 2, 16)


@responses.activate
def test_cjsg_core_pje2g_mono_traz_o_inteiro_teor(mocker):
    """As decisões monocráticas vêm em ``inteiro_teor``, sem ementa nem acórdão (#1111)."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_pje2g_mono_page_01.json", core="pje2g_mono")
    documentos = json.loads(load_sample("tjes", "cjsg/results_pje2g_mono_page_01.json"))["docs"]

    df = jus.scraper("tjes").cjsg("dano moral", paginas=1, core="pje2g_mono")

    assert len(df) == 20
    assert df["inteiro_teor"].tolist() == [normalizar_texto(doc["inteiro_teor"]) for doc in documentos]
    assert df["inteiro_teor"].notna().all()
    assert df["ementa"].isna().all()
    assert df["acordao"].isna().all()


@responses.activate
def test_cjsg_core_pje2g_traz_inteiro_teor_vazio(mocker):
    """No ``pje2g`` o texto vem em ``ementa`` e ``acordao``; ``inteiro_teor`` existe e fica vazio (#1111)."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json")

    df = jus.scraper("tjes").cjsg("dano moral", paginas=1)

    assert df["inteiro_teor"].isna().all()
    assert df["ementa"].notna().all()


@pytest.mark.parametrize(
    ("core", "sample_path"),
    [
        ("pje2g", "cjsg/results_normal_page_01.json"),
        ("pje2g", "cjsg/no_results.json"),
        ("pje2g_mono", "cjsg/results_pje2g_mono_page_01.json"),
        ("legado", "cjsg/results_legado_page_01.json"),
        ("turma_recursal_legado", "cjsg/results_turma_recursal_legado_page_01.json"),
    ],
)
@responses.activate
def test_cjsg_nao_traz_comarca(mocker, core, sample_path):
    """``comarca`` e ``id_comarca`` são só do ``pje1g`` (``cjpg``); o ``cjsg`` não as ganha vazias (#1111)."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, sample_path, core=core)

    df = jus.scraper("tjes").cjsg("dano moral", paginas=1, core=core)

    assert not {"comarca", "id_comarca"} & set(df.columns)


# As colunas de nome do ``cjsg``, escritas à mão: saem sem espaço nas pontas.
_COLUNAS_DE_NOME = (
    "relator",
    "orgao_julgador",
    "classe",
    "classe_judicial_sigla",
    "assunto",
    "lista_assunto",
    "jurisdicao",
    "competencia",
    "localizacao",
    "cargo_julgador",
)


@pytest.mark.parametrize(
    ("core", "sample_path", "pesquisa", "tamanho_pagina", "filtro", "campo", "valor"),
    [
        # "TERCEIRA CÂMARA CÍVEL " tem o espaço no fim em toda decisão.
        (
            "legado",
            "cjsg/results_legado_orgao_com_espaco.json",
            "dano moral",
            5,
            "orgao_julgador",
            "orgao_julgador",
            "TERCEIRA CÂMARA CÍVEL",
        ),
        # 16 decisões com a classe sem espaço e 12 com um espaço no começo.
        (
            "pje2g",
            "cjsg/results_pje2g_classe_com_espaco.json",
            "",
            30,
            "classe",
            "classe_judicial",
            "INCIDENTE DE SUSPEIÇÃO CÍVEL",
        ),
    ],
    ids=["legado-orgao_julgador", "pje2g-classe"],
)
@responses.activate
def test_cjsg_colunas_de_nome_saem_sem_espaco_nas_pontas(
    mocker, core, sample_path, pesquisa, tamanho_pagina, filtro, campo, valor
):
    """O nome guardado com e sem espaço nas pontas sai numa grafia só, e nenhuma coluna de nome traz o espaço."""
    mocker.patch("time.sleep")
    _add_page(pesquisa, 1, sample_path, core=core, tamanho_pagina=tamanho_pagina, **{filtro: valor})
    documentos = json.loads(load_sample("tjes", sample_path))["docs"]
    # O sample traz o nome com espaço, senão o teste não confere nada.
    assert any(doc[campo] != doc[campo].strip() for doc in documentos)

    df = jus.scraper("tjes").cjsg(pesquisa, paginas=1, core=core, tamanho_pagina=tamanho_pagina, **{filtro: valor})

    assert len(df) == len(documentos)
    assert set(df[filtro]) == {valor}
    for coluna in set(_COLUNAS_DE_NOME) & set(df.columns):
        valores = df[coluna].dropna()
        assert (valores == valores.str.strip()).all(), coluna


@responses.activate
def test_cjsg_lista_assunto_apara_cada_item(mocker):
    """Cada assunto da lista sai aparado antes da junção com "; " (``single_page.json`` traz um com espaço)."""
    mocker.patch("time.sleep")
    _add_page("mandado de seguranca", 1, "cjsg/single_page.json")
    documentos = json.loads(load_sample("tjes", "cjsg/single_page.json"))["docs"]
    listas = [doc.get("lista_assunto") or [] for doc in documentos]
    assert any(item != item.strip() for lista in listas for item in lista)

    df = jus.scraper("tjes").cjsg("mandado de seguranca", paginas=1)

    esperado = ["; ".join(item.strip() for item in lista) if lista else None for lista in listas]
    assert df["lista_assunto"].tolist() == esperado
