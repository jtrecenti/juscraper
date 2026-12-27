"""Caracterização do parser de resultados TJES, compartilhado por CJSG e CJPG."""

import copy
import datetime
import json

import pytest

from juscraper.common.cnj import CNJ_FORMATADO_RE, clean_cnj
from juscraper.core.base import _texto_ausente_como_none
from juscraper.core.tabelas import limpar_textos
from juscraper.courts.tjes.parse import cjsg_parse
from tests._helpers import load_sample

# Páginas mínimas com as bordas do parser que as respostas reais gravadas não
# reproduzem: campo canônico e campo desconhecido na entrada, listas e escalares
# misturados, data inválida, página sem ``docs``, documento vazio e processo
# repetido. Não é resposta do portal; por isso fica aqui e não em ``samples/``.
PAGINAS_COM_BORDAS = """\
[
  {
    "docs": [
      {
        "nr_processo": "0000001-00.2026.8.08.0000",
        "processo": "campo canônico ignorado na entrada",
        "ementa": "<p>Texto preservado</p>",
        "magistrado": ["Relatora A", "Relator B"],
        "relator": "ignorado",
        "orgao_julgador": "Câmara Cível",
        "classe_judicial": "Apelação",
        "classe_judicial_sigla": "AC",
        "assunto_principal": ["Dano moral"],
        "jurisdicao": null,
        "competencia": [],
        "dt_juntada": "2026-04-17T20:29:22.764Z",
        "id": "doc-1",
        "acordao": false,
        "lista_assunto": ["Consumidor", 42, null],
        "localizacao": "Gabinete",
        "cargo_julgador": ["Desembargador"],
        "cd_assunto_principal": 0,
        "cd_classe_judicial": 198,
        "id_assunto_principal": [1, 2],
        "id_classe_judicial": 198,
        "id_jurisdicao": [],
        "id_localizacao": null,
        "id_cargo_julgador": 3,
        "id_bin": 4,
        "campo_desconhecido": "descartar"
      },
      {
        "nr_processo": "0000002-00.2026.8.08.0000",
        "dt_juntada": "data inválida",
        "lista_assunto": [],
        "localizacao": {"codigo": 7},
        "competencia": ""
      }
    ]
  },
  {},
  {"docs": []},
  {"docs": [{}, {"nr_processo": "0000001-00.2026.8.08.0000", "dt_juntada": null}]}
]
"""


def test_parse_preserva_valores_colunas_ordem_e_entrada():
    paginas = json.loads(PAGINAS_COM_BORDAS)
    original = copy.deepcopy(paginas)

    # O parser devolve o que o pandas da vez produzir; o metodo publico passa a
    # saida por ``_texto_ausente_como_none``, que mantem texto ausente como
    # None tambem no pandas 3. O teste confere o valor que o usuario recebe.
    resultado = _texto_ausente_como_none(cjsg_parse(paginas))

    primeira_linha = {
        "processo": "0000001-00.2026.8.08.0000",
        "ementa": "<p>Texto preservado</p>",
        "relator": "Relatora A; Relator B",
        "orgao_julgador": "Câmara Cível",
        "instancia": "segundo_grau",
        "tipo_decisao": None,
        "classe": "Apelação",
        "classe_judicial_sigla": "AC",
        "assunto": "Dano moral",
        "jurisdicao": None,
        "competencia": None,
        "dt_juntada": datetime.date(2026, 4, 17),
        # ``2026-04-17T20:29:22.764Z``, em UTC.
        "data_hora_juntada": datetime.datetime.fromisoformat("2026-04-17T17:29:22.764"),
        "id": "doc-1",
        "acordao": False,
        "inteiro_teor": None,
        "lista_assunto": "Consumidor; 42; None",
        "localizacao": "Gabinete",
        "cargo_julgador": "Desembargador",
        "cd_assunto_principal": 0.0,
        "cd_classe_judicial": 198.0,
        "id_assunto_principal": "1; 2",
        "id_classe_judicial": 198.0,
        "id_jurisdicao": None,
        "id_localizacao": None,
        "id_cargo_julgador": 3.0,
        "id_bin": 4.0,
    }
    assert resultado.columns.tolist() == list(primeira_linha)
    assert resultado.iloc[0].to_dict() == primeira_linha
    assert resultado.index.tolist() == [0, 1, 2, 3]
    assert resultado["processo"].tolist() == [
        "0000001-00.2026.8.08.0000", "0000002-00.2026.8.08.0000", None, "0000001-00.2026.8.08.0000",
    ]
    assert resultado.loc[1, "localizacao"] == {"codigo": 7}
    assert resultado.loc[1, "competencia"] == ""
    assert resultado["lista_assunto"].loc[1] is None
    assert resultado.loc[1:, ["dt_juntada", "data_hora_juntada"]].isna().all().all()
    assert resultado.loc[2].isna().all()
    assert resultado["dt_juntada"].dtype == object
    assert paginas == original


