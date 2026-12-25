"""Contratos offline do ``vinculos`` do TRF1: a busca e o ``/dados`` da API do PJe, nos dois graus."""
from __future__ import annotations

from datetime import date

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ExtraAusenteError, PastaRecusadaError
from juscraper.courts._pje_api.download import busca_url
from juscraper.courts.trf1.client import APLICACAO_1G, APLICACAO_2G
from juscraper.schemas import OutputVinculos
from tests import _pje_api
from tests._helpers import urls_enviadas, valores_das_linhas
from tests.trf1._cposg_contract import SAMPLES as SAMPLES_2G

pytestmark = pytest.mark.usefixtures("pausas")

SAMPLES_1G = SAMPLES_2G.parent / "cpopg"
COM_APELACAO = "1008828-35.2021.4.01.3502"
DERIVADO, PRINCIPAL = "1014683-55.2022.4.01.3600", "1007839-60.2020.4.01.3600"
AGRAVO = "1045907-05.2026.4.01.0000"
RESPOSTA = ["id_cnj", "fonte", "situacao", "sentido", "processo_vinculado", "motivo_falha"]


def _sem_o_processo(app, numero: str) -> None:
    """A busca de ``numero`` sem resultado na aplicação ``app``."""
    _pje_api.registrar_busca(app, SAMPLES_1G, "sem_resultado", numero)


@responses.activate
def test_processo_de_1o_grau_aponta_o_recurso_de_mesmo_numero():
    _pje_api.registrar_dados(APLICACAO_1G, SAMPLES_1G, "normal")
    _pje_api.registrar_dados(APLICACAO_2G, SAMPLES_2G, "normal")

    df = jus.scraper("trf1").vinculos(COM_APELACAO)

    assert list(df.columns) == list(OutputVinculos.model_fields)
    # O "processo referência" da apelação é o próprio número, e não vira vínculo.
    assert valores_das_linhas(df, list(df.columns)) == [
        [COM_APELACAO, "TRF1", "cpopg", "nao_informado", *[None] * 8],
        [
            COM_APELACAO, "TRF1", "cposg", "vinculado", "derivado", "recurso", COM_APELACAO, None, "APELAÇÃO CÍVEL",
            "Resultado da busca pelo número", date(2023, 11, 29), None,
        ],
    ]
    assert len(responses.calls) == 4


@responses.activate
def test_derivado_volta_ao_principal():
    _pje_api.registrar_dados(APLICACAO_1G, SAMPLES_1G, "derivado")
    _sem_o_processo(APLICACAO_2G, DERIVADO)

    df = jus.scraper("trf1").vinculos(DERIVADO)

    assert valores_das_linhas(df, [*RESPOSTA, "relacao"]) == [
        [DERIVADO, "cpopg", "vinculado", "principal", PRINCIPAL, None, "Processo referência"],
        [DERIVADO, "cposg", "nao_informado", None, None, "nao_encontrado", None],
    ]


@responses.activate
def test_agravo_que_comecou_no_tribunal_nao_e_recurso_dele_mesmo():
    _sem_o_processo(APLICACAO_1G, AGRAVO)
    _pje_api.registrar_dados(APLICACAO_2G, SAMPLES_2G, "pagina_unica")

    df = jus.scraper("trf1").vinculos(AGRAVO)

    assert valores_das_linhas(df, RESPOSTA) == [
        [AGRAVO, "cpopg", "nao_informado", None, None, "nao_encontrado"],
        [AGRAVO, "cposg", "nao_informado", None, None, None],
    ]


@responses.activate
def test_numero_fora_dos_dois_graus_avisa_uma_vez():
    _sem_o_processo(APLICACAO_1G, AGRAVO)
    _sem_o_processo(APLICACAO_2G, AGRAVO)

    with pytest.warns(UserWarning, match=r"^TRF1Scraper\.vinculos: .*segredo de justiça") as avisos:
        df = jus.scraper("trf1").vinculos(AGRAVO)

    assert valores_das_linhas(df, ["fonte", "situacao", "motivo_falha"]) == [
        [fonte, "nao_informado", "nao_encontrado"] for fonte in ("cpopg", "cposg")
    ]
    (aviso,) = [str(a.message) for a in avisos]
    assert aviso.count(AGRAVO) == 1


def test_dois_recursos_da_mesma_classe_e_numero_saem_os_dois(mocker):
    """A apelação da sentença anulada e a da nova: a API só as separa pela data."""
    normal = _pje_api.bruto_do_cenario(SAMPLES_2G, "normal")
    nova = {**normal, "dados": {"result": {**normal["dados"]["result"], "dataDistribuicao": "2025-02-03T10:00:00"}}}
    mocker.patch(
        "juscraper.courts._pje_api.base.baixar_dados_do_numero",
        side_effect=lambda _fn, app, _numero, **_kw: [normal, nova] if app is APLICACAO_2G else [],
    )

    df = jus.scraper("trf1").vinculos(COM_APELACAO)

    assert df["data"].tolist()[1:] == [date(2023, 11, 29), date(2025, 2, 3)]


