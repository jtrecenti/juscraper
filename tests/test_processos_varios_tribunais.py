"""Contrato de ``jus.cpopg`` e ``jus.cposg``: cada número consultado no tribunal dele, numa chamada só.

O ``cpopg``/``cposg`` de cada raspador é trocado por um falso, que devolve a saída na forma da família
(o dicionário de tabelas do eSAJ, a tabela do PJe): aqui se confere o roteamento, a junção, a recusa antes
de qualquer pedido, a falha parcial e a retomada. O formato comum sobre as saídas reais, lidas dos samples,
fica em ``tests/test_consulta_padrao_dos_samples.py``.
"""
from __future__ import annotations

import datetime
import inspect
from pathlib import Path
from typing import Any, NoReturn, cast

import pandas as pd
import pytest
import requests

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.common.cnj import TRIBUNAL_DO_SEGMENTO, format_cnj
from juscraper.core.exceptions import ColetaParcialError
from juscraper.utils.consulta_padrao import COLUNAS_MOVIMENTACOES, COLUNAS_PARTES, COLUNAS_PROCESSOS
from juscraper.utils.processos_em_varios import rotear
from tests._helpers import classe_da_sigla

COM_A_CONSULTA = {
    "cpopg": {"TJAC", "TJAL", "TJAM", "TJCE", "TJMS", "TJSP", "TJPE", "TRF5", "TRF1", "TRF3", "TRF6"},
    "cposg": {"TJSP", "TJMG", "TRF1", "TRF3"},
}

TJSP = "1000149-71.2024.8.26.0346"
TJSP_2 = "0000607-71.2011.8.26.0246"
TRF5 = "0800123-45.2023.4.05.8300"
TRF1 = "1008828-35.2021.4.01.3502"
TRT2 = "0000001-00.2024.5.02.0001"
TJRS = "0000001-00.2024.8.21.0001"
TRF6 = "1005229-55.2023.4.06.3801"


def _esaj(cnjs: list[str], **_kwargs: object) -> dict[str, pd.DataFrame]:
    """A saída do ``cpopg`` do eSAJ: tabelas ligadas a ``basicos`` por ``file_path``."""
    # Como o download do eSAJ: <pasta>/<cnj>/<cnj>_<código do processo>.html.
    arquivos = [f"/tmp/cpopg/{cnj}/{cnj}_COD.html" for cnj in cnjs]
    return {
        "basicos": pd.DataFrame(
            {
                "file_path": arquivos,
                "processo": [format_cnj(cnj) for cnj in cnjs],
                "classe": ["Procedimento Comum Cível"] * len(cnjs),
                "foro": ["Foro Central"] * len(cnjs),
                "data_distribuicao": [datetime.date(2024, 1, 2)] * len(cnjs),
                "motivo_falha": [None] * len(cnjs),
            }
        ),
        "partes": pd.DataFrame(
            {"file_path": arquivos, "tipo": ["Autor"] * len(cnjs), "nome": ["Fulano"] * len(cnjs),
             "advogados": [["Advogada Um"]] * len(cnjs), "reu_preso": [False] * len(cnjs)}
        ),
        "movimentacoes": pd.DataFrame(
            {"file_path": arquivos, "data": [datetime.date(2024, 2, 1)] * len(cnjs),
             "movimento": ["Conclusos"] * len(cnjs), "observacao": [""] * len(cnjs)}
        ),
        "audiencias": pd.DataFrame(
            {"file_path": arquivos, "data": [datetime.date(2024, 3, 1)] * len(cnjs),
             "audiencia": ["Conciliação"] * len(cnjs)}
        ),
    }


def _pje(cnjs: list[str], **_kwargs: object) -> pd.DataFrame:
    """A saída do ``cpopg`` do PJe: uma tabela, com listas nas células."""
    return pd.DataFrame(
        {
            "id_cnj": cnjs,
            "processo": [format_cnj(cnj) for cnj in cnjs],
            "classe": ["EXECUÇÃO FISCAL (1116)"] * len(cnjs),
            "jurisdicao": ["Recife"] * len(cnjs),
            "polo_ativo": [[{"participante": "UNIÃO - CNPJ: 00.000.000/0001-00 (EXEQUENTE)", "situacao": "Ativo"},
                            {"participante": "Advogado - OAB PE12345 - CPF: 000.000.000-00 (ADVOGADO)",
                             "situacao": "Ativo"}]] * len(cnjs),
            "polo_passivo": [[]] * len(cnjs),
            "movimentacoes": [[{"data": datetime.date(2024, 4, 1), "data_hora": None, "descricao": "Arquivado",
                                "documento": None}]] * len(cnjs),
            "documentos": [[]] * len(cnjs),
            "motivo_falha": [None] * len(cnjs),
        }
    )