def _colunas_do_sample(caminho: str) -> list[str]:
    return list(cjsg_parse([json.loads(load_sample("tjes", caminho))]).columns)


@pytest.mark.parametrize("paginas", [[], [{}], [{"docs": []}], [{}, {"docs": []}]])
def test_parse_sem_documentos_traz_as_colunas_do_core_atual(paginas):
    resultado = cjsg_parse(paginas)
    assert resultado.empty
    assert list(resultado.columns) == _colunas_do_sample("cjsg/results_normal_page_01.json")


@pytest.mark.parametrize("core", ["legado", "turma_recursal_legado"])
def test_parse_sem_documentos_traz_as_colunas_do_core_legado(core):
    resultado = cjsg_parse([{"core_used": core, "docs": []}])
    assert resultado.empty
    assert list(resultado.columns) == _colunas_do_sample(f"cjsg/results_{core}_page_01.json")


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(None, None), ([], None), ([""], ""), ([False, 0], "False; 0"), ([[1, 2]], "[1, 2]"), (False, False)],
)
def test_parse_normaliza_listas_sem_descartar_escalares(valor, esperado):
    resultado = cjsg_parse([{"docs": [{"ementa": valor}]}])
    assert resultado.loc[0, "ementa"] == esperado


@pytest.mark.parametrize(
    ("sample", "fora_do_cnj"),
    [
        # Os números antigos dos Juizados (14 dígitos) não são CNJ.
        ("cjsg/results_turma_recursal_legado_page_01.json", {"17320118831275", "34720118913941"}),
        # O dígito verificador já vem errado no texto da própria decisão.
        ("cjsg/results_turma_recursal_numeros_curtos.json", {"9598820148080545"}),
    ],
)
def test_parse_turma_recursal_completa_os_zeros_do_cnj(sample, fora_do_cnj):
    """O portal tira os zeros à esquerda do CNJ; ``processo`` sai formatado, com os mesmos dígitos."""
    pagina = json.loads(load_sample("tjes", sample))
    brutos = [documento["num_processo"] for documento in pagina["docs"]]

    processos = cjsg_parse([pagina])["processo"].tolist()

    for bruto, processo in zip(brutos, processos, strict=True):
        if bruto in fora_do_cnj:
            assert processo == bruto
        else:
            assert CNJ_FORMATADO_RE.fullmatch(processo), processo
            assert clean_cnj(processo) == bruto.zfill(20)


def test_ementa_da_turma_recursal_sai_sem_os_controles_do_word():
    r"""O ``\x0b`` do Word separa linhas, e as marcas de campo (``\x13`` a ``\x15``), que o Excel recusa, saem."""
    pagina = json.loads(load_sample("tjes", "cjsg/results_turma_recursal_legado_page_01.json"))
    bruto = "".join(documento["cont_ementa"] for documento in pagina["docs"])
    assert "VOTO\x0bPEDIDO DE VISTA" in bruto
    assert "Página \x13 PAGE \x144\x15" in bruto

    texto = "".join(limpar_textos(cjsg_parse([pagina]))["ementa"])

    assert "VOTO\nPEDIDO DE VISTA" in texto
    assert "Página  PAGE 4" in texto
    assert not [letra for letra in texto if ord(letra) < 32 and letra not in "\n\t"]


