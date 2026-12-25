"""Contratos offline do ``vinculos`` do TRF3: a API do PJe dos dois graus, com o 1º grau bloqueado ou não."""
from __future__ import annotations

from datetime import date

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts._pje_api.download import AplicacaoPJe, busca_url
from juscraper.courts.trf3.client import APLICACAO_1G, APLICACAO_2G, BASE_URL_1G, BASE_URL_2G
from tests._helpers import load_sample_bytes, valores_das_linhas
from tests.trf3._api import registrar_dados

pytestmark = pytest.mark.usefixtures("pausas")

COM_APELACAO = "5021122-65.2018.4.03.6100"
AGRAVO = "5026242-75.2026.4.03.0000"
COLUNAS = ["id_cnj", "fonte", "situacao", "classe", "data", "motivo_falha"]
RECURSO = [COM_APELACAO, "cposg", "vinculado", "APELAÇÃO CÍVEL", date(2020, 12, 1), None]


def _bloquear(app: AplicacaoPJe) -> None:
    responses.add(
        responses.GET, busca_url(app.api_url), status=403, content_type="text/html",
        body=load_sample_bytes("trf3", "cpopg/akamai_403.html"), headers={"Server": "AkamaiGHost"},
    )


@responses.activate
def test_processo_de_1o_grau_aponta_o_recurso_de_mesmo_numero():
    registrar_dados(BASE_URL_1G, "cpopg", "normal")
    registrar_dados(BASE_URL_2G, "cposg", "normal")

    df = jus.scraper("trf3").vinculos(COM_APELACAO)

    assert valores_das_linhas(df, COLUNAS) == [[COM_APELACAO, "cpopg", "nao_informado", None, None, None], RECURSO]


@responses.activate
def test_bloqueio_do_1o_grau_nao_impede_o_2o():
    _bloquear(APLICACAO_1G)
    registrar_dados(BASE_URL_2G, "cposg", "normal")

    with pytest.warns(UserWarning, match=rf"^TRF3Scraper\.vinculos: .*{COM_APELACAO} \(cpopg\): bloqueio_anti_bot"):
        df = jus.scraper("trf3").vinculos(COM_APELACAO)

    assert valores_das_linhas(df, COLUNAS) == [
        [COM_APELACAO, "cpopg", "nao_informado", None, None, "bloqueio_anti_bot"], RECURSO,
    ]


@responses.activate
def test_retomada_com_um_grau_bloqueado_sobe_o_parcial_com_os_dois(tmp_path):
    _bloquear(APLICACAO_1G)
    registrar_dados(BASE_URL_2G, "cposg", "normal")
    registrar_dados(BASE_URL_2G, "cposg", "pagina_unica")

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("trf3").vinculos([COM_APELACAO, AGRAVO], retomada=tmp_path)

    assert len(erro.value.falhas) == 1
    linhas = valores_das_linhas(erro.value.resultado, COLUNAS)
    assert RECURSO in linhas
    assert [AGRAVO, "cposg", "nao_informado", None, None, None] in linhas
    assert [COM_APELACAO, "cpopg", "nao_informado", None, None, "bloqueio_anti_bot"] in linhas


@responses.activate
def test_retomada_com_os_dois_graus_bloqueados_diz_as_duas_falhas(tmp_path):
    _bloquear(APLICACAO_1G)
    _bloquear(APLICACAO_2G)

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("trf3").vinculos([COM_APELACAO, AGRAVO], retomada=tmp_path)

    assert len(erro.value.falhas) == 2
    assert "cpopg" in "".join(erro.value.__notes__)
    assert erro.value.resultado["fonte"].tolist().count("cpopg") >= 1