def _efeito(resposta: object) -> object:
    """O ``side_effect`` do método falso: a exceção, ou a função chamada com os números, sem o ``self``."""
    if isinstance(resposta, Exception) or not callable(resposta):
        return resposta

    def efeito(_self: object, cnjs: list[str], **kwargs: object) -> object:
        return resposta(cnjs, **kwargs)

    return efeito


def _falsificar(mocker, metodo: str, respostas: dict[str, object]) -> dict[str, Any]:
    """Troca o ``metodo`` de cada sigla pela função (ou exceção) e devolve os mocks, pela sigla."""
    return {
        sigla: mocker.patch.object(classe_da_sigla(sigla), metodo, autospec=True, side_effect=_efeito(resposta))
        for sigla, resposta in respostas.items()
    }


def _tabelas(erro: pytest.ExceptionInfo[ColetaParcialError]) -> dict[str, pd.DataFrame]:
    """O ``.resultado`` do erro de ``jus.cpopg``, que é o dicionário de tabelas."""
    return cast("dict[str, pd.DataFrame]", erro.value.resultado)


def _cnj(sigla_e_codigo: tuple[str, str]) -> str:
    segmento, tribunal = sigla_e_codigo
    return f"0000001-00.2024.{segmento}.{tribunal}.0001"


@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
def test_cada_raspador_com_a_consulta_recebe_os_numeros_do_tribunal_dele(metodo):
    roteamento = rotear(jus.scraper, metodo, [_cnj(chave) for chave in TRIBUNAL_DO_SEGMENTO])

    assert set(roteamento.raspadores) == COM_A_CONSULTA[metodo]
    for sigla, raspador in roteamento.raspadores.items():
        assert type(raspador).__name__.upper().startswith(sigla)
    sem = {p.tribunal for p in roteamento.pedidos if p.motivo_falha == "sem_consulta"}
    assert sem == set(TRIBUNAL_DO_SEGMENTO.values()) - COM_A_CONSULTA[metodo]


@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
def test_todo_raspador_que_consulta_entra_no_roteamento(metodo):
    # Um raspador novo com ``cpopg``/``cposg`` precisa do tribunal em TRIBUNAL_DO_SEGMENTO e de PADRAO_DA_CONSULTA.
    for sigla in _SCRAPERS:
        consultar = getattr(classe_da_sigla(sigla), metodo, None)
        if consultar is None or inspect.signature(consultar).return_annotation in {NoReturn, "NoReturn"}:
            continue
        if sigla in {"jusbr", "pdpj"}:  # nacionais, com login: fora do roteamento
            continue
        assert sigla.upper() in COM_A_CONSULTA[metodo], sigla
        assert metodo in getattr(classe_da_sigla(sigla), "PADRAO_DA_CONSULTA", {}), sigla


def test_padrao_da_consulta_so_lista_metodo_que_consulta():
    # O roteamento confia em PADRAO_DA_CONSULTA: o método que só levanta (sem_cpopg, o cpopg do TJBA) fica fora.
    for sigla in _SCRAPERS:
        for metodo in getattr(classe_da_sigla(sigla), "PADRAO_DA_CONSULTA", {}):
            anotacao = inspect.signature(getattr(classe_da_sigla(sigla), metodo)).return_annotation
            assert anotacao not in {NoReturn, "NoReturn"}, f"{sigla}.{metodo}"


def test_numeros_misturados_um_tribunal_por_vez_e_todo_numero_em_processos(mocker):
    mocks = _falsificar(mocker, "cpopg", {"tjsp": _esaj, "trf5": _pje})
    pedidos: list[Any] = [TJSP, TRF5, "abc", TRT2, TJSP_2.replace("-", "").replace(".", ""), TJRS, None, TJSP]

    with pytest.warns(UserWarning, match=r"jus.cpopg\(\): números sem pedido: 2 inválido.*TRT2.*TJRS"):
        res = jus.cpopg(pedidos)

    # Cada tribunal recebe os seus, só com os dígitos, uma vez cada um, sem repetir número.
    assert mocks["tjsp"].call_args.args[1] == ["10001497120248260346", "00006077120118260246"]
    assert mocks["trf5"].call_args.args[1] == ["08001234520234058300"]
    processos = res["processos"]
    assert list(processos.columns[: len(COLUNAS_PROCESSOS) + 1]) == ["tribunal", *COLUNAS_PROCESSOS]
    assert processos[["tribunal", "id_cnj", "motivo_falha"]].to_dict("records") == [
        {"tribunal": "TJSP", "id_cnj": TJSP, "motivo_falha": None},
        {"tribunal": "TRF5", "id_cnj": TRF5, "motivo_falha": None},
        {"tribunal": None, "id_cnj": "abc", "motivo_falha": "entrada_invalida"},
        {"tribunal": "TRT2", "id_cnj": TRT2, "motivo_falha": "sem_consulta"},
        {"tribunal": "TJSP", "id_cnj": TJSP_2, "motivo_falha": None},
        {"tribunal": "TJRS", "id_cnj": TJRS, "motivo_falha": "sem_consulta"},
        {"tribunal": None, "id_cnj": None, "motivo_falha": "entrada_invalida"},
    ]
    assert processos["classe"].tolist()[:2] == ["Procedimento Comum Cível", "EXECUÇÃO FISCAL (1116)"]
    # A coluna que só um tribunal traz fica vazia nos outros.
    assert processos["foro"].tolist()[:2] == ["Foro Central", None]
    assert processos["jurisdicao"].tolist()[:2] == [None, "Recife"]


