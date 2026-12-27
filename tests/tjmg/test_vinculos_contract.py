"""Contratos offline do ``vinculos`` do TJMG: só a página de resultado do ``cposg``, com e sem ``retomada``."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts.tjmg.vinculos_parse import vinculos_do_item
from juscraper.schemas import OutputVinculos
from tests._helpers import linhas_com_none, rotas_enviadas, trocar, trocar_todas
from tests.tjmg._helpers import (
    MULTI,
    NAO_ENCONTRADO,
    NUMEROS_401,
    RESULTADO_URL,
    add_captcha_cposg,
    add_cposg,
    pagina_de_resultado,
)

DO_PROCESSO = "5000344-57.2025.8.13.0461"
COM_AGRAVOS = "5000090-53.2021.8.13.0064"
AGRAVO_1, AGRAVO_2 = "0772240-74.2021.8.13.0000", "1076781-77.2021.8.13.0000"
ANTIGO, AGRAVO_ANTIGO = "0037050-21.2010.8.13.0439", "0204530-80.2010.8.13.0000"
SEGREDO, AGRAVO_EM_SEGREDO = "5005546-42.2023.8.13.0701", "2212249-88.2024.8.13.0000"
INICIAL = "Documento Origem (Petição inicial)"
DA_BUSCA = "Resultado da busca pelo número"


def _linhas(tabela: pd.DataFrame, colunas: list[str]) -> list[list]:
    """As linhas de ``tabela``, com ``None`` na célula vazia."""
    return [list(linha.values()) for linha in linhas_com_none(tabela[colunas])]


def _da_pagina(cnj: str, html: str) -> list[list]:
    tabela = vinculos_do_item({"id_cnj": cnj, "resultado": html, "motivo_falha": None})
    return _linhas(tabela, ["situacao", "sentido", "tipo", "processo_vinculado", "id_vinculado", "relacao"])


@responses.activate
def test_recursos_de_mesmo_numero_sem_pedir_as_partes():
    add_cposg(RESULTADO_URL, MULTI, "resultado_multi")

    df = jus.scraper("tjmg", sleep_time=0).vinculos(DO_PROCESSO)

    comum = [DO_PROCESSO, "TJMG", "cposg", "vinculado", "derivado", "recurso", DO_PROCESSO]
    assert list(df.columns) == list(OutputVinculos.model_fields)
    assert _linhas(df, list(df.columns)) == [
        [*comum, "1.0000.26.149284-7/001", "Apelação Cível", INICIAL, date(2026, 3, 31), None],
        [*comum, "1.0000.26.149284-7/002", "Embargos de Declaração-Cv", "Documento Origem (Embargos de Declaração)",
         date(2026, 7, 28), None],
    ]
    assert len(rotas_enviadas()) == 1


@pytest.mark.parametrize(
    ("cnj", "sample", "esperado"),
    [
        pytest.param(COM_AGRAVOS, "agravos", [
            ["vinculado", "derivado", "recurso", COM_AGRAVOS, "1.0000.21.077223-2/003", INICIAL],
            ["vinculado", "derivado", "recurso", COM_AGRAVOS, "1.0000.21.077223-2/004",
             "Documento Origem (Embargos de Declaração)"],
            ["vinculado", "derivado", "recurso", AGRAVO_1, "1.0000.21.077223-2/001", INICIAL],
            ["vinculado", "derivado", "recurso", AGRAVO_2, "1.0000.21.077223-2/002", INICIAL],
        ], id="principal-com-agravos"),
        # A mesma página, pelo agravo: o outro agravo e a apelação são do principal, um nível acima.
        pytest.param(
            AGRAVO_1, "agravos", [["vinculado", "principal", "outro", COM_AGRAVOS, None, INICIAL]], id="agravo",
        ),
        pytest.param(ANTIGO, "baixado", [
            ["vinculado", "derivado", "recurso", ANTIGO, "1.0439.10.003705-0/002", "Documento Origem (PROCESSO)"],
            ["vinculado", "derivado", "recurso", AGRAVO_ANTIGO, "1.0439.10.003705-0/001", INICIAL],
        ], id="origem-com-o-numero-antigo"),
        pytest.param(
            AGRAVO_ANTIGO, "baixado", [["vinculado", "principal", "outro", ANTIGO, None, INICIAL]],
            id="agravo-com-o-numero-antigo",
        ),
        pytest.param(SEGREDO, "segredo", [
            ["vinculado", "derivado", "outro", SEGREDO, "1.0000.24.221223-1/003", DA_BUSCA],
            ["vinculado", "derivado", "outro", SEGREDO, "1.0000.24.221223-1/004", DA_BUSCA],
            ["vinculado", "relacionado", "outro", AGRAVO_EM_SEGREDO, "1.0000.24.221223-1/001", DA_BUSCA],
            ["vinculado", "relacionado", "outro", AGRAVO_EM_SEGREDO, "1.0000.24.221223-1/002", DA_BUSCA],
        ], id="segredo"),
        # Em segredo, não se sabe qual dos dois com o número do agravo é ele mesmo.
        pytest.param(AGRAVO_EM_SEGREDO, "segredo", [
            ["vinculado", "relacionado", "outro", SEGREDO, "1.0000.24.221223-1/003", DA_BUSCA],
            ["vinculado", "relacionado", "outro", SEGREDO, "1.0000.24.221223-1/004", DA_BUSCA],
        ], id="agravo-em-segredo"),
    ],
)
def test_vinculos_das_paginas_reais(cnj, sample, esperado):
    assert _da_pagina(cnj, pagina_de_resultado(sample)) == esperado


def test_embargos_do_agravo_so_saem_na_consulta_do_agravo():
    """A página dos agravos com os embargos do /003 passados para o agravo /001."""
    html = trocar(pagina_de_resultado("agravos"), "10000210772232003</td>", "10000210772232001</td>")
    antes, embargos = html.rsplit("1.0000.21.077223-2/004", 1)
    html = f"{antes}1.0000.21.077223-2/004{trocar(embargos, COM_AGRAVOS, AGRAVO_1)}"

    assert _da_pagina(AGRAVO_1, html) == [
        ["vinculado", "principal", "outro", COM_AGRAVOS, None, INICIAL],
        ["vinculado", "derivado", "recurso", AGRAVO_1, "1.0000.21.077223-2/004",
         "Documento Origem (Embargos de Declaração)"],
    ]
    assert [linha[4][-3:] for linha in _da_pagina(COM_AGRAVOS, html)] == ["003", "001", "002"]


def test_principal_antigo_fora_da_pagina_sai_com_o_numero_da_fonte():
    """O outro recurso com a mesma origem é do principal, e fica para a consulta dele."""
    html = trocar_todas(pagina_de_resultado("baixado"), ANTIGO, AGRAVO_2)

    assert _da_pagina(AGRAVO_ANTIGO, html) == [
        ["vinculado", "principal", "outro", "043910003705-0", None, INICIAL]
    ]


def test_processo_do_tribunal_que_veio_de_um_recurso_tem_o_numero_dele_como_principal():
    """O /004 da página dos agravos com número próprio: ele vem do /003, que tem o número do processo."""
    antes, embargos = pagina_de_resultado("agravos").rsplit("1.0000.21.077223-2/004", 1)
    proprio = "0000001-11.2021.8.13.0000"
    html = f"{antes}1.0000.21.077223-2/004{trocar(embargos, COM_AGRAVOS, proprio)}"

    assert _da_pagina(proprio, html) == [
        ["vinculado", "principal", "outro", COM_AGRAVOS, None, "Documento Origem (Embargos de Declaração)"]
    ]
    assert _da_pagina(COM_AGRAVOS, html)[-1][1:5] == ["derivado", "recurso", proprio, "1.0000.21.077223-2/004"]


def test_recurso_sem_numero_tjmg_na_pagina_nao_vira_origem_dos_outros():
    """O bloco em segredo sem o número TJMG nem o link das partes não muda os vínculos dos demais."""
    bloco = (
        '<table width="100%" class="tabela_formulario"><tr><td><b>NUMERAÇÃO ÚNICA: 0000001-11.2021.8.13.0000</b>'
        "</td></tr></table><p>Processo em segredo de Justiça</p>"
    )
    html = pagina_de_resultado("baixado")

    assert _da_pagina(ANTIGO, html + bloco) == [
        *_da_pagina(ANTIGO, html),
        ["vinculado", "relacionado", "outro", "0000001-11.2021.8.13.0000", None, DA_BUSCA],
    ]


@pytest.mark.parametrize("origem", ["APF 123/2024", "0"])
def test_origem_que_nao_e_numero_de_processo_nao_vira_principal(origem):
    html = trocar_todas(pagina_de_resultado("single"), "0000359-79.2020.8.13.0205", AGRAVO_1)

    assert _da_pagina(AGRAVO_1, trocar(html, "00003597920208130205</td>", f"{origem}</td>"))[0][0] == "nao_informado"


def test_processo_do_tribunal_sem_origem_na_pagina_nao_vira_sem_vinculo():
    html = trocar_todas(pagina_de_resultado("single"), "0000359-79.2020.8.13.0205", AGRAVO_1)
    html = trocar(html, "00003597920208130205</td>", "</td>")

    assert _da_pagina(AGRAVO_1, html) == [["nao_informado", *[None] * 5]]


@pytest.mark.parametrize(
    ("classe", "tipo"),
    [
        ("Agravo Interno Cr", "recurso"),
        ("Agravo em Resp", "recurso"),
        ("Ap Cível/Rem Necessária", "recurso"),
        ("Rec em Sentido Estrito", "recurso"),
        ("Cumprimento Prov.Sentença", "cumprimento"),
        ("Embargos de Terceiro - Cr", "outro"),
        ("Mandado de Segurança-Cv", "outro"),
    ],
)
def test_tipo_sai_da_classe_abreviada_do_tjmg(classe, tipo):
    html = trocar(pagina_de_resultado("single"), "Apelação Criminal", classe)

    assert _da_pagina("0000359-79.2020.8.13.0205", html)[0][2] == tipo


@pytest.mark.usefixtures("pausas", "um_por_pedido")
@responses.activate
def test_lote_traz_todo_numero_pedido_na_ordem_com_e_sem_pasta(tmp_path):
    add_cposg(RESULTADO_URL, MULTI, "resultado_multi")
    add_cposg(RESULTADO_URL, NAO_ENCONTRADO, "resultado_not_found")
    tjmg = jus.scraper("tjmg")
    pedidos: list = ["1234567-89.2020.8.13.0024", "123", DO_PROCESSO, None, MULTI]
    aviso = (
        r"^TJMGScraper\.vinculos: 3 consulta\(s\) falharam\..*nao_encontrado.*"
        r"Cada uma sai com situacao nao_informado e o motivo em motivo_falha\.$"
    )

    with pytest.warns(UserWarning, match=aviso):
        df = tjmg.vinculos(pedidos)
    with pytest.warns(UserWarning, match=aviso):
        retomado = tjmg.vinculos(pedidos, retomada=tmp_path / "pasta")
    feitos = len(rotas_enviadas())
    with pytest.warns(UserWarning, match=aviso):
        relido = tjmg.vinculos(pedidos, retomada=tmp_path / "pasta")

    assert _linhas(df, ["id_cnj", "situacao", "motivo_falha"]) == [
        ["1234567-89.2020.8.13.0024", "nao_informado", "nao_encontrado"],
        ["123", "nao_informado", "entrada_invalida"],
        [DO_PROCESSO, "vinculado", None],
        [DO_PROCESSO, "vinculado", None],
        [None, "nao_informado", "entrada_invalida"],
    ]
    colunas = list(df.columns)
    assert _linhas(retomado, colunas) == _linhas(relido, colunas) == _linhas(df, colunas)
    assert feitos == len(rotas_enviadas()) == 4


@pytest.mark.usefixtures("txtcaptcha_falso", "pausas", "um_por_pedido")
@responses.activate
def test_captcha_recusado_para_o_lote_e_o_aviso_manda_rodar_o_vinculos():
    for numero in NUMEROS_401:
        add_cposg(RESULTADO_URL, numero, status=401)
    add_captcha_cposg(recusado=True)

    with pytest.warns(UserWarning, match=r"1 pagina\(s\) ficaram sem consulta.*Rode o vinculos de novo") as avisos:
        df = jus.scraper("tjmg").vinculos(NUMEROS_401)

    assert list(df["motivo_falha"]) == ["captcha_esgotado"] * 4
    assert "partes" not in str(avisos[0].message)


@responses.activate
def test_numero_tjmg_na_colecao_sai_sem_pedido():
    with pytest.warns(UserWarning, match="entrada_invalida"):
        df = jus.scraper("tjmg").vinculos(["1.0000.26.149284-7/001"])

    assert _linhas(df, ["id_cnj", "motivo_falha"]) == [["1.0000.26.149284-7/001", "entrada_invalida"]]
    assert not rotas_enviadas()


def test_lote_vazio_nao_pede_nada():
    df = jus.scraper("tjmg").vinculos([])

    assert df.empty
    assert list(df.columns) == list(OutputVinculos.model_fields)


def test_cposg_traz_a_origem_e_a_marca_principal():
    """A marca sai em todo recurso de que outro dependa: na página de 25/12/2026, só na apelação embargada."""
    df = jus.scraper("tjmg").cposg_parse([{"id_cnj": "", "resultado": pagina_de_resultado("agravos")}])

    assert df[["documento_origem", "tipo_documento_origem", "principal"]].to_numpy().tolist() == [
        ["50000905320218130064", "Petição inicial", False],
        ["50000905320218130064", "Petição inicial", False],
        ["50000905320218130064", "Petição inicial", True],
        ["10000210772232003", "Embargos de Declaração", False],
    ]