@pytest.mark.parametrize(
    ("num_processo", "esperado"),
    [
        ("145275020158080545", "0014527-50.2015.8.08.0545"),  # 18 dígitos
        ("5006194620128080035", "0500619-46.2012.8.08.0035"),  # 19 dígitos
        ("1020220148080012", "0000102-02.2014.8.08.0012"),  # 16 dígitos
        ("518820148080012", "0000051-88.2014.8.08.0012"),  # 15 dígitos
        ("47820148080024", "0000004-78.2014.8.08.0024"),  # CNJ de 14 dígitos: sequencial 4
        ("00145275020158080545", "0014527-50.2015.8.08.0545"),  # 20 dígitos
        ("17320118831275", "17320118831275"),  # antigo: o dígito confere, mas o J.TR seria 8.83
        ("145275120158080545", "145275120158080545"),  # dígito verificador errado
        ("145274920158260545", "145274920158260545"),  # outro tribunal (8.26), com o dígito certo
        ("1452750201580805450", "1452750201580805450"),  # 19 dígitos que não são CNJ do TJES
        ("001452750201580805450", "001452750201580805450"),  # mais de 20 dígitos
        ("0014527-50.2015.8.08.0545", "0014527-50.2015.8.08.0545"),  # já formatado
        ("14527502015808054²", "14527502015808054²"),  # dígito fora do ASCII
        ("", ""),
        (None, None),
    ],
)
def test_parse_turma_recursal_so_formata_o_cnj_do_tjes(num_processo, esperado):
    """Completar com zeros só vale quando o número completado é do TJES e o dígito confere."""
    pagina = {"core_used": "turma_recursal_legado", "docs": [{"num_processo": num_processo}]}

    assert cjsg_parse([pagina]).loc[0, "processo"] == esperado


@pytest.mark.parametrize(
    "sample", ["cjsg/results_legado_page_01.json", "cjsg/results_legado_orgao_com_espaco.json"]
)
def test_parse_legado_separa_o_cnj_do_numero_antigo(sample):
    """O ``legado`` junta o número antigo ao CNJ com " | "; ``processo`` sai só com o CNJ."""
    pagina = json.loads(load_sample("tjes", sample))
    brutos = [documento["numero_processo_legado"] for documento in pagina["docs"]]
    assert any(" | " in bruto for bruto in brutos)
    assert any(" | " not in bruto for bruto in brutos)

    df = _texto_ausente_como_none(cjsg_parse([pagina]))

    for bruto, processo, antigo in zip(brutos, df["processo"], df["numero_antigo"], strict=True):
        if " | " in bruto:
            assert bruto == f"{antigo} | {processo}"
        else:
            assert (processo, antigo) == (bruto, None)


def test_parse_legado_com_outros_numeros_juntos_ao_cnj():
    """Dois CNJ, ou o CNJ seguido de outro número: o primeiro CNJ é o ``processo``, e o resto vai como veio."""
    pagina = json.loads(load_sample("tjes", "cjsg/results_legado_numeros_juntos.json"))

    df = cjsg_parse([pagina])

    assert list(zip(df["processo"], df["numero_antigo"], strict=True)) == [
        ("1121376-36.1998.8.08.0024", "024.90.015091-3 | 0000277-20.1998.8.08.0347"),
        ("0989398-33.1998.8.08.0024", "024.97.000697-9 | 0000419-24.1998.8.08.0347"),
        ("0012474-06.2013.8.08.0048", "00029810520138080048"),
        ("0001125-74.2016.8.08.0056", "0561600000008"),
        ("0000862-51.2002.8.08.0050", "050.03.000862-2 | 1726/02"),
        ("0000864-21.2002.8.08.0050", "050.03.000864-8 | 1577/02"),
        ("0018278-86.2016.8.08.0035", "0"),
        ("0008914-90.2016.8.08.0035", "2333"),
        ("0010623-08.2016.8.08.0021", "00219707720128080021"),
        ("0012332-70.2015.8.08.0035", "6812"),
    ]


@pytest.mark.parametrize(
    ("numero", "processo", "antigo"),
    [
        ("024.08.040308-2 | 0040308-32.2008.8.08.0024", "0040308-32.2008.8.08.0024", "024.08.040308-2"),
        ("0040308-32.2008.8.08.0024", "0040308-32.2008.8.08.0024", None),
        (" 024.08.040308-2|0040308-32.2008.8.08.0024 ", "0040308-32.2008.8.08.0024", "024.08.040308-2"),
        # Sem CNJ (nenhum no core em 21/12/2026), o número segue como veio.
        ("024.08.040308-2", "024.08.040308-2", None),
        ("024.08.040308-2 | 1726/02", "024.08.040308-2 | 1726/02", None),
        ("", "", None),
        (None, None, None),
    ],
)
def test_parse_legado_processo_e_numero_antigo(numero, processo, antigo):
    pagina = {"core_used": "legado", "docs": [{"numero_processo_legado": numero}]}

    linha = _texto_ausente_como_none(cjsg_parse([pagina])).iloc[0]

    assert (linha["processo"], linha["numero_antigo"]) == (processo, antigo)