def test_partes_e_movimentacoes_juntas_na_ordem_dos_pedidos(mocker):
    _falsificar(mocker, "cpopg", {"tjsp": _esaj, "trf5": _pje})

    res = jus.cpopg([TRF5, TJSP])

    assert list(res)[:3] == ["processos", "partes", "movimentacoes"]
    assert {"audiencias", "documentos"} <= set(res)
    partes = res["partes"]
    assert list(partes.columns[: len(COLUNAS_PARTES) + 1]) == ["tribunal", *COLUNAS_PARTES]
    assert partes[["tribunal", "id_cnj", "polo", "tipo", "nome"]].to_dict("records") == [
        {"tribunal": "TRF5", "id_cnj": TRF5, "polo": "ativo", "tipo": "EXEQUENTE", "nome": "UNIÃO"},
        {"tribunal": "TJSP", "id_cnj": TJSP, "polo": None, "tipo": "Autor", "nome": "Fulano"},
    ]
    assert partes["advogados"].tolist() == [
        [{"nome": "Advogado", "oab": "PE12345"}],
        [{"nome": "Advogada Um", "oab": None}],
    ]
    assert partes["documento"].tolist() == ["00.000.000/0001-00", None]
    movimentacoes = res["movimentacoes"]
    assert list(movimentacoes.columns[: len(COLUNAS_MOVIMENTACOES) + 1]) == ["tribunal", *COLUNAS_MOVIMENTACOES]
    assert movimentacoes[["tribunal", "movimento"]].to_dict("records") == [
        {"tribunal": "TRF5", "movimento": "Arquivado"},
        {"tribunal": "TJSP", "movimento": "Conclusos"},
    ]
    assert res["audiencias"]["tribunal"].tolist() == ["TJSP"]


def test_processo_que_a_consulta_nao_mostra_sai_nao_encontrado(mocker):
    def sem_o_processo(cnjs, **_kwargs):
        saida = _pje(cnjs)
        saida.loc[:, ["processo", "classe", "polo_ativo", "movimentacoes"]] = None
        saida["motivo_falha"] = "nao_encontrado"
        return saida

    _falsificar(mocker, "cpopg", {"trf5": sem_o_processo})

    res = jus.cpopg(TRF5)

    assert res["processos"][["id_cnj", "processo", "motivo_falha"]].to_dict("records") == [
        {"id_cnj": TRF5, "processo": None, "motivo_falha": "nao_encontrado"}
    ]
    assert res["partes"].empty
    assert list(res["partes"].columns[: len(COLUNAS_PARTES) + 1]) == ["tribunal", *COLUNAS_PARTES]


def test_tribunal_cujo_metodo_so_levanta_fica_sem_consulta_sem_pedido():
    # O ``cpopg`` do TJBA só levanta (captcha) e o ``cposg`` do TRF5 não existe: chamados, falhariam.
    with pytest.warns(UserWarning, match="TJBA"):
        res = jus.cpopg("0000001-00.2024.8.05.0001")
    with pytest.warns(UserWarning, match="TRF5"):
        res_sg = jus.cposg(TRF5)

    assert res["processos"]["motivo_falha"].tolist() == ["sem_consulta"]
    assert res_sg["processos"][["tribunal", "motivo_falha"]].to_dict("records") == [
        {"tribunal": "TRF5", "motivo_falha": "sem_consulta"}
    ]


def test_falha_de_um_tribunal_nao_descarta_os_outros(mocker):
    _falsificar(mocker, "cpopg", {"tjsp": requests.ConnectionError("caiu"), "trf5": _pje})

    with pytest.raises(ColetaParcialError, match=r"jus.cpopg\(\): falhou TJSP") as erro:
        jus.cpopg([TJSP, TRF5])

    processos = _tabelas(erro)["processos"]
    assert processos[["tribunal", "id_cnj", "motivo_falha"]].to_dict("records") == [
        {"tribunal": "TJSP", "id_cnj": TJSP, "motivo_falha": "conexao"},
        {"tribunal": "TRF5", "id_cnj": TRF5, "motivo_falha": None},
    ]
    assert any("jus.cpopg(): falha no TJSP." in nota for nota in erro.value.falhas[0][2].__notes__)


