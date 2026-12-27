"""Os números da Justiça Federal de Minas do tempo do TRF1 (``4.01.38xx``), que foram quase todos ao TRF6 (#1470)."""
from __future__ import annotations

import re
import warnings
from collections.abc import Iterator
from typing import Any

import pandas as pd
import pytest
import requests

import juscraper as jus
from juscraper.common.cnj import clean_cnj, format_cnj, tribunais_do_cnj, tribunal_do_cnj
from juscraper.core.exceptions import ColetaParcialError, ProcessoEmOutroTribunalWarning
from juscraper.courts.trf1.exceptions import ProcessosDeMinasNoTRF6Warning
from juscraper.courts.trf6.client import TRF6Scraper
from juscraper.utils.consulta_padrao import padronizar_pje
from juscraper.utils.vinculos import linha_sem_informacao, tabela_de_vinculos
from tests._helpers import falsificar_metodo

pytestmark = [
    pytest.mark.usefixtures("pausas"),
    # O aviso do repasse sai em quase todo teste daqui; o texto dele tem o seu.
    pytest.mark.filterwarnings("ignore::juscraper.core.exceptions.ProcessoEmOutroTribunalWarning"),
]

NO_TRF6 = "0000963-15.2016.4.01.3805"
SO_NO_TRF1 = "1008714-38.2022.4.01.3801"
DE_GOIAS = "1008828-35.2021.4.01.3502"


def _tabela(cnjs: list[str], motivo: Any = None) -> pd.DataFrame:
    """Uma linha por CNJ; o processo só vem sem ``motivo``."""
    vazio = [None] * len(cnjs)
    return pd.DataFrame({
        "id_cnj": cnjs,
        "processo": vazio if motivo else [format_cnj(cnj) for cnj in cnjs],
        "polo_ativo": vazio, "polo_passivo": vazio, "movimentacoes": vazio, "documentos": vazio,
        "motivo_falha": [motivo] * len(cnjs),
    })


def _trf1(cnjs: list[str], **_kwargs: object) -> pd.DataFrame:
    return _tabela(cnjs)


def _trf6(cnjs: list[str], **_kwargs: object) -> pd.DataFrame:
    tem = [cnj for cnj in cnjs if cnj == clean_cnj(NO_TRF6)]
    return pd.concat([_tabela(tem), _tabela([c for c in cnjs if c not in tem], "nao_encontrado")], ignore_index=True)


@pytest.fixture(autouse=True)
def _formato_do_trf6(mocker) -> None:
    """O TRF6 falso devolve a tabela do PJe, e não a do eproc: aqui só importa o caminho dos números."""
    mocker.patch.dict(TRF6Scraper.PADRAO_DA_CONSULTA, {"cpopg": padronizar_pje})


@pytest.mark.parametrize(
    ("numero", "tribunais"),
    [
        (NO_TRF6, ("TRF6", "TRF1")),
        (clean_cnj(NO_TRF6), ("TRF6", "TRF1")),
        (DE_GOIAS, ("TRF1",)),
        ("1005229-55.2023.4.06.3801", ("TRF6",)),
        # A unidade 38xx de outro tribunal, e o processo que começou no 2º grau, que não diz o estado.
        ("0000001-00.2024.8.26.3801", ("TJSP",)),
        ("0000001-00.2020.4.01.0000", ("TRF1",)),
        ("abc", ()),
        (None, ()),
    ],
)
def test_tribunais_que_podem_ter_o_processo(numero: object, tribunais: tuple[str, ...]) -> None:
    assert tribunais_do_cnj(numero) == tribunais


def test_tribunal_do_cnj_continua_dizendo_o_que_o_numero_diz() -> None:
    assert tribunal_do_cnj(NO_TRF6) == "TRF1"


def test_cpopg_vai_ao_trf6_e_so_o_que_ele_nao_tem_volta_ao_trf1(mocker, tmp_path) -> None:
    mocks = falsificar_metodo(mocker, "cpopg", {"trf1": _trf1, "trf6": _trf6})

    processos = jus.cpopg([SO_NO_TRF1, DE_GOIAS, NO_TRF6], retomada=tmp_path)["processos"]

    assert processos[["tribunal", "id_cnj", "motivo_falha"]].to_dict("records") == [
        {"tribunal": "TRF1", "id_cnj": SO_NO_TRF1, "motivo_falha": None},
        {"tribunal": "TRF1", "id_cnj": DE_GOIAS, "motivo_falha": None},
        {"tribunal": "TRF6", "id_cnj": NO_TRF6, "motivo_falha": None},
    ]
    assert mocks["trf6"].call_args.args[1] == [clean_cnj(SO_NO_TRF1), clean_cnj(NO_TRF6)]
    pedidos = [(c.args[1], c.kwargs["retomada"].name) for c in mocks["trf1"].call_args_list]
    assert len({id(c.args[0]) for c in mocks["trf1"].call_args_list}) == 1
    assert pedidos[0] == ([clean_cnj(DE_GOIAS)], "trf1")
    assert pedidos[1][0] == [clean_cnj(SO_NO_TRF1)]
    assert pedidos[1][1].startswith("trf1-repasse-")


