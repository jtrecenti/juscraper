"""Acórdão por processo com linhas de monocrática (#1341): cada linha recebe o documento da própria decisão, ou nenhum.

Samples ``monocratica_e_acordao`` de ``tests/fixtures/capture/<sigla>.py``, processos com as duas:

- TJAC: 1000687-53.2023.8.01.0000, monocrática de 30/06/2023 no agravo interno
  e acórdão de 27/07/2023 no agravo de instrumento.
- TJAL: 0812322-80.2026.8.02.0000, monocrática de 29/09/2026 e acórdão julgado
  em 09/12/2026, com movimentação de 10/12.
- TJAM: 4002717-65.2019.8.04.0000, monocráticas de 17/03/2020 e de 29/03/2022,
  que o cjsg dá, as duas, como julgadas em 17/03/2020, e acórdão de 07/10/2020.

No TJSP, o ``modal_incidentes`` de ``tests/tjsp/test_acordao_contract.py`` traz
a monocrática dos embargos 50001 (documento 4).
"""

from datetime import date
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlencode

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.common.cnj import clean_cnj
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts._esaj.acordao import (
    AcordaoNaoEncontradoError,
    EntradaInvalidaError,
    Movimentacao,
    _Documentos,
)
from juscraper.courts._esaj.escolha_da_decisao import DecisaoDaLinha
from tests._baixar_um import baixar_um
from tests._helpers import PDF_FALSO, chamadas_para, params_enviados, registrar_rota_acordao


class Processo(NamedTuple):
    sigla: str
    cnj: str
    julgamento: str
    publicacao: str
    monocratica: str
    acordao: tuple[str, str, str]  # julgamento, publicação, documento


PROCESSOS = [
    Processo(
        "tjac", "1000687-53.2023.8.01.0000", "30/06/2023", "30/06/2023", "P00001DDY12KW_12",
        ("27/07/2023", "27/07/2023", "P00001DDY0000_27"),
    ),
    Processo(
        "tjal", "0812322-80.2026.8.02.0000", "29/09/2026", "29/09/2026", "P0000CH2Y0000_6",
        ("09/12/2026", "10/12/2026", "P0000CH2Y0000_27"),
    ),
    Processo(
        "tjam", "4002717-65.2019.8.04.0000", "17/03/2020", "29/03/2022", "P00007KVU0000_108",
        ("07/10/2020", "07/10/2020", "P000085TT0000_30"),
    ),
]
TJAC, TJAL, TJAM = PROCESSOS
DATA_DO_4 = "21/10/2026"  # a monocrática dos embargos 50001 no modal_incidentes do TJSP
todos = pytest.mark.parametrize("processo", PROCESSOS, ids=lambda p: p.sigla)


@pytest.fixture
def raspador(tmp_path, mocker):
    """O raspador do tribunal, com as páginas de um cenário registradas."""
    mocker.patch("time.sleep")

    def montar(sigla, cenario="monocratica_e_acordao"):
        scraper = jus.scraper(sigla, download_path=str(tmp_path))
        registrar_rota_acordao(sigla, cenario, scraper.BASE_URL, scraper.CPOSG_PATH)
        return scraper

    return montar


@todos
@responses.activate
def test_cada_linha_do_cjsg_recebe_o_documento_da_propria_decisao(raspador, tmp_path, processo):
    julgamento, publicacao, acordao = processo.acordao
    cjsg = pd.DataFrame(
        {
            "processo": [processo.cnj] * 2,
            "data_julgamento": [processo.julgamento, julgamento],
            "data_publicacao": [processo.publicacao, publicacao],
            "tipo_decisao": ["monocratica", "acordao"],
        }
    )

    saida = raspador(processo.sigla).baixar_acordaos_por_processo(cjsg)

    cnj = clean_cnj(processo.cnj)
    assert saida["motivo_falha"].tolist() == [None, None]
    assert saida["caminho_acordao"].tolist() == [
        str(tmp_path / "monocraticas" / f"{cnj}_{processo.monocratica}.pdf"),
        str(tmp_path / "acordaos" / f"{cnj}_{acordao}.pdf"),
    ]
    assert all(Path(caminho).read_bytes() == PDF_FALSO for caminho in saida["caminho_acordao"])


