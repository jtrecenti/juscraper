"""Contratos offline do ``TRF3Scraper.cposg`` (consulta pública de 2º grau).

Mesma API do 1º grau, em ``pje2g-consultapublica.trf3.jus.br``. Os samples
vêm de ``tests/fixtures/capture/trf3.py``.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
import responses
from responses import matchers

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError
from juscraper.courts._pje_api.download import busca_url
from juscraper.courts._pje_api.parse import COLUNAS_DETALHE
from juscraper.courts.trf3.client import BASE_URL_1G, BASE_URL_2G
from juscraper.courts.trf3.schemas import OutputCposgTRF3
from tests._helpers import urls_enviadas
from tests.trf3._api import carregar, registrar_busca, registrar_processo

pytestmark = pytest.mark.usefixtures("pausas")

CNJ_APELACAO = "50211226520184036100"
CNJ_AGRAVO = "50262427520264030000"
CNJ_SO_NO_1G = "50035362120254036342"


@responses.activate
def test_cposg_traz_recurso_de_2o_grau_com_turma() -> None:
    """Apelação com movimentações em 3 páginas; ``orgao_julgador_colegiado`` traz a turma."""
    paginas = registrar_processo(BASE_URL_2G, "cposg", "normal")
    df = jus.scraper("trf3", sleep_time=0).cposg("5021122-65.2018.4.03.6100")

    assert len(df) == 1
    row = df.iloc[0]
    assert row["id_cnj"] == CNJ_APELACAO
    assert row["processo"] == "5021122-65.2018.4.03.6100"
    assert row["classe"] == "APELAÇÃO CÍVEL (198)"
    assert row["orgao_julgador_colegiado"] == "4ª Turma"
    assert row["orgao_julgador"] == "Gab. 13 - DES. FED. MONICA NOBRE"
    assert row["data_distribuicao"] == date(2020, 12, 1)
    assert row["polo_ativo"][0]["tipo"] == "APELANTE"
    total = carregar("cposg", "normal_movimentacoes_page_0.json")["pageInfo"]["count"]
    assert len(row["movimentacoes"]) == total > 15
    OutputCposgTRF3.model_validate(row.to_dict())
    assert len(responses.calls) == 2 + paginas
    assert all(url.startswith(BASE_URL_2G) for url in urls_enviadas())


@responses.activate
def test_cposg_pagina_unica_com_polo_passivo_em_erro() -> None:
    """Agravo com tudo numa página; o ``poloPassivo`` que a API responde 500 sai ``None``, com o motivo."""
    paginas = registrar_processo(BASE_URL_2G, "cposg", "pagina_unica")
    with pytest.warns(UserWarning, match="retry_esgotado_500"):
        df = jus.scraper("trf3", sleep_time=0).cposg(CNJ_AGRAVO)

    row = df.iloc[0]
    assert row["classe"] == "AGRAVO DE INSTRUMENTO (202)"
    assert row["motivo_falha"] == "retry_esgotado_500"
    assert row["polo_passivo"] is None
    assert len(row["movimentacoes"]) == 10
    assert len(row["documentos"]) == 1
    # Uma página por recurso com sample + as 4 tentativas no poloPassivo.
    assert len(responses.calls) == 2 + paginas + 4


@responses.activate
def test_cposg_sem_resultado_no_2o_grau() -> None:
    """Processo que só existe no 1º grau vira linha só com ``id_cnj`` e ``nao_encontrado`` no ``cposg``."""
    registrar_busca(BASE_URL_2G, "cposg", "sem_resultado", "5003536-21.2025.4.03.6342")
    with pytest.warns(UserWarning, match=rf"^TRF3Scraper\.cposg: .*{CNJ_SO_NO_1G}: nao_encontrado"):
        df = jus.scraper("trf3", sleep_time=0).cposg(CNJ_SO_NO_1G)

    assert list(df.columns) == ["id_cnj", *COLUNAS_DETALHE, "motivo_falha"]
    assert df.iloc[0]["id_cnj"] == CNJ_SO_NO_1G
    assert df.iloc[0]["motivo_falha"] == "nao_encontrado"
    assert not any(url.startswith(BASE_URL_1G) for url in urls_enviadas())


@responses.activate
def test_cposg_download_e_parse_separados() -> None:
    """``cposg_download`` consulta o host de 2º grau; ``cposg_parse`` monta o DataFrame."""
    registrar_processo(BASE_URL_2G, "cposg", "normal")
    scraper = jus.scraper("trf3", sleep_time=0)
    brutos = scraper.cposg_download(CNJ_APELACAO)
    df = scraper.cposg_parse(brutos, [CNJ_APELACAO])

    assert isinstance(df, pd.DataFrame)
    assert df.iloc[0]["orgao_julgador_colegiado"] == "4ª Turma"


def test_cposg_rejeita_kwarg_desconhecido() -> None:
    """Kwarg desconhecido vira ``TypeError`` com o nome do método."""
    scraper = jus.scraper("trf3", sleep_time=0)
    with pytest.raises(TypeError, match=r"cposg got unexpected keyword"):
        scraper.cposg(CNJ_APELACAO, grau=2)


@responses.activate
def test_cposg_dois_processos_com_o_mesmo_numero_consulta_o_primeiro_e_avisa(tmp_path) -> None:
    """Com dois processos do número pedido, o primeiro é consultado, e o aviso diz quantos são, com e sem pasta."""
    busca = carregar("cposg", "normal_busca.json")
    busca["result"].append({**busca["result"][0], "idProcesso": "tokenDoSegundoProcesso"})
    trf3 = jus.scraper("trf3", sleep_time=0)
    mensagem = r"^TRF3Scraper\.cposg: .*mesmo número \(5021122-65\.2018\.4\.03\.6100: 2 processos\)\. Só o primeiro"
    for pasta in (None, tmp_path):
        # Registrada antes da busca do cenário, é a que o ``responses`` devolve.
        responses.reset()
        responses.add(responses.GET, busca_url(BASE_URL_2G), json=busca)
        registrar_processo(BASE_URL_2G, "cposg", "normal")
        with pytest.warns(UserWarning, match=mensagem) as avisos:
            df = trf3.cposg(CNJ_APELACAO, retomada=pasta)

        assert len(avisos) == 1
        assert df.iloc[0]["classe"] == "APELAÇÃO CÍVEL (198)"
        assert not any("tokenDoSegundoProcesso" in url for url in urls_enviadas())


@responses.activate
def test_cposg_dois_processos_no_lote_que_para_saem_numa_nota_do_erro(tmp_path) -> None:
    """A retomada não consulta de novo o número já gravado: sem a nota, o aviso dele se perderia."""
    busca = carregar("cposg", "normal_busca.json")
    busca["result"].append({**busca["result"][0], "idProcesso": "tokenDoSegundoProcesso"})
    responses.add(responses.GET, busca_url(BASE_URL_2G), json=busca)
    registrar_processo(BASE_URL_2G, "cposg", "normal")
    bloqueio = BotChallengeBlockedError("TRF3", "https://example.test", bot_manager="Akamai")
    responses.add(
        responses.GET,
        busca_url(BASE_URL_2G),
        body=bloqueio,
        match=[matchers.query_param_matcher({"numeroProcesso": "5003536-21.2025.4.03.6342"}, strict_match=False)],
    )

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("trf3", sleep_time=0).cposg([CNJ_APELACAO, CNJ_SO_NO_1G, CNJ_AGRAVO], retomada=tmp_path)

    assert "(5021122-65.2018.4.03.6100: 2 processos)" in "".join(erro.value.__notes__)


@responses.activate
def test_cposg_busca_com_um_processo_do_numero_nao_avisa(recwarn) -> None:
    """O aviso do descarte só sai com dois processos do mesmo número."""
    registrar_processo(BASE_URL_2G, "cposg", "normal")

    df = jus.scraper("trf3", sleep_time=0).cposg(CNJ_APELACAO)

    assert df.iloc[0]["classe"] == "APELAÇÃO CÍVEL (198)"
    assert not recwarn.list
