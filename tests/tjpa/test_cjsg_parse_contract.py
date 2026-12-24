"""Contrato do parser do ``cjsg`` do TJPA: linhas inteiras contra os samples reais do BFF.

Cada coluna é comparada com o valor literal do sample, para que trocar a chave
lida (``numeroprocesso``, ``orgaojulgadorcolegiado``) ou a coluna escrita
reprove o teste, e não só a presença da coluna.
"""
import json
from datetime import date

import pandas as pd
import pytest

from juscraper.courts.tjpa.parse import _COLUNAS, cjsg_parse_manager
from tests._helpers import load_sample


def _pagina(nome: str) -> dict:
    pagina: dict = json.loads(load_sample("tjpa", f"cjsg/{nome}"))
    return pagina


def _linha(df: pd.DataFrame, i: int) -> dict:
    """A linha ``i`` como dicionário, com os vazios do pandas (``NaN``, ``NaT``) como ``None``."""
    return {coluna: (None if pd.isna(valor) else valor) for coluna, valor in df.iloc[i].to_dict().items()}


# Monocrática do Libra, sem ementa, com a data de julgamento impossível que o índice traz (ano 2106, e o documento
# de 2016).
_MONOCRATICA_LIBRA = {
    "processo": "0002595-65.2013.8.14.0061",
    "tipo": "Decisão Monocrática",
    "classe": "Apelação Cível",
    "assunto": "Extinção do Processo Sem Resolução de Mérito",
    "relator": "CONSTANTINO AUGUSTO GUERREIRO",
    "orgao_julgador_colegiado": "5ª Camara Civel Isolada",
    "data_julgamento": date(2106, 10, 4),
    "data_publicacao": None,
    "ementa": None,
    "inteiro_teor": None,
    "id": 20160404531576,
    "area": "Cível",
    "origem": "Tribunal de Justiça do Estado do Pará",
    "id_classe": "198",
    "id_assunto": 8942,
    "orgao_julgador": "CONSTANTINO AUGUSTO GUERREIRO",
    "competencia": "5ª Camara Civel Isolada",
    "data_documento": date(2016, 10, 4),
    "sentido_decisao": None,
    "especie": "JUDICIAL",
    "sistema_origem": "Libra",
    "hash_storage": None,
}

# Acórdão do PJe: o órgão julgador traz o título, o relator (``pessoas``) não; o índice não traz a publicação.
_ACORDAO_PJE = {
    "processo": "0821754-22.2024.8.14.0401",
    "tipo": "Acórdão",
    "classe": "APELAÇÃO CRIMINAL",
    "assunto": "Promoção, constituição, financiamento ou integração de Organização Criminosa",
    "relator": "PATRICIA DE OLIVEIRA SA MOREIRA",
    "orgao_julgador_colegiado": "1ª Turma de Direito Penal",
    "data_julgamento": date(2026, 12, 17),
    "data_publicacao": None,
    "inteiro_teor": None,
    "id": 43660675,
    "area": "Penal",
    "origem": "Tribunal de Justiça do Estado do Pará",
    "id_classe": "417",
    "id_assunto": 12334,
    "orgao_julgador": "Desembargadora PATRICIA DE OLIVEIRA SA MOREIRA",
    "competencia": "Turma de Direito Penal",
    "data_documento": date(2026, 12, 17),
    "sentido_decisao": "Conhecido o recurso e provido em parte",
    "especie": "JUDICIAL",
    "sistema_origem": "Processo Judicial Eletronico - 2o Grau",
    "hash_storage": "44352733f3fbfb553e7d5d4d814e5cd10c190a5f",
}

# Monocrática de 01/01/1970 com o julgamento ``null``: a data de julgamento sai vazia; publicação e documento ficam.
_MONOCRATICA_SEM_JULGAMENTO = {
    "processo": "0826169-19.2026.8.14.0000",
    "tipo": "Decisão Monocrática",
    "classe": "INCIDENTE DE SUSPEIÇÃO CÍVEL",
    "assunto": "Suspeição ",
    "relator": "ROBERTO GONCALVES DE MOURA",
    "orgao_julgador_colegiado": "Tribunal Pleno",
    "data_julgamento": None,
    "data_publicacao": date(2026, 11, 24),
    "ementa": None,
    "inteiro_teor": None,
    "id": 41740620,
    "area": "Cível",
    "origem": "Tribunal de Justiça do Estado do Pará",
    "id_classe": "12081",
    "id_assunto": 13304,
    "orgao_julgador": "Presidência do TJPA",
    "competencia": "Tribunal Pleno de Direito Público",
    "data_documento": date(2026, 11, 23),
    "sentido_decisao": "Julgado improcedente o pedido",
    "especie": "JUDICIAL",
    "sistema_origem": "Processo Judicial Eletronico - 2o Grau",
    "hash_storage": "e5559fb373f5b4bbd33c9ff89535b87cad882362",
}