@todos
@responses.activate
def test_linha_de_monocratica_sem_o_tipo_nao_recebe_o_acordao_posterior(raspador, tmp_path, processo):
    """O defeito do #1341: a tabela só com processo e data de julgamento levava o acórdão seguinte."""
    cjsg = pd.DataFrame({"processo": [processo.cnj], "data_julgamento": [processo.julgamento]})

    with pytest.warns(UserWarning, match=f"{processo.cnj}: sem_acordao"):
        saida = raspador(processo.sigla).baixar_acordaos_por_processo(cjsg)

    assert saida["motivo_falha"].tolist() == ["sem_acordao"]
    assert not list(tmp_path.rglob("*.pdf"))


@responses.activate
def test_sem_o_tipo_a_mensagem_diz_por_que_e_o_que_passar(raspador):
    with pytest.raises(AcordaoNaoEncontradoError, match="29/09/2026 há uma decisão monocrática") as erro:
        baixar_um(raspador("tjal").baixar_acordaos_por_processo, processo=TJAL.cnj, data_julgamento=TJAL.julgamento)

    assert "passe a data_publicacao e o tipo_decisao" in str(erro.value)


@responses.activate
def test_sem_a_publicacao_a_monocratica_so_vale_no_dia_do_julgamento(raspador):
    tjam = raspador("tjam")

    caminho = baixar_um(
        tjam.baixar_acordaos_por_processo,
        processo=TJAM.cnj,
        data_julgamento=TJAM.julgamento,
        tipo_decisao="monocratica",
    )
    with pytest.raises(AcordaoNaoEncontradoError, match="nenhuma decisão monocrática acessível nas datas"):
        baixar_um(
            tjam.baixar_acordaos_por_processo,
            processo=TJAM.cnj,
            data_julgamento="18/03/2020",
            tipo_decisao="monocratica",
        )

    assert caminho.endswith("_P00007KVU0000_45.pdf")


@responses.activate
def test_monocratica_no_dia_da_publicacao_so_abre_os_documentos_do_dia(raspador):
    baixar_um(
        raspador("tjam").baixar_acordaos_por_processo,
        processo=TJAM.cnj,
        data_julgamento=TJAM.julgamento,
        data_publicacao=TJAM.publicacao,
        tipo_decisao="monocratica",
    )

    verificados = {params_enviados(r)["cdDocumento"] for r in chamadas_para("verificarAcessoMovimentacao.do")}
    assert verificados == {"108", "111", "112"}


@responses.activate
def test_documento_de_ate_tres_dias_antes_da_publicacao_e_o_da_linha(raspador):
    tjac = raspador("tjac")
    linha = {"data_julgamento": "30/06/2023", "tipo_decisao": "monocratica"}

    assert baixar_um(
        tjac.baixar_acordaos_por_processo, processo=TJAC.cnj, data_publicacao="03/07/2023", **linha
    ).endswith("12KW_12.pdf")
    with pytest.raises(AcordaoNaoEncontradoError, match=r"julgamento em 30/06/2023, publicação em 04/07/2023"):
        baixar_um(tjac.baixar_acordaos_por_processo, processo=TJAC.cnj, data_publicacao="04/07/2023", **linha)


def _documentos(tmp_path, linha, documentos):
    """``_Documentos`` da ``linha`` e as movimentações de ``{código: (data, tipo)}``; o tipo ``None`` pede senha."""
    parametros = {
        cd: tipo and urlencode({"deTipoDocDigital": tipo}, encoding="latin1") for cd, (_, tipo) in documentos.items()
    }
    movs = [Movimentacao("P1", data, cd, "", ordem) for ordem, (cd, (data, _)) in enumerate(documentos.items())]
    return _Documentos(linha, tmp_path, frozenset({"Acórdão"}), lambda mov: parametros[mov.cd_documento]), movs


def test_duas_monocraticas_no_mesmo_dia_nenhuma_e_entregue(tmp_path):
    """O TJAL registra a admissão do recurso especial e a do extraordinário no mesmo dia, as duas como "Decisão"."""
    dia = date(2023, 7, 3)
    linha = DecisaoDaLinha(TJAL.cnj, dia, dia, "monocratica")

    documentos, movs = _documentos(tmp_path, linha, {"1": (dia, "Decisão"), "2": (dia, "Decisão")})
    with pytest.raises(AcordaoNaoEncontradoError, match="2 decisões monocráticas em 03/07/2023"):
        documentos.monocratica(movs)

    documentos, movs = _documentos(tmp_path, linha, {"1": (dia, "Decisão"), "2": (dia, "Despacho")})
    assert documentos.monocratica(movs).cd_documento == "1"