def test_sem_nenhum_tribunal_que_deu_certo_o_resultado_traz_os_numeros(mocker):
    _falsificar(mocker, "cpopg", {"tjsp": requests.ConnectionError("caiu")})

    with pytest.raises(ColetaParcialError, match=r"nenhum tribunal deu dados a \.resultado") as erro:
        jus.cpopg(TJSP)

    assert _tabelas(erro)["processos"]["motivo_falha"].tolist() == ["conexao"]


def test_item_que_nem_texto_e_sai_entrada_invalida_sem_derrubar_a_juncao(mocker):
    _falsificar(mocker, "cpopg", {"tjsp": _esaj})
    pedidos: list[Any] = [TJSP, ["não", "é", "número"]]

    with pytest.warns(UserWarning, match="1 inválido"):
        res = jus.cpopg(pedidos)

    processos = res["processos"]
    assert processos["motivo_falha"].tolist() == [None, "entrada_invalida"]
    assert processos["pagina"].tolist()[0] == 1


def test_parcial_do_tribunal_que_parou_no_meio_entra_no_resultado(mocker):
    parcial = ColetaParcialError("parou", resultado=_esaj(["10001497120248260346"])["basicos"], falhas=[])
    _falsificar(mocker, "cpopg", {"tjsp": parcial})

    with pytest.raises(ColetaParcialError) as erro:
        jus.cpopg([TJSP, TJSP_2])

    processos = _tabelas(erro)["processos"]
    assert processos[["id_cnj", "classe", "motivo_falha"]].to_dict("records") == [
        {"id_cnj": TJSP, "classe": "Procedimento Comum Cível", "motivo_falha": None},
        # Sem falha conhecida por trás do parcial, o número que não veio é resposta_inesperada.
        {"id_cnj": TJSP_2, "classe": None, "motivo_falha": "resposta_inesperada"},
    ]


def test_retomada_e_diretorio_numa_subpasta_por_tribunal(mocker, tmp_path: Path):
    mocks = _falsificar(mocker, "cpopg", {"tjsp": _esaj, "trf1": _pje})

    jus.cpopg([TJSP, TRF1], retomada=tmp_path / "coleta", download_pecas=True, diretorio=tmp_path / "pecas")

    for sigla, mock in mocks.items():
        assert mock.call_args.kwargs == {
            "retomada": tmp_path / "coleta" / sigla,
            "download_pecas": True,
            "diretorio": tmp_path / "pecas" / sigla,
        }


def test_sem_retomada_nada_alem_dos_numeros(mocker):
    mocks = _falsificar(mocker, "cposg", {"tjsp": lambda cnjs, **_: _pje(cnjs)})

    jus.cposg(TJSP)

    assert mocks["tjsp"].call_args.kwargs == {}


def test_parametro_que_algum_tribunal_nao_tem_recusado_antes_de_qualquer_pedido(mocker):
    mocks = _falsificar(mocker, "cpopg", {"tjsp": _esaj, "trf6": _pje})

    fechados = mocker.patch("juscraper.utils.processos_em_varios.fechar")

    with pytest.raises(ValueError, match=r"download_pecas \(TRF6\); diretorio \(TRF6\).*nenhum pedido"):
        jus.cpopg([TJSP, TRF6], download_pecas=True, diretorio="pecas")

    mocks["tjsp"].assert_not_called()
    # Os raspadores abertos para o roteamento não ficam com a sessão aberta.
    assert [type(chamada.args[0]).__name__ for chamada in fechados.call_args_list] == ["TJSPScraper", "TRF6Scraper"]


@pytest.mark.parametrize("kwargs", [{"download_pecas": True}, {"diretorio": "pecas"}])
def test_download_pecas_e_diretorio_so_juntos(kwargs):
    with pytest.raises(ValueError, match="download_pecas=True exige diretorio"):
        jus.cpopg(TJSP, **kwargs)


@pytest.mark.parametrize("processos", [pd.DataFrame({"cnj": [TJSP]}), {"cnj": TJSP}, b"1", 123])
def test_processos_que_nao_e_numero_nem_colecao(processos):
    with pytest.raises(TypeError, match="'processos' recebe um número CNJ"):
        jus.cpopg(processos)


def test_coluna_de_dataframe_serve_de_lista(mocker):
    mocks = _falsificar(mocker, "cpopg", {"tjsp": _esaj})

    res = jus.cpopg(pd.DataFrame({"cnj": [TJSP, TJSP_2]})["cnj"])

    assert mocks["tjsp"].call_args.args[1] == ["10001497120248260346", "00006077120118260246"]
    assert res["processos"]["id_cnj"].tolist() == [TJSP, TJSP_2]