# Os samples acima vêm sem ``textooriginal`` e ``textopuro``, que o script de captura tira: neles, ``inteiro_teor``
# sai vazio. Os casos abaixo montam os dois campos à mão, até haver sample sem corte
# (``capturar_textos_inteiros`` de ``tests/fixtures/capture/tjpa.py``).
@pytest.mark.parametrize(("textos", "esperado"), [
    (
        {"textooriginal": "<p>DECISÃO <b>MONOCRÁTICA</b></p><p>Nego&nbsp;provimento.<br>Belém</p>", "textopuro": "x"},
        "DECISÃO MONOCRÁTICA\nNego provimento.\nBelém",
    ),
    ({"textooriginal": "", "textopuro": "DECISÃO\r\n\r\nArt. 5º,  x<y"}, "DECISÃO\nArt. 5º, x<y"),
    ({"textooriginal": "<p> </p>", "textopuro": "Nego provimento."}, "Nego provimento."),
    ({"textooriginal": None, "textopuro": " "}, None),
    ({}, None),
], ids=["html", "so_texto_puro", "html_vazio", "vazios", "sem_os_campos"])
def test_inteiro_teor_vem_do_texto_que_o_portal_mostra(textos, esperado):
    """O HTML de ``textooriginal`` em texto, ou ``textopuro`` sem ele, como no botão "Ver inteiro teor" (#1339)."""
    pagina = _pagina("results_normal_page_01.json")
    pagina["data"]["content"][0].update(textos)

    linha = _linha(cjsg_parse_manager([pagina]), 0)

    assert linha["inteiro_teor"] == esperado
    assert linha["ementa"] is None


@pytest.mark.parametrize(
    ("sample", "indice", "esperada"),
    [
        ("results_normal_page_01.json", 5, _MONOCRATICA_LIBRA),
        ("dia_1970_julgamento_nulo.json", 0, _MONOCRATICA_SEM_JULGAMENTO),
    ],
)
def test_linha_inteira_da_decisao_monocratica(sample, indice, esperada):
    df = cjsg_parse_manager([_pagina(sample)])

    assert list(df.columns) == _COLUNAS
    assert _linha(df, indice) == esperada


def test_ano_8201_do_indice_sai_como_veio_em_qualquer_pandas():
    """O julgamento em 8201 (o documento é de 2017) sai como o índice o traz, e não vazio.

    O ``pd.to_datetime`` do pandas 2 só representa datas até 2262 e o deixava
    ``NaT``; o pandas 3, não. A leitura não passa mais por ele.
    """
    linha = _linha(cjsg_parse_manager([_pagina("results_normal_page_01.json")]), 0)

    assert linha == {
        "processo": "0008207-65.2016.8.14.0000",
        "tipo": "Decisão Monocrática",
        "classe": "Agravo de Instrumento",
        "assunto": "Dissolução",
        "relator": "MARIA FILOMENA DE ALMEIDA BUARQUE",
        "orgao_julgador_colegiado": "1ª Turma de Direito Privado",
        "data_julgamento": date(8201, 5, 9),
        "data_publicacao": None,
        "ementa": None,
        "inteiro_teor": None,
        "id": 20170107834038,
        "area": "Cível",
        "origem": "Tribunal de Justiça do Estado do Pará",
        "id_classe": "202",
        "id_assunto": 7664,
        "orgao_julgador": "MARIA FILOMENA DE ALMEIDA BUARQUE",
        "competencia": "1ª Turma de Direito Privado",
        "data_documento": date(2017, 3, 27),
        "sentido_decisao": None,
        "especie": "JUDICIAL",
        "sistema_origem": "Libra",
        "hash_storage": None,
    }


def test_linha_inteira_do_acordao_com_ementa():
    pagina = _pagina("results_normal_page_01.json")

    linha = _linha(cjsg_parse_manager([pagina]), 6)

    ementa = linha.pop("ementa")
    assert linha == _ACORDAO_PJE
    assert ementa.startswith("Ementa: DIREITO PENAL E PROCESSUAL PENAL. APELAÇÃO CRIMINAL. ORGANIZAÇÃO CRIMINOSA.")
    assert ementa == pagina["data"]["content"][6]["ementatextopuro"]


def test_paginas_juntas_na_ordem_e_cada_coluna_com_o_valor_do_seu_campo():
    """As duas páginas viram uma tabela só, na ordem; cada coluna vem do campo dela no item do BFF."""
    paginas = [_pagina("results_normal_page_01.json"), _pagina("results_normal_page_02.json")]
    itens = [item for pagina in paginas for item in pagina["data"]["content"]]

    df = cjsg_parse_manager(paginas)

    assert len(df) == 200
    assert list(df["id"]) == [item["id"] for item in itens]
    assert list(df["processo"]) == [item["numeroprocesso"] for item in itens]
    assert list(df["classe"]) == [item["classe"]["nome"] for item in itens]
    assert list(df["id_classe"]) == [item["classe"]["codigo"] for item in itens]
    assert list(df["assunto"]) == [item["assuntos"][0]["nome"] for item in itens]
    assert list(df["orgao_julgador_colegiado"]) == [item["orgaojulgadorcolegiado"]["nome"] for item in itens]
    assert list(df["relator"]) == [item["pessoas"][0] for item in itens]
