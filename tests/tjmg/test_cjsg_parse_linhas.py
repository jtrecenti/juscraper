"""Parse do cjsg do TJMG conferido linha a linha contra os samples reais.

Os testes do cjsg comparavam o DataFrame com o próprio ``cjsg_parse`` ou só
conjuntos de colunas; o teste de mutação mostrou que trocar a coluna, o grupo
da regex ou apagar o ``EMENTA:`` do começo da ementa passava. Aqui cada linha
é comparada com os valores literais do sample (lido em latin-1, como o
scraper o lê). As variações (bloco sem um campo, página vazia, recusa sem a
nota) saem de recortes dos samples reais.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from juscraper.core.exceptions import BuscaRecusadaError
from juscraper.courts.tjmg.parse import (
    INICIO_DO_ACORDAO,
    TJMGBuscaSemListaError,
    _split_blocks,
    cjsg_parse,
    data_de_julgamento,
    id_do_acordao,
    recusa_do_formulario,
)
from tests._helpers import load_sample, trocar


def _pagina(nome: str) -> str:
    return load_sample("tjmg", f"cjsg/{nome}", encoding="iso-8859-1")


def _linha(nome: str, posicao: int) -> dict:
    return cjsg_parse([_pagina(nome)]).iloc[posicao].to_dict()


# (sample, posição, linha sem a ementa, começo e fim da ementa, tamanho da ementa)
_LINHAS = [
    (
        "single_page.html",
        0,
        {
            "processo": "0000309-41.2023.8.13.0175",
            "processo_interno": "1.0000.25.315138-5/001",
            "tipo_ato": "Apelação Criminal",
            "relator": "Des.(a) Agostinho Gomes de Azevedo",
            "data_julgamento": date(2026, 4, 22),
            "data_publicacao": date(2026, 4, 23),
            "proc_ano": "25",
            "proc_numero": "315138",
            "id_acordao": "25-1-0-315138-1-0",
            "instancia": "segundo_grau",
            "tipo_decisao": "acordao",
        },
        "APELAÇÃO CRIMINAL - HOMICÍDIO QUALIFICADO - LESÃO CORPORAL - PRELIMINA",
        "ão sendo obrigatória a aplicação da fração máxima.",
        2567,
    ),
    (
        # A ementa começa com "Ementa:" (e não "EMENTA:"): o rótulo sai do mesmo jeito.
        "categorizada_acordaos_page_01.html",
        6,
        {
            "processo": "5002288-50.2020.8.13.0694",
            "processo_interno": "1.0000.25.314465-3/001",
            "tipo_ato": "Apelação Cível",
            "relator": "Des.(a) Ivone Guilarducci",
            "data_julgamento": date(2025, 12, 18),
            "data_publicacao": date(2026, 1, 22),
            "proc_ano": "25",
            "proc_numero": "314465",
            "id_acordao": "25-1-0-314465-1-0",
            "instancia": "segundo_grau",
            "tipo_decisao": "acordao",
        },
        "DIREITO CIVIL. APELAÇÃO CÍVEL. USUCAPIÃO EXTRAORDINÁRIA. POSSE DECORRE",
        "lson Soares Lemes, j. 05.06.2025, pub. 12.06.2025.",
        3764,
    ),
    (
        # Sem rótulo no corpo da ementa: o texto fica como veio.
        "results_normal_page_01.html",
        3,
        {
            "processo": "3149739-22.2024.8.13.0000",
            "processo_interno": "1.0000.22.077779-1/003",
            "tipo_ato": "Agravo de Instrumento-Cv",
            "relator": "Des.(a) Antônio Bispo",
            "data_julgamento": date(2025, 1, 31),
            "data_publicacao": date(2025, 2, 6),
            "proc_ano": "22",
            "proc_numero": "77779",
            "id_acordao": "22-1-0-77779-3-1",
            "instancia": "segundo_grau",
            "tipo_decisao": "acordao",
        },
        "AGRAVO DE INSTRUMENTO - NULIDADE PROCESSUAL - AUSÊNCIA DE DESPACHO SAN",
        "l, ela não é impugnável por agravo de instrumento.",
        1468,
    ),
]


@pytest.mark.parametrize(("nome", "posicao", "esperado", "inicio", "fim", "tamanho"), _LINHAS)
def test_cjsg_parse_linha_inteira_do_sample(nome, posicao, esperado, inicio, fim, tamanho):  # noqa: PLR0913 - um parâmetro por coluna do caso
    linha = _linha(nome, posicao)

    ementa = linha.pop("ementa")
    assert linha == esperado
    assert ementa.startswith(inicio)
    assert ementa.endswith(fim)
    assert len(ementa) == tamanho


def test_cjsg_parse_colunas_e_datas_da_pagina_inteira():
    df = cjsg_parse([_pagina("single_page.html")])

    assert len(df) == 10
    assert df.columns.tolist() == [
        "processo", "processo_interno", "tipo_ato", "relator", "data_julgamento",
        "data_publicacao", "ementa", "proc_ano", "proc_numero", "id_acordao", "instancia", "tipo_decisao",
    ]
    assert all(type(valor) is date for valor in df["data_julgamento"])
    assert all(type(valor) is date for valor in df["data_publicacao"])
    assert df["ementa"].notna().all()


def _bloco(nome: str = "single_page.html", posicao: int = 0) -> str:
    bloco: str = _split_blocks(_pagina(nome))[posicao]
    return bloco


# O cabeçalho do bloco (número, número interno, tipo) termina no botão "Ementa sem formatação";
# o corpo (link do acórdão, relator, datas, ementa) vem depois dele.
_CORTE = '<div style="position: relative; text-align: right;">'


def test_cjsg_parse_bloco_so_com_o_cabecalho():
    """Recorte do bloco real até o botão: os campos do corpo ficam ``None``, sem derrubar a linha."""
    cabecalho = _bloco().split(_CORTE)[0]

    df = cjsg_parse([INICIO_DO_ACORDAO + cabecalho])

    linha = df.iloc[0].to_dict()
    # Data ausente sai como ``NaT``, que não é igual a si mesmo.
    assert pd.isna(linha.pop("data_julgamento"))
    assert pd.isna(linha.pop("data_publicacao"))
    assert linha == {
        "processo": "0000309-41.2023.8.13.0175",
        "processo_interno": "1.0000.25.315138-5/001",
        "tipo_ato": "Apelação Criminal",
        "relator": None,
        "ementa": None,
        "proc_ano": None,
        "proc_numero": None,
        "id_acordao": None,
        "instancia": "segundo_grau",
        "tipo_decisao": "acordao",
    }
    assert data_de_julgamento(cabecalho) is None
    assert id_do_acordao(cabecalho) is None


def test_cjsg_parse_bloco_sem_o_cabecalho():
    """Recorte do bloco real depois do botão: os campos do cabeçalho ficam ``None``."""
    corpo = _CORTE + _bloco().split(_CORTE)[1]

    linha = cjsg_parse([INICIO_DO_ACORDAO + corpo]).iloc[0].to_dict()

    assert linha.pop("ementa").startswith("APELAÇÃO CRIMINAL - HOMICÍDIO QUALIFICADO")
    assert linha == {
        "processo": None,
        "processo_interno": None,
        "tipo_ato": None,
        "relator": "Des.(a) Agostinho Gomes de Azevedo",
        "data_julgamento": date(2026, 4, 22),
        "data_publicacao": date(2026, 4, 23),
        "proc_ano": "25",
        "proc_numero": "315138",
        "id_acordao": "25-1-0-315138-1-0",
        "instancia": "segundo_grau",
        "tipo_decisao": "acordao",
    }


def test_data_e_id_do_acordao_do_bloco_real():
    """As funções que o auto_chunk usa para conferir as janelas."""
    bloco = _bloco("single_page.html", 4)

    assert data_de_julgamento(bloco) == date(2026, 3, 31)
    assert id_do_acordao(bloco) == (
        "procAno=26&procCodigo=1&procCodigoOrigem=0&procNumero=13024&procSequencial=1&procSeqAcordao=0"
    )


def test_cjsg_parse_pagina_vazia_no_meio_nao_para_a_leitura():
    """Página vazia (como a de um arquivo salvo sem corpo) é pulada; as seguintes continuam."""
    df = cjsg_parse(["", _pagina("single_page.html"), "", _pagina("results_normal_page_01.html")])

    assert len(df) == 20
    assert df["processo"].iloc[10] == "0042948-04.2016.8.13.0407"


def test_cjsg_parse_erro_ora_mensagem_inteira():
    with pytest.raises(TJMGBuscaSemListaError) as exc:
        cjsg_parse([_pagina("erro_ora.html")])

    assert str(exc.value) == (
        "TJMG devolveu um erro de busca: 'Ocorreu um erro na busca por Palavras - ORA-20000: Oracle Text error: "
        "DRG-10599: a coluna não está indexada'. O portal pode falhar assim sem filtro de data e em algumas "
        "faixas longas; informe um filtro de data com uma faixa menor."
    )


def test_cjsg_parse_busca_categorizada_mensagem_inteira():
    with pytest.raises(TJMGBuscaSemListaError) as exc:
        cjsg_parse([_pagina("categorizada.html")])

    assert str(exc.value) == (
        "TJMG devolveu a busca categorizada (Acórdãos de Repetitivos: 1; Acórdãos: 2522), que separa os "
        "acórdãos de repetitivos e não lista resultados. O formato dos links das categorias não foi "
        "reconhecido, ou a página foi baixada antes de o cjsg_download passar a seguir essas listas."
    )


_RECUSA = (
    'Informe o(a) Critério de pesquisa "palavras". Informe o(a) Órgão Julgador. Informe o(a) Relator. '
    "Informe o(a) Sigla Legislativa. Informe o(a) Número da Referência Legislativa. "
    "Informe o(a) Referência Legislativa."
)


def test_cjsg_parse_recusa_do_formulario_leva_tribunal_e_etapa():
    with pytest.raises(BuscaRecusadaError) as exc:
        cjsg_parse([_pagina("sem_palavras.html")])

    assert exc.value.tribunal == "TJMG"
    assert exc.value.etapa == "cjsg"
    assert exc.value.mensagem_do_portal == f"{_RECUSA} * pelo menos um dos campos é obrigatório."


def test_recusa_do_formulario_sem_a_nota():
    """Recorte do sample real sem a nota dos campos obrigatórios: a recusa sai só com a mensagem."""
    html = trocar(_pagina("sem_palavras.html"), 'class="comentario"', 'class="outra"')

    assert recusa_do_formulario(html) == _RECUSA