def test_cpopg_sem_ausente_no_trf6_nao_pede_nada_ao_trf1(mocker) -> None:
    mocks = falsificar_metodo(mocker, "cpopg", {"trf1": _trf1, "trf6": _trf6})
    assert jus.cpopg(NO_TRF6)["processos"]["tribunal"].tolist() == ["TRF6"]
    mocks["trf1"].assert_not_called()


def test_repasse_troca_o_aviso_do_trf1_pelo_de_copia_parada(mocker) -> None:
    def trf1_que_avisa(cnjs: list[str], **_kwargs: object) -> pd.DataFrame:
        warnings.warn("consulte antes o TRF6", ProcessosDeMinasNoTRF6Warning, stacklevel=1)
        return _tabela(cnjs)

    falsificar_metodo(mocker, "cpopg", {"trf1": trf1_que_avisa, "trf6": _trf6})
    with pytest.warns(ProcessoEmOutroTribunalWarning) as avisos:
        assert jus.cpopg(SO_NO_TRF1)["processos"]["tribunal"].tolist() == ["TRF1"]
    (aviso,) = avisos
    assert f"1 número(s) que o TRF6 não mostrou foram procurados no TRF1: {SO_NO_TRF1}" in str(aviso.message)


def test_download_pecas_recusado_diz_que_o_numero_vai_ao_trf6(tmp_path) -> None:
    with pytest.raises(ValueError, match=rf'{re.escape(NO_TRF6)} vai antes ao TRF6.*jus\.scraper\("trf1"\)'):
        jus.cpopg(NO_TRF6, download_pecas=True, diretorio=tmp_path)


def test_pausa_entre_os_numeros_do_trf1_e_os_do_repasse(mocker, pausas) -> None:
    falsificar_metodo(mocker, "cpopg", {"trf1": _trf1, "trf6": _trf6})
    jus.cpopg([DE_GOIAS, SO_NO_TRF1])
    assert pausas == [1.0]


def test_erro_nao_diz_que_o_trf1_falhou_e_veio_completo(mocker) -> None:
    respostas: Iterator[pd.DataFrame | Exception] = iter(
        [_tabela([clean_cnj(DE_GOIAS)]), requests.ConnectionError("caiu")]
    )

    def trf1(_cnjs: list[str], **_kwargs: object) -> pd.DataFrame:
        resposta = next(respostas)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    falsificar_metodo(mocker, "cpopg", {"trf1": trf1, "trf6": _trf6})
    with pytest.raises(ColetaParcialError, match=r"falhou TRF1.* completos: TRF6 e o parcial de TRF1") as erro:
        jus.cpopg([DE_GOIAS, SO_NO_TRF1])
    resultado: Any = erro.value.resultado
    assert resultado["processos"]["motivo_falha"].tolist() == [None, "conexao"]


def test_falha_no_repasse_sai_com_o_motivo_e_mantem_o_que_o_trf6_trouxe(mocker) -> None:
    falsificar_metodo(mocker, "cpopg", {"trf1": requests.ConnectionError("caiu"), "trf6": _trf6})

    with pytest.raises(ColetaParcialError, match="falhou TRF1") as erro:
        jus.cpopg([NO_TRF6, SO_NO_TRF1])

    resultado: Any = erro.value.resultado
    assert resultado["processos"][["tribunal", "motivo_falha"]].to_dict("records") == [
        {"tribunal": "TRF6", "motivo_falha": None},
        {"tribunal": "TRF1", "motivo_falha": "conexao"},
    ]


