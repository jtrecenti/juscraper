"""A coluna ``tipo_decisao`` em todo ``cjsg``, com os mesmos valores em todos os tribunais (#1463).

``docs/varios-tribunais.md`` manda filtrar por ela a tabela do ``jus.cjsg``: o tribunal com outro nome no valor
sumiria do filtro sem aviso. Vazia é o que o portal não diz, e a lista de valores está em ``docs/varios-tribunais.md``.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, get_args

import pandas as pd
import pytest

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts._cjsg import com_tipo_da_decisao
from juscraper.courts._eproc.trf_parse import _TIPO_DA_DECISAO as TIPO_NOS_TRFS
from juscraper.courts.tjdft.parse import cjsg_parse as cjsg_parse_tjdft
from juscraper.courts.tjpi.parse import _tipo_da_decisao as tipo_no_tjpi
from juscraper.courts.tjpi.schemas import TipoTJPI
from juscraper.courts.tjro.parse import _tipo_da_decisao as tipo_no_tjro
from juscraper.courts.tjro.parse import cjsg_parse_manager as cjsg_parse_tjro
from juscraper.courts.tjro.schemas import TIPOS as TIPOS_TJRO
from juscraper.courts.tjsc.schemas import TIPOS_DOCUMENTO
from juscraper.courts.tjsc.schemas import tipo_da_decisao as tipo_no_tjsc
from juscraper.courts.trf2.schemas import InputCJSGTRF2
from juscraper.courts.trf4.schemas import InputCJSGTRF4
from juscraper.courts.tse.parse import _TIPO_DO_ROTULO as TIPO_NO_TSE
from juscraper.courts.tse.schemas import TIPOS_DECISAO
from juscraper.schemas.cjsg import TipoDaDecisao
from tests.schemas._output_columns import resultado_lido, resultados_lidos, tabelas_do_resultado
from tests.schemas._registro import OUTPUT_SCHEMAS, resolve

#: Raspadores com ``cjsg`` e sem a coluna, com o motivo.
SEM_A_COLUNA: dict[str, str] = {
    "stm": "a busca não diz o tipo do documento",
    "tjgo": "a busca não diz o tipo do documento",
}
#: Tribunais em que a coluna sai vazia em toda linha dos samples, com o motivo.
VAZIA_NOS_SAMPLES: dict[str, str] = {
    "tjpb": "a resposta não diz o tipo; quem o põe é o download, pela busca pedida (tests/tjpb/)",
}
RAIZ = Path(__file__).resolve().parents[1]
TIPOS: tuple[str, ...] = get_args(TipoDaDecisao)
ACORDAO, MONOCRATICA, SENTENCA = TIPOS[:3]

SIGLAS = sorted(sigla for sigla, endpoint in OUTPUT_SCHEMAS if endpoint == "cjsg")


@pytest.mark.parametrize("sigla", SIGLAS)
def test_o_schema_declara_a_coluna(sigla):
    campo = resolve(*OUTPUT_SCHEMAS[sigla, "cjsg"]).model_fields.get("tipo_decisao")

    if sigla in SEM_A_COLUNA:
        assert campo is None, f"tire {sigla} de SEM_A_COLUNA"
    else:
        assert campo is not None, f"{sigla}: o Output do cjsg não declara tipo_decisao"
        assert get_args(campo.annotation) == (TipoDaDecisao, type(None))


@pytest.mark.parametrize("sigla", [sigla for sigla in SIGLAS if sigla not in SEM_A_COLUNA])
def test_toda_tabela_traz_a_coluna_com_os_valores_comuns(sigla):
    valores = {
        valor
        for resultado in resultados_lidos(sigla, "cjsg").values()
        for tabela in tabelas_do_resultado(resultado).values()
        for valor in tabela["tipo_decisao"].dropna()
    }

    assert valores <= set(TIPOS)
    assert bool(valores) != (sigla in VAZIA_NOS_SAMPLES)


def test_as_excecoes_sao_de_raspadores_com_cjsg():
    assert {*SEM_A_COLUNA, *VAZIA_NOS_SAMPLES} <= set(SIGLAS)


def test_a_documentacao_explica_cada_valor():
    """A tabela de ``docs/varios-tribunais.md`` tem uma linha por valor, na ordem deles."""
    pagina = (RAIZ / "docs" / "varios-tribunais.md").read_text(encoding="utf-8")
    secao = pagina.split("### Os tipos de decisão")[1].split("\n## ")[0]

    assert re.findall(r"^\| `(\w+)` \|", secao, re.MULTILINE) == list(TIPOS)


@pytest.mark.parametrize(
    ("etiqueta", "esperado"),
    [("Súmula de 2º Grau", "sumula"), ("Tese de Turma de Uniformização de 2º Grau", "tese"), ("Outra", None)],
)
def test_tjpi_le_o_tipo_da_etiqueta_da_linha(etiqueta, esperado):
    assert tipo_no_tjpi(etiqueta) == esperado


@pytest.mark.parametrize(
    ("tipo_de", "rotulos"),
    [
        pytest.param(tipo_no_tjpi, [rotulo for rotulo in get_args(TipoTJPI) if rotulo], id="tjpi"),
        pytest.param(lambda rotulo: tipo_no_tjro({"tipo": rotulo, "grau_jurisdicao": 2}), TIPOS_TJRO, id="tjro"),
        pytest.param(tipo_no_tjsc, TIPOS_DOCUMENTO, id="tjsc"),
        pytest.param(TIPO_NOS_TRFS.get, InputCJSGTRF2.TIPOS_DOCUMENTO, id="trf2"),
        pytest.param(TIPO_NOS_TRFS.get, InputCJSGTRF4.TIPOS_DOCUMENTO, id="trf4"),
        pytest.param(TIPO_NO_TSE.get, TIPOS_DECISAO, id="tse"),
    ],
)
def test_todo_tipo_que_o_filtro_do_portal_aceita_tem_valor(tipo_de, rotulos):
    """Tipo novo na lista do formulário pede um valor na coluna."""
    assert {rotulo: tipo_de(rotulo) for rotulo in rotulos if tipo_de(rotulo) not in TIPOS} == {}


def _tipos_por(tabela: pd.DataFrame, coluna: str) -> dict[object, set[object]]:
    return {
        origem: {None if pd.isna(tipo) else tipo for tipo in tipos}
        for origem, tipos in tabela.groupby(coluna)["tipo_decisao"]
    }


@pytest.mark.parametrize(
    ("sigla", "arquivo", "coluna", "esperado"),
    [
        ("tjes", "results_normal_page_01.json", "instancia", {"segundo_grau": ACORDAO, "turma_recursal": ACORDAO}),
        ("tjro", "results_normal_page_01.json", "tipo", {"EMENTA": "ementa"}),
        ("tjro", "acordaos_sistema_antigo.json", "tipo", {"ACÓRDÃO": ACORDAO}),
        ("tjro", "sentencas.json", "tipo", {"SENTENÇA": SENTENCA}),
        ("tjrn", "decisoes_decisao.json", "tipo_decisao_portal", {"Decisão": MONOCRATICA}),
        ("tjrn", "grau_1.json", "tipo_decisao_portal", {"Sentença": SENTENCA, "Decisão": "decisao_primeiro_grau"}),
        ("tjba", "decisao_saj.json", "tipo_decisao_portal", {"DECISAO_MONOCRATICA": None}),
        ("tjba", "decisao_pje_mono.json", "tipo_decisao_portal", {"DECISAO_MONOCRATICA": MONOCRATICA}),
        ("tjpi", "acordaos.html", "tipo", {"Acórdão de 2º Grau": ACORDAO}),
        ("tjmg", "vice_presidencia.html", "base", {"vice_presidencia": "decisao_presidencia"}),
        ("tjmg", "turmas_recursais_2012.html", "tipo_documento", {"Voto de Sessão": "voto", "Ata de Sessão": "ata"}),
        ("tjmg", "turmas_recursais_pje_page_01.html", "tipo_documento", {"Acórdão": ACORDAO, "Ementa": "ementa"}),
        (
            "tjrs", "results_normal_page_02.json", "tipo_documento",
            {"Acordao": ACORDAO, "Monocratica": MONOCRATICA, "Admissibilidade": "admissibilidade"},
        ),
        (
            "tse", "decisoes_antigas.json", "tipo_decisao_portal",
            {"Acórdão": ACORDAO, "Resolução": "resolucao", "Decisão sem resolução": "decisao_sem_resolucao"},
        ),
    ],
)
def test_cada_rotulo_do_portal_sai_com_o_tipo_dele(sigla, arquivo, coluna, esperado):
    (tabela,) = tabelas_do_resultado(resultado_lido(sigla, "cjsg", arquivo)).values()

    assert _tipos_por(tabela, coluna) == {rotulo: {tipo} for rotulo, tipo in esperado.items()}


@pytest.mark.parametrize(
    ("nome", "esperado"),
    [
        ("Acórdãos do Tribunal de Justiça", ACORDAO),
        ("Decisões Monocráticas das Turmas Recursais", MONOCRATICA),
        ("Sentenças", SENTENCA),
        ("Despachos/Decisões da Vice-Presidência", "decisao_presidencia"),
        ("Despachos/Decisões do Primeiro Grau", "decisao_primeiro_grau"),
        ("Termos de Audiência do Primeiro Grau", "termo_audiencia"),
        ("Outro documento", None),
        (None, None),
    ],
)
def test_tjsc_le_o_tipo_do_nome_do_documento(nome, esperado):
    assert tipo_no_tjsc(nome) == esperado


def test_tjdft_separa_a_decisao_da_presidencia():
    registros: list[dict[str, Any]] = [
        {"base": "acordaos", "subbase": "acordaos-tr"},
        {"base": "decisoes", "subbase": "decisoes-monocraticas"},
        {"base": "decisoes", "subbase": "decisoes-presidencia"},
    ]

    assert [linha["tipo_decisao"] for linha in cjsg_parse_tjdft(registros)] == [
        ACORDAO, MONOCRATICA, "decisao_presidencia",
    ]


@pytest.mark.parametrize(
    ("campos", "esperado"),
    [
        ({"grau_jurisdicao": 2, "ds_orgao_julgador_colegiado": "1ª Câmara Cível"}, MONOCRATICA),
        ({"grau_jurisdicao": 2}, MONOCRATICA),
        ({"grau_jurisdicao": 1, "ds_orgao_julgador": "Porto Velho - 1ª Vara Cível"}, "decisao_primeiro_grau"),
        ({}, None),
    ],
)
def test_tjro_so_chama_de_monocratica_a_decisao_do_2o_grau(campos, esperado):
    resposta = {"hits": {"hits": [{"_source": {"tipo": "DECISÃO", **campos}}]}}

    assert cjsg_parse_tjro([resposta])["tipo_decisao"].tolist() == [esperado]


@pytest.mark.parametrize(
    ("sigla", "tipos"),
    [
        # A página guardada não diz o sistema de origem no TJBA, nem o grau no TJRN.
        ("tjba", {"ACORDAO": ACORDAO, "DECISAO_MONOCRATICA": None}),
        ("tjrn", {"Acórdão": ACORDAO, "Decisão": None, "Sentença": SENTENCA}),
    ],
)
def test_pagina_da_pasta_da_0_7_0_sai_com_os_valores_de_hoje(sigla, tipos, mocker):
    """A pasta guarda tabelas, e as da 0.7.0 têm o rótulo do portal em ``tipo_decisao``."""
    (nova,) = tabelas_do_resultado(resultado_lido(sigla, "cjsg", "results_normal_page_01.json")).values()
    antiga = nova.head(len(tipos)).assign(tipo_decisao=list(tipos)).drop(columns="tipo_decisao_portal")
    guardada = pd.concat([antiga, nova], ignore_index=True)
    mocker.patch("juscraper.courts._cjsg.tabela_da_retomada", return_value=guardada)
    # A coleta que para no meio lê a pasta sem passar pelo ``cjsg_parse``.
    parou = ColetaParcialError("parou", resultado=guardada, falhas=[])
    mocker.patch("juscraper.courts._cjsg.baixar_com_retomada", side_effect=parou)

    lida = jus.scraper(sigla).cjsg_parse("pasta")
    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper(sigla).cjsg("dano moral", retomada="pasta")

    for tabela in (lida, erro.value.resultado):
        assert tabela["tipo_decisao"].tolist() == [*tipos.values(), *nova["tipo_decisao"]]
        assert tabela["tipo_decisao_portal"].tolist() == [*tipos, *nova["tipo_decisao_portal"]]


def test_tabela_so_de_paginas_antigas_ganha_a_coluna_do_rotulo_e_a_nova_fica_como_veio():
    antiga = pd.DataFrame({"tipo_decisao": ["ACORDAO", None]})
    nova = pd.DataFrame({"tipo_decisao": ["acordao"], "tipo_decisao_portal": ["ACORDAO"]})

    lida = com_tipo_da_decisao(antiga, {"ACORDAO": "acordao"})

    assert lida.astype(object).where(lida.notna(), None).to_dict("list") == {
        "tipo_decisao": ["acordao", None], "tipo_decisao_portal": ["ACORDAO", None],
    }
    assert com_tipo_da_decisao(nova, {"ACORDAO": "acordao"}) is nova