def test_sem_o_extra_tls_nada_e_pedido_ao_1o_grau(mocker):
    pedidos = []

    def baixar(_fn, app, _numero, **_kw):
        pedidos.append(app)
        raise ExtraAusenteError("curl_cffi", "tls", uso="consultar o 2º grau")

    mocker.patch("juscraper.courts._pje_api.base.baixar_dados_do_numero", side_effect=baixar)

    with pytest.raises(ExtraAusenteError):
        jus.scraper("trf1").vinculos([COM_APELACAO, DERIVADO])

    assert pedidos == [APLICACAO_2G]


@pytest.mark.parametrize("com_retomada", [False, True], ids=["memoria", "retomada"])
@responses.activate
def test_falha_de_um_grau_mantem_as_linhas_do_outro(com_retomada, tmp_path):
    _pje_api.registrar_dados(APLICACAO_1G, SAMPLES_1G, "derivado")
    _pje_api.registrar_dados(APLICACAO_1G, SAMPLES_1G, "normal")
    _pje_api.registrar_dados(APLICACAO_2G, SAMPLES_2G, "normal")
    _sem_a_lista = responses.add(
        responses.GET, busca_url(APLICACAO_2G.api_url), json={"result": None},
        match=[responses.matchers.query_param_matcher({"page": "0", "numeroProcesso": DERIVADO})],
    )
    trf1 = jus.scraper("trf1")
    opcoes = {"retomada": tmp_path} if com_retomada else {}
    pedidos = ["123", DERIVADO, COM_APELACAO, DERIVADO]

    with pytest.warns(UserWarning, match=r"^TRF1Scraper\.vinculos: ") as avisos:
        df = trf1.vinculos(pedidos, **opcoes)

    esperado = [
        ["123", "cpopg", "nao_informado", None, None, "entrada_invalida"],
        ["123", "cposg", "nao_informado", None, None, "entrada_invalida"],
        [DERIVADO, "cpopg", "vinculado", "principal", PRINCIPAL, None],
        [DERIVADO, "cposg", "nao_informado", None, None, "resposta_inesperada"],
        [COM_APELACAO, "cpopg", "nao_informado", None, None, None],
        [COM_APELACAO, "cposg", "vinculado", "derivado", COM_APELACAO, None],
    ]
    assert valores_das_linhas(df, RESPOSTA) == esperado
    (aviso,) = [str(a.message) for a in avisos]
    assert "123: entrada_invalida" in aviso
    assert f"{DERIVADO} (cposg): resposta_inesperada" in aviso
    if not com_retomada:
        return

    assert sorted(p.name for p in tmp_path.iterdir()) == ["cpopg", "cposg"]
    responses.remove(_sem_a_lista)
    _sem_o_processo(APLICACAO_2G, DERIVADO)
    responses.calls.reset()
    with pytest.warns(UserWarning, match="123: entrada_invalida"):
        df = trf1.vinculos(pedidos, retomada=tmp_path)
    assert valores_das_linhas(df, RESPOSTA) == [*esperado[:3], [*esperado[3][:-1], "nao_encontrado"], *esperado[4:]]
    assert len(urls_enviadas()) == 1  # só a busca que tinha falhado


@responses.activate
def test_pasta_de_outra_coleta_e_recusada_sem_pedido(tmp_path):
    _pje_api.registrar_processo(APLICACAO_1G, SAMPLES_1G, "normal")
    trf1 = jus.scraper("trf1")
    trf1.cpopg([COM_APELACAO], retomada=tmp_path)
    responses.calls.reset()

    with pytest.raises(PastaRecusadaError, match="guarda outra coleta"):
        trf1.vinculos(COM_APELACAO, retomada=tmp_path)

    assert not responses.calls


def test_numero_vazio_e_numero_invalido_saem_nos_dois_graus():
    pedidos: list = [None, "123", "", float("nan")]
    with pytest.warns(UserWarning, match="entrada_invalida"):
        df = jus.scraper("trf1").vinculos(pedidos)

    assert set(df["motivo_falha"]) == {"entrada_invalida"}
    assert set(df["fonte"][df["id_cnj"] == "123"]) == {"cpopg", "cposg"}


def test_lote_vazio_nao_pede_nada():
    df = jus.scraper("trf1").vinculos([])

    assert df.empty
    assert list(df.columns) == list(OutputVinculos.model_fields)