def test_documento_com_senha_do_dia_da_publicacao_entra_no_aviso(tmp_path):
    """O do dia pede senha, e vale o da antevéspera: o aviso conta o documento que foi pulado."""
    linha = DecisaoDaLinha(TJAL.cnj, date(2023, 9, 1), date(2023, 9, 14), "monocratica")
    documentos, movs = _documentos(
        tmp_path, linha, {"1": (date(2023, 9, 12), "Decisão"), "2": (date(2023, 9, 14), None)}
    )

    assert documentos.monocratica(movs).cd_documento == "1"
    assert documentos.restritos == 1


def test_sem_o_tipo_a_monocratica_do_dia_da_publicacao_impede_o_acordao_da_antevespera(tmp_path):
    linha = DecisaoDaLinha(TJAL.cnj, date(2023, 9, 12), date(2023, 9, 14))
    documentos, movs = _documentos(
        tmp_path, linha, {"1": (date(2023, 9, 12), "Acórdão"), "2": (date(2023, 9, 14), "Decisão")}
    )

    with pytest.raises(AcordaoNaoEncontradoError, match="14/09/2023, a data de publicação da linha"):
        documentos.acordao(movs, [date(2023, 9, 12)])


@responses.activate
def test_retomada_com_as_colunas_novas_nao_repete_a_falha_da_tabela_sem_elas(raspador, tmp_path):
    """A pasta da tabela sem ``tipo_decisao`` guarda ``sem_acordao``, que é definitivo: a tabela completa é outra."""
    tjac = raspador("tjac")
    cjsg = pd.DataFrame({"processo": [TJAC.cnj], "data_julgamento": [TJAC.julgamento]})
    with pytest.warns(UserWarning, match="sem_acordao"):
        tjac.baixar_acordaos_por_processo(cjsg, retomada=tmp_path / "pasta")

    with pytest.raises(PastaRecusadaError):
        tjac.baixar_acordaos_por_processo(cjsg.assign(tipo_decisao="monocratica"), retomada=tmp_path / "pasta")


@responses.activate
def test_monocratica_ja_baixada_nao_pede_a_pasta_nem_o_pdf(raspador, tmp_path):
    tjac = raspador("tjac")
    destino = tmp_path / "monocraticas" / f"10006875320238010000_{TJAC.monocratica}.pdf"
    destino.parent.mkdir()
    destino.write_bytes(PDF_FALSO)

    caminho = baixar_um(
        tjac.baixar_acordaos_por_processo,
        processo=TJAC.cnj,
        data_julgamento=TJAC.julgamento,
        data_publicacao=TJAC.publicacao,
        tipo_decisao="monocratica",
    )

    assert caminho == str(destino)
    assert not chamadas_para("verificarAcessoMovimentacao.do")
    assert not chamadas_para("getPDF.do")


@responses.activate
def test_tjsp_monocratica_dos_embargos_pelo_modal(raspador, tmp_path):
    caminho = baixar_um(
        raspador("tjsp", "modal_incidentes").baixar_acordaos_por_processo,
        processo="1502870-48.2020.8.26.0161",
        data_julgamento=DATA_DO_4,
        data_publicacao=DATA_DO_4,
        tipo_decisao="monocratica",
    )

    assert caminho == str(tmp_path / "monocraticas" / "15028704820208260161_RI009HVDD12KX_4.pdf")


@pytest.mark.parametrize(
    ("campos", "mensagem"),
    [
        ({"data_publicacao": "31/02/2023"}, "data_publicacao inválida"),
        ({"tipo_decisao": "Acórdão"}, "tipo_decisao inválido"),
    ],
)
@responses.activate
def test_coluna_opcional_invalida_e_recusada_sem_pedido(raspador, campos, mensagem):
    with pytest.raises(EntradaInvalidaError, match=mensagem):
        baixar_um(
            raspador("tjac").baixar_acordaos_por_processo, processo=TJAC.cnj, data_julgamento=TJAC.julgamento, **campos
        )

    assert not responses.calls


@responses.activate
def test_celulas_opcionais_vazias_valem_como_a_coluna_ausente(raspador):
    julgamento, _, acordao = TJAL.acordao
    cjsg = pd.DataFrame(
        {"processo": [TJAL.cnj], "data_julgamento": [julgamento], "data_publicacao": [pd.NaT], "tipo_decisao": [None]}
    )

    saida = raspador("tjal").baixar_acordaos_por_processo(cjsg)

    assert saida["caminho_acordao"].iloc[0].endswith(f"_{acordao}.pdf")