@pytest.mark.parametrize(
    ("core", "tem"), [("legado", True), ("pje2g", False), ("pje2g_mono", False), ("turma_recursal_legado", False)]
)
def test_parse_numero_antigo_so_no_legado(core, tem):
    """``numero_antigo`` é coluna só do ``legado``, também na busca vazia."""
    assert ("numero_antigo" in cjsg_parse([{"core_used": core, "docs": []}]).columns) is tem


def test_parse_so_completa_os_zeros_na_turma_recursal():
    """Nos outros cores, ``processo`` segue como o portal o manda."""
    pagina = {"core_used": "pje2g", "docs": [{"nr_processo": "145275020158080545"}]}

    assert cjsg_parse([pagina]).loc[0, "processo"] == "145275020158080545"


# Campo de origem -> coluna de nome, por core, escritos à mão (ver ``parse._CAMPOS_POR_CORE``).
_NOMES_PJE = {
    "magistrado": "relator",
    "orgao_julgador": "orgao_julgador",
    "classe_judicial": "classe",
    "classe_judicial_sigla": "classe_judicial_sigla",
    "assunto_principal": "assunto",
    "competencia": "competencia",
    "localizacao": "localizacao",
}
_NOMES_PJE2G = _NOMES_PJE | {"jurisdicao": "jurisdicao", "cargo_julgador": "cargo_julgador"}


@pytest.mark.parametrize(
    ("core", "nomes"),
    [
        ("pje2g", _NOMES_PJE2G),
        ("pje2g_mono", _NOMES_PJE2G),
        ("pje1g", _NOMES_PJE | {"comarca": "comarca"}),
        ("legado", {"nome_desembargador": "relator", "orgao_julgador": "orgao_julgador"}),
        (
            "turma_recursal_legado",
            {"nome_juiz": "relator", "orgao_julgador": "orgao_julgador", "classe_processo": "classe"},
        ),
    ],
)
def test_parse_apara_as_colunas_de_nome_de_cada_core(core, nomes):
    """O nome guardado com espaço nas pontas sai aparado em todo core."""
    documento = {campo: f" Nome {campo} " for campo in nomes}

    linha = cjsg_parse([{"core_used": core, "docs": [documento]}]).iloc[0]

    assert {coluna: linha[coluna] for coluna in nomes.values()} == {
        coluna: f"Nome {campo}" for campo, coluna in nomes.items()
    }


def test_parse_apara_cada_assunto_e_nao_mexe_no_texto_longo_nem_nos_ids():
    """``lista_assunto`` apara cada item antes da junção; ``ementa`` e os ``id_*`` seguem como vieram."""
    documento = {
        "lista_assunto": [" Furto", "Roubo "],
        "ementa": "Ementa com espaço no fim ",
        "id": " 7 ",
        "id_classe_judicial": " 198 ",
    }

    linha = cjsg_parse([{"core_used": "pje2g", "docs": [documento]}]).iloc[0]

    assert linha["lista_assunto"] == "Furto; Roubo"
    assert linha["ementa"] == "Ementa com espaço no fim "
    assert (linha["id"], linha["id_classe_judicial"]) == (" 7 ", " 198 ")


def test_parse_juntada_em_utc_sai_no_dia_e_na_hora_de_brasilia():
    """``2024-08-10T02:45:14.339Z`` é 23:45 de 09/08 em Brasília."""
    pagina = json.loads(load_sample("tjes", "cjsg/results_pje2g_mono_page_01.json"))

    linha = cjsg_parse([pagina]).iloc[12]

    assert linha["processo"] == "5017531-65.2023.8.08.0048"
    assert linha["dt_juntada"] == datetime.date(2024, 8, 9)
    assert linha["data_hora_juntada"] == datetime.datetime.fromisoformat("2024-08-09T23:45:14.339")


def test_parse_meia_noite_do_horario_de_verao_fica_no_dia():
    """No horário de verão, a meia-noite de Brasília é ``T02:00:00Z`` (``2013-02-01T02:00:00Z``), e fica em 01/02."""
    pagina = json.loads(load_sample("tjes", "cjsg/results_legado_page_01.json"))

    linha = cjsg_parse([pagina]).iloc[1]

    assert linha["data_julgamento"] == datetime.date(2013, 1, 22)
    assert linha["data_publicacao"] == datetime.date(2013, 2, 1)
    assert "data_hora_julgamento" not in linha