def test_bloqueio_do_trf1_nao_e_seguido_de_outra_consulta_a_ele(mocker) -> None:
    def trf1(cnjs: list[str], **_kwargs: object) -> pd.DataFrame:
        return _tabela(cnjs, "bloqueio_anti_bot")

    mocks = falsificar_metodo(mocker, "cpopg", {"trf1": trf1, "trf6": _trf6})

    processos = jus.cpopg([DE_GOIAS, SO_NO_TRF1])["processos"]

    assert mocks["trf1"].call_count == 1
    assert processos[["tribunal", "id_cnj", "motivo_falha"]].to_dict("records") == [
        {"tribunal": "TRF1", "id_cnj": DE_GOIAS, "motivo_falha": "bloqueio_anti_bot"},
        {"tribunal": "TRF1", "id_cnj": SO_NO_TRF1, "motivo_falha": "bloqueio_anti_bot"},
    ]


def test_repeticao_so_pede_ao_trf1_o_numero_novo_do_repasse(mocker, tmp_path) -> None:
    """O número que falhou no TRF6 e depois não é achado lá não faz repetir os que o TRF1 já respondeu."""
    outro = "1006805-03.2018.4.01.3800"
    do_outro = iter(["captcha_esgotado", "nao_encontrado"])

    def trf6(cnjs: list[str], **_kwargs: object) -> pd.DataFrame:
        assert cnjs == [clean_cnj(SO_NO_TRF1), clean_cnj(outro)]
        return pd.concat([_tabela(cnjs[:1], "nao_encontrado"), _tabela(cnjs[1:], next(do_outro))], ignore_index=True)

    mocks = falsificar_metodo(mocker, "cpopg", {"trf1": _trf1, "trf6": trf6})
    primeira = jus.cpopg([SO_NO_TRF1, outro], retomada=tmp_path)["processos"]
    assert primeira["motivo_falha"].tolist() == [None, "captcha_esgotado"]
    mocks["trf1"].reset_mock()
    processos = jus.cpopg([SO_NO_TRF1, outro], retomada=tmp_path)["processos"]

    pastas = [(c.args[1], c.kwargs["retomada"].name) for c in mocks["trf1"].call_args_list]
    assert [cnjs for cnjs, _ in pastas] == [[clean_cnj(SO_NO_TRF1)], [clean_cnj(outro)]]
    assert (tmp_path / "trf1-repasse.json").exists()
    assert processos["id_cnj"].tolist() == [SO_NO_TRF1, outro]
    assert processos["motivo_falha"].tolist() == [None, None]


def test_falha_no_trf6_nao_vira_consulta_ao_trf1(mocker) -> None:
    """O TRF6 que não respondeu não disse que não tem o processo: a cópia parada do TRF1 enganaria."""
    mocks = falsificar_metodo(mocker, "cpopg", {"trf1": _trf1, "trf6": requests.ConnectionError("caiu")})
    with pytest.raises(ColetaParcialError, match="falhou TRF6"):
        jus.cpopg(NO_TRF6)
    mocks["trf1"].assert_not_called()


def test_vinculos_do_que_o_trf6_nao_tem_vem_do_trf1(mocker) -> None:
    def vinculos(sigla: str, motivo: str | None):
        def falso(cnjs: list[str], **_kwargs: object) -> pd.DataFrame:
            return tabela_de_vinculos([
                linha_sem_informacao({"id_cnj": format_cnj(c), "tribunal": sigla, "fonte": "cpopg"}, motivo)
                for c in cnjs
            ])
        return falso

    falsificar_metodo(
        mocker, "vinculos", {"trf1": vinculos("TRF1", None), "trf6": vinculos("TRF6", "nao_encontrado")}
    )

    df = jus.vinculos(SO_NO_TRF1)

    assert df[["tribunal", "id_cnj", "motivo_falha"]].to_dict("records") == [
        {"tribunal": "TRF1", "id_cnj": SO_NO_TRF1, "motivo_falha": None}
    ]


def test_cposg_vai_ao_trf1_sem_dizer_que_o_trf6_ficou_sem_consulta(mocker) -> None:
    falsificar_metodo(mocker, "cposg", {"trf1": _trf1})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert jus.cposg(NO_TRF6)["processos"]["tribunal"].tolist() == ["TRF1"]


@pytest.mark.parametrize("metodo", ["cpopg", "cposg", "cpopg_download", "vinculos"])
def test_trf1_avisa_dos_numeros_de_minas(mocker, metodo: str) -> None:
    trf1 = jus.scraper("trf1")
    mocker.patch.object(trf1, "_request_with_retry", side_effect=requests.ConnectionError("fora do ar"))
    with (
        pytest.warns(UserWarning, match="conexao"),
        pytest.warns(ProcessosDeMinasNoTRF6Warning, match=rf"^TRF1Scraper\.{metodo}: 1 de 2 número\(s\)"),
    ):
        getattr(trf1, metodo)([NO_TRF6, DE_GOIAS])
