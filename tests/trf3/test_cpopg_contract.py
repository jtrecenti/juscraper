"""Contratos offline do ``TRF3Scraper.cpopg`` (API JSON da consulta pública).

A camada HTTP é simulada com ``responses`` a partir dos samples gravados por
``tests/fixtures/capture/trf3.py``. Os matchers conferem o número buscado, o
parâmetro ``page`` de cada página e o cabeçalho ``x-pagina-origem``.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pandas as pd
import pytest
import requests
import responses
from responses import matchers

import juscraper as jus
from juscraper.core.exceptions import BloqueioAntiBotWarning
from juscraper.courts._pje_api import base as client
from juscraper.courts._pje_api.download import busca_url, guarda_anti_bot, recurso_url
from juscraper.courts._pje_api.parse import COLUNAS_DETALHE
from juscraper.courts.trf3.client import BASE_URL_1G, BASE_URL_2G
from juscraper.courts.trf3.schemas import OutputCpopgTRF3
from tests._helpers import (
    AKAMAI_ACCESS_DENIED,
    AKAMAI_SENSOR_403,
    assert_unknown_kwarg_raises,
    relogio_do_intervalo,
    resposta_falsa,
    timeout_enviado,
    urls_enviadas,
)
from tests.trf3._api import (
    carregar,
    id_processo_do_cenario,
    itens_do_cenario,
    paginas_do_cenario,
    registrar_busca,
    registrar_processo,
)

pytestmark = pytest.mark.usefixtures("pausas")

COLUNAS = {
    "id_cnj",
    "processo",
    "classe",
    "assunto",
    "data_distribuicao",
    "orgao_julgador",
    "orgao_julgador_colegiado",
    "jurisdicao",
    "endereco_orgao",
    "polo_ativo",
    "polo_passivo",
    "outros_interessados",
    "movimentacoes",
    "documentos",
}
CNJ_PAGINADO = "50035362120254036342"
CNJ_SEM_RESULTADO = "00000000020994030000"


def _row_sem_dados(row: pd.Series) -> bool:
    return all(pd.isna(row.get(col)) for col in COLUNAS - {"id_cnj"})


def _linha_so_com_id_cnj(df: pd.DataFrame, motivo: str | None) -> None:
    """Uma linha com as colunas do detalhe vazias (#442) e o ``motivo_falha`` esperado."""
    assert list(df.columns) == ["id_cnj", *COLUNAS_DETALHE, "motivo_falha"]
    assert _row_sem_dados(df.iloc[0])
    assert df.iloc[0]["motivo_falha"] == motivo


@responses.activate
def test_cpopg_paginado_traz_todas_as_paginas_e_colunas() -> None:
    """Movimentações em 5 páginas viram uma lista só, com as colunas do portal antigo."""
    paginas = registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    df = jus.scraper("trf3", sleep_time=0).cpopg("5003536-21.2025.4.03.6342")

    assert len(df) == 1
    assert set(df.columns) >= COLUNAS | {"motivo_falha"}
    assert df.columns[0] == "id_cnj"
    row = df.iloc[0]
    assert row["id_cnj"] == CNJ_PAGINADO
    assert row["motivo_falha"] is None
    assert row["processo"] == "5003536-21.2025.4.03.6342"
    assert row["classe"] == "PROCEDIMENTO DO JUIZADO ESPECIAL CÍVEL (436)"
    assert row["data_distribuicao"] == date(2025, 9, 24)
    assert row["orgao_julgador"] == "1ª Vara Gabinete JEF de Barueri"
    assert row["orgao_julgador_colegiado"] is None  # "" na API

    movs = row["movimentacoes"]
    total = carregar("cpopg", "paginado_movimentacoes_page_0.json")["pageInfo"]["count"]
    assert len(movs) == total == len(itens_do_cenario("cpopg", "paginado", "movimentacoes"))
    assert set(movs[0]) == {"data", "data_hora", "descricao", "documento"}
    assert movs[0]["data"] == date(2026, 9, 24)
    assert movs[0]["data_hora"] == datetime.fromisoformat("2026-09-24T11:38:16")

    autor = row["polo_ativo"][0]
    assert autor["nome"] == "Parte Ficticia 1"
    assert autor["tipo"] == "AUTOR"
    assert autor["participante"].startswith("Parte Ficticia 1")
    assert autor["situacao"] == "Ativo"
    assert row["polo_passivo"][0]["procuradoria"] == "Procuradoria-Regional Federal da 3ª Região"
    assert row["outros_interessados"][0]["tipo"] == "FISCAL DA LEI"

    doc = row["documentos"][0]
    assert doc["data"] == date(2026, 9, 22)
    assert doc["data_hora"] == datetime.fromisoformat("2026-09-22T13:33:36")
    assert doc["descricao"] == "SENTENÇA (SENTENÇA)"
    assert doc["binario"] is False
    assert doc["id"] == carregar("cpopg", "paginado_documentos_page_0.json")["result"][0]["id"]

    OutputCpopgTRF3.model_validate(row.to_dict())
    # Cada página registrada foi pedida exatamente uma vez: busca + dados + páginas.
    assert len(responses.calls) == 2 + paginas


@responses.activate
def test_cpopg_sleep_time_entre_cnjs_e_entre_paginas_dos_recursos(mocker) -> None:
    """O ``sleep_time`` do construtor espaça os CNJs do lote e as páginas do mesmo recurso.

    Dois processos: 7 pausas nas 8 páginas de movimentações do ``normal``, 1
    entre os CNJs e 4 nas 5 do ``paginado``.
    """
    pausas = relogio_do_intervalo(mocker)
    for cenario in ("normal", "paginado"):
        registrar_processo(BASE_URL_1G, "cpopg", cenario)

    df = jus.scraper("trf3", sleep_time=0.25).cpopg(["50211226520184036100", CNJ_PAGINADO])

    assert df["motivo_falha"].isna().all()
    assert pausas == [0.25] * (7 + 1 + 4)


@responses.activate
def test_cpopg_recurso_vazio_vira_lista_vazia_sem_pedir_outra_pagina() -> None:
    """``pageInfo.last = 0`` (polo ativo vazio) não dispara ``page=1``."""
    paginas = registrar_processo(BASE_URL_1G, "cpopg", "normal")
    df = jus.scraper("trf3", sleep_time=0).cpopg("5021122-65.2018.4.03.6100")

    row = df.iloc[0]
    assert row["processo"] == "5021122-65.2018.4.03.6100"
    assert row["polo_ativo"] == []
    assert row["polo_passivo"][0]["tipo"] == "EXECUTADO"
    assert len(row["movimentacoes"]) == carregar("cpopg", "normal_movimentacoes_page_0.json")["pageInfo"]["count"]
    assert len(responses.calls) == 2 + paginas


@responses.activate
def test_cpopg_recurso_com_erro_http_vira_none_e_mantem_o_resto() -> None:
    """A API responde 500 ao ``poloPassivo`` de alguns mandados de segurança.

    O recurso sai ``None`` (não ``[]``, que significaria "sem partes"), as
    demais colunas do processo continuam preenchidas e o motivo do recurso vai
    em ``motivo_falha``, para a retomada pedir o processo de novo.
    """
    registrar_processo(BASE_URL_1G, "cpopg", "erro_recurso")
    with pytest.warns(UserWarning, match="retry_esgotado_500"):
        df = jus.scraper("trf3", sleep_time=0).cpopg("5025507-75.2026.4.03.6100")

    row = df.iloc[0]
    assert row["processo"] == "5025507-75.2026.4.03.6100"
    assert row["motivo_falha"] == "retry_esgotado_500"
    assert row["polo_passivo"] is None
    assert row["polo_ativo"][0]["tipo"] == "IMPETRANTE"
    assert row["movimentacoes"]
    assert "\n" in row["assunto"]
    assert " \n" not in row["assunto"]
    id_processo = id_processo_do_cenario("cpopg", "erro_recurso")
    url_polo = recurso_url(BASE_URL_1G, id_processo, "poloPassivo")
    assert sum(url.startswith(url_polo) for url in urls_enviadas()) == 4  # perfil "api": 4 tentativas antes de desistir


@responses.activate
def test_cpopg_download_e_parse_avisam_o_recurso_que_falhou() -> None:
    """No fluxo em duas etapas, o recurso que falhou vira aviso no ``cpopg_download`` e de novo no ``cpopg_parse``.

    O motivo vem no bruto (``falhas_recursos``): o ``cpopg_parse`` de uma
    lista sai sem a coluna ``motivo_falha``, mas avisa o processo incompleto.
    """
    registrar_processo(BASE_URL_1G, "cpopg", "erro_recurso")
    scraper = jus.scraper("trf3", sleep_time=0)
    cnj = "50255077520264036100"
    falha = rf"1 consulta\(s\) de processo falharam\. Falhas: processo {cnj}: retry_esgotado_500\."
    with pytest.warns(UserWarning, match=rf"^TRF3Scraper\.cpopg_download: {falha}"):
        brutos = scraper.cpopg_download(cnj)
    assert isinstance(brutos, list)
    assert brutos[0] is not None
    assert brutos[0]["falhas_recursos"] == {"poloPassivo": "retry_esgotado_500"}

    with pytest.warns(UserWarning, match=rf"^TRF3Scraper\.cpopg_parse: {falha}"):
        df = scraper.cpopg_parse(brutos, [cnj])
    assert "motivo_falha" not in df.columns
    assert df.iloc[0]["processo"] == "5025507-75.2026.4.03.6100"
    assert df.iloc[0]["polo_passivo"] is None


@responses.activate
@pytest.mark.parametrize(("metodo", "base_url"), [("cpopg", BASE_URL_1G), ("cposg", BASE_URL_2G)])
def test_aviso_do_diretorio_sem_download_pecas_comeca_pelo_metodo(metodo: str, base_url: str, tmp_path) -> None:
    """O aviso do ``diretorio`` solto diz qual método o recebeu (o arquivo do aviso fica no teste ``fora``)."""
    registrar_busca(base_url, metodo, "sem_resultado", "0000000-00.2099.4.03.0000")
    with (
        pytest.warns(UserWarning, match=f"{CNJ_SEM_RESULTADO}: nao_encontrado"),
        pytest.warns(UserWarning, match=rf"^TRF3Scraper\.{metodo}: diretorio="),
    ):
        getattr(jus.scraper("trf3", sleep_time=0), metodo)(CNJ_SEM_RESULTADO, diretorio=str(tmp_path / "pecas"))


@responses.activate
def test_cpopg_sem_resultado_vira_linha_so_com_id_cnj() -> None:
    """Busca vazia não pede detalhe; a linha traz só ``id_cnj`` e ``nao_encontrado``."""
    registrar_busca(BASE_URL_1G, "cpopg", "sem_resultado", "0000000-00.2099.4.03.0000")
    with pytest.warns(UserWarning, match=f"{CNJ_SEM_RESULTADO}: nao_encontrado"):
        df = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_SEM_RESULTADO)

    _linha_so_com_id_cnj(df, "nao_encontrado")
    assert df.iloc[0]["id_cnj"] == CNJ_SEM_RESULTADO
    assert len(responses.calls) == 1


@responses.activate
def test_cpopg_lote_preserva_ordem() -> None:
    """Lote misto devolve uma linha por CNJ, na ordem de entrada."""
    registrar_busca(BASE_URL_1G, "cpopg", "sem_resultado", "0000000-00.2099.4.03.0000")
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    with pytest.warns(UserWarning, match=f"{CNJ_SEM_RESULTADO}: nao_encontrado"):
        df = jus.scraper("trf3", sleep_time=0).cpopg([CNJ_SEM_RESULTADO, CNJ_PAGINADO])

    assert list(df["id_cnj"]) == [CNJ_SEM_RESULTADO, CNJ_PAGINADO]
    assert _row_sem_dados(df.iloc[0])
    assert df.iloc[1]["processo"] == "5003536-21.2025.4.03.6342"


@responses.activate
def test_cpopg_retenta_timeout_de_leitura() -> None:
    """Requisição sem resposta (Akamai segura parte delas) é retentada."""
    responses.add(responses.GET, busca_url(BASE_URL_1G), body=requests.ReadTimeout("sem resposta"))
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    df = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_PAGINADO)

    assert df.iloc[0]["processo"] == "5003536-21.2025.4.03.6342"


@responses.activate
def test_cpopg_lote_segue_apos_erro_de_rede() -> None:
    """Erro de rede que persiste nas tentativas vira linha só com ``id_cnj`` e ``conexao``."""
    responses.add(
        responses.GET,
        busca_url(BASE_URL_1G),
        body=requests.ConnectionError("caiu"),
        match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": "0000000-00.2099.4.03.0000"})],
    )
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    with pytest.warns(UserWarning, match=f"processo {CNJ_SEM_RESULTADO}: conexao"):
        df = jus.scraper("trf3", sleep_time=0).cpopg([CNJ_SEM_RESULTADO, CNJ_PAGINADO])

    assert _row_sem_dados(df.iloc[0])
    # A linha que falha vem antes e mesmo assim motivo_falha fica por último.
    assert df.columns[0] == "id_cnj"
    assert df.columns[-1] == "motivo_falha"
    assert list(df["motivo_falha"]) == ["conexao", None]
    assert df.iloc[1]["processo"] == "5003536-21.2025.4.03.6342"


@responses.activate
def test_cpopg_lote_segue_apos_erro_de_parse(monkeypatch) -> None:
    """Erro no parser de um item vira linha só com ``id_cnj`` e ``resposta_inesperada``, e o lote segue."""
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    registrar_processo(BASE_URL_1G, "cpopg", "normal")
    real = client.parse_processo
    chamadas = {"n": 0}

    def parse_instavel(bruto):
        chamadas["n"] += 1
        if chamadas["n"] == 1:
            raise ValueError("JSON inesperado")
        return real(bruto)

    monkeypatch.setattr(client, "parse_processo", parse_instavel)
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf3", sleep_time=0).cpopg([CNJ_PAGINADO, "50211226520184036100"])

    assert _row_sem_dados(df.iloc[0])
    assert list(df["motivo_falha"]) == ["resposta_inesperada", None]
    assert df.iloc[1]["processo"] == "5021122-65.2018.4.03.6100"


@pytest.mark.parametrize("corpo", [AKAMAI_ACCESS_DENIED, AKAMAI_SENSOR_403], ids=["access_denied", "sensor"])
@responses.activate
def test_cpopg_bloqueio_akamai_encerra_o_lote(corpo) -> None:
    """403 do Akamai encerra o lote sem retentar: o bloqueado e os seguintes saem ``bloqueio_anti_bot``."""
    responses.add(responses.GET, busca_url(BASE_URL_1G), body=corpo, status=403, content_type="text/html")
    with pytest.warns(BloqueioAntiBotWarning, match=r"TRF3Scraper\.cpopg: 2 consulta\(s\)"):
        df = jus.scraper("trf3", sleep_time=0).cpopg([CNJ_PAGINADO, CNJ_SEM_RESULTADO])

    assert list(df["id_cnj"]) == [CNJ_PAGINADO, CNJ_SEM_RESULTADO]
    assert list(df["motivo_falha"]) == ["bloqueio_anti_bot", "bloqueio_anti_bot"]
    assert len(responses.calls) == 1


@responses.activate
def test_cpopg_bloqueio_no_meio_do_lote_preserva_as_linhas_anteriores() -> None:
    """Akamai no 2º CNJ: o 1º sai inteiro, e o 2º e o 3º saem ``bloqueio_anti_bot`` sem novos pedidos."""
    paginas = registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    responses.add(responses.GET, busca_url(BASE_URL_1G), body=AKAMAI_SENSOR_403, status=403, content_type="text/html")
    cnjs = [CNJ_PAGINADO, "50211226520184036100", CNJ_SEM_RESULTADO]
    with pytest.warns(BloqueioAntiBotWarning):
        df = jus.scraper("trf3", sleep_time=0).cpopg(cnjs)

    assert list(df["id_cnj"]) == cnjs
    assert df.iloc[0]["processo"] == "5003536-21.2025.4.03.6342"
    assert list(df["motivo_falha"]) == [None, "bloqueio_anti_bot", "bloqueio_anti_bot"]
    assert df.iloc[1:]["processo"].isna().all()
    assert len(responses.calls) == 2 + paginas + 1


def test_guarda_nao_trata_qualquer_403_como_bloqueio() -> None:
    """403 sem as marcas do Akamai nem do Cloudflare segue como erro HTTP, não como bloqueio."""
    resposta = resposta_falsa(
        b"<html><head><title>403 Forbidden</title></head><body>nginx</body></html>", 403, url=busca_url(BASE_URL_1G)
    )

    guarda_anti_bot(resposta, "TRF3")


@responses.activate
def test_cpopg_envia_cabecalhos_de_navegador() -> None:
    """A sessão usa os cabeçalhos de XHR do Chrome, não o User-Agent do juscraper."""
    registrar_busca(BASE_URL_1G, "cpopg", "sem_resultado", "0000000-00.2099.4.03.0000")
    with pytest.warns(UserWarning, match=f"{CNJ_SEM_RESULTADO}: nao_encontrado"):
        jus.scraper("trf3", sleep_time=0).cpopg(CNJ_SEM_RESULTADO)

    headers = responses.calls[0].request.headers
    assert headers["User-Agent"].startswith("Mozilla/5.0")
    assert headers["Accept"].startswith("application/json")
    assert headers["Sec-Fetch-Mode"] == "cors"
    assert "Upgrade-Insecure-Requests" not in headers


def test_cpopg_rejeita_kwarg_desconhecido() -> None:
    """Kwarg desconhecido vira ``TypeError`` antes de qualquer requisição."""
    scraper = jus.scraper("trf3", sleep_time=0)
    with pytest.raises(TypeError, match="unexpected keyword"):
        scraper.cpopg(CNJ_PAGINADO, filtro_inexistente="x")
    with pytest.raises(TypeError, match="cpopg_download"):
        scraper.cpopg_download(CNJ_PAGINADO, filtro_inexistente="x")


@responses.activate
@pytest.mark.parametrize(("metodo", "composto"), [("cpopg_download", "cpopg"), ("cposg_download", "cposg")])
def test_download_recusa_os_parametros_das_pecas(metodo: str, composto: str) -> None:
    """Os ``*_download`` não baixam peças: pedir peças vira ``TypeError``, sem requisição."""
    scraper = jus.scraper("trf3", sleep_time=0)
    assert_unknown_kwarg_raises(
        getattr(scraper, metodo), ["download_pecas", "diretorio"], CNJ_PAGINADO, rotulo=f"TRF3Scraper.{metodo}"
    )
    with pytest.raises(TypeError, match=rf"use {composto}\(\.\.\., download_pecas=True\)"):
        getattr(scraper, metodo)(CNJ_PAGINADO, download_pecas=True)


@responses.activate
def test_cpopg_download_aceita_os_valores_padrao_das_pecas() -> None:
    """``download_pecas=False`` e ``diretorio=None`` não pedem nada e seguem aceitos."""
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    scraper = jus.scraper("trf3", sleep_time=0)
    brutos = scraper.cpopg_download(CNJ_PAGINADO, download_pecas=False, diretorio=None)
    assert brutos[0] is not None


@responses.activate
@pytest.mark.parametrize(("metodo", "base_url"), [("cpopg", BASE_URL_1G), ("cposg", BASE_URL_2G)])
def test_composto_avisa_diretorio_sem_download_pecas(metodo: str, base_url: str, tmp_path) -> None:
    """``diretorio`` sem ``download_pecas=True`` não baixa peças: o pedido vira aviso, em vez de sumir."""
    registrar_busca(base_url, metodo, "sem_resultado", "0000000-00.2099.4.03.0000")
    diretorio = tmp_path / "pecas"
    scraper = jus.scraper("trf3", sleep_time=0)
    mensagem = rf"^TRF3Scraper\.{metodo}: diretorio=.*passe download_pecas=True\.$"
    with (
        pytest.warns(UserWarning, match=f"{CNJ_SEM_RESULTADO}: nao_encontrado"),
        pytest.warns(UserWarning, match=mensagem) as avisos,
    ):
        df = getattr(scraper, metodo)(CNJ_SEM_RESULTADO, diretorio=str(diretorio))
    (aviso,) = [a for a in avisos if "nao_encontrado" not in str(a.message)]  # só o do schema, uma vez
    assert aviso.filename == __file__
    assert "pecas" not in df.columns
    assert not diretorio.exists()


@responses.activate
def test_cpopg_download_e_parse_separados() -> None:
    """``cpopg_download`` devolve os envelopes; ``cpopg_parse`` monta o mesmo DataFrame."""
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    registrar_busca(BASE_URL_1G, "cpopg", "sem_resultado", "0000000-00.2099.4.03.0000")
    scraper = jus.scraper("trf3", sleep_time=0)
    with pytest.warns(UserWarning, match=f"{CNJ_SEM_RESULTADO}: nao_encontrado"):
        brutos = scraper.cpopg_download([CNJ_PAGINADO, CNJ_SEM_RESULTADO])

    assert isinstance(brutos, list)
    assert brutos[1] is None
    assert brutos[0] is not None
    assert set(brutos[0]) == {"busca", "dados", "poloAtivo", "poloPassivo", "outrosInteressados",
                              "movimentacoes", "documentos"}
    assert len(brutos[0]["movimentacoes"]) == 5
    df = scraper.cpopg_parse(brutos, [CNJ_PAGINADO, CNJ_SEM_RESULTADO])
    assert df.iloc[0]["processo"] == "5003536-21.2025.4.03.6342"
    with pytest.raises(ValueError, match="mesmo tamanho"):
        scraper.cpopg_parse(brutos, [CNJ_PAGINADO])


@responses.activate
def test_cpopg_download_avisa_falha_e_parse_nao_afirma_motivo() -> None:
    """No fluxo em duas etapas, a falha vira ``None`` com aviso, e ``cpopg_parse`` sai sem ``motivo_falha``."""
    responses.add(responses.GET, busca_url(BASE_URL_1G), body=requests.ConnectionError("caiu"))
    scraper = jus.scraper("trf3", sleep_time=0)
    with pytest.warns(UserWarning, match=r"TRF3Scraper\.cpopg_download: 1 consulta\(s\).*conexao"):
        brutos = scraper.cpopg_download(CNJ_PAGINADO)
    assert brutos == [None]

    df = scraper.cpopg_parse(brutos, [CNJ_PAGINADO])
    assert list(df.columns) == ["id_cnj", *COLUNAS_DETALHE]


@responses.activate
def test_cpopg_aceita_politica_por_perfil() -> None:
    """``politica=`` ajusta o perfil ``api`` campo a campo: o timeout muda e o retry de timeout continua."""
    responses.add(responses.GET, busca_url(BASE_URL_1G), body=requests.ReadTimeout("sem resposta"))
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")

    df = jus.scraper("trf3", sleep_time=0, politica={"api": {"timeout": 5}}).cpopg(CNJ_PAGINADO)

    assert df.iloc[0]["processo"] == "5003536-21.2025.4.03.6342"
    assert {timeout_enviado(chamada.request) for chamada in responses.calls} == {5}


@responses.activate
def test_cpopg_ignora_resultado_de_outro_numero() -> None:
    """Busca que devolve processo de outro número é tratada como sem resultado."""
    responses.add(
        responses.GET,
        busca_url(BASE_URL_1G),
        json=carregar("cpopg", "paginado_busca.json"),  # traz o 5003536-21.2025.4.03.6342
        match=[matchers.query_param_matcher({"page": "0", "numeroProcesso": "5021122-65.2018.4.03.6100"})],
    )
    with pytest.warns(UserWarning, match="50211226520184036100: nao_encontrado"):
        df = jus.scraper("trf3", sleep_time=0).cpopg("50211226520184036100")

    _linha_so_com_id_cnj(df, "nao_encontrado")
    assert len(responses.calls) == 1


@responses.activate
def test_cpopg_procura_o_numero_pedido_em_todos_os_resultados() -> None:
    """O processo pedido é achado mesmo quando a busca traz antes um resultado de outro número."""
    busca = carregar("cpopg", "paginado_busca.json")
    pedido = busca["result"][0]
    outro = {**pedido, "numeroProcesso": "5021122-65.2018.4.03.6100", "idProcesso": "tokenDeOutroProcesso"}
    busca["result"] = [outro, pedido]
    # Registrada antes da busca do cenário, é a que o ``responses`` devolve.
    responses.add(responses.GET, busca_url(BASE_URL_1G), json=busca)
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")

    df = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_PAGINADO)

    assert df.iloc[0]["processo"] == "5003536-21.2025.4.03.6342"
    assert not any("tokenDeOutroProcesso" in url for url in urls_enviadas())


@pytest.mark.parametrize("id_processo", ["../../v1/outra", "/abs", "a.b", "", None])
@responses.activate
def test_cpopg_id_processo_invalido_vira_erro_do_processo(caplog, id_processo) -> None:
    """``idProcesso`` fora do alfabeto da API não entra em URL: o processo sai ``resposta_inesperada``."""
    busca = carregar("cpopg", "paginado_busca.json")
    busca["result"][0]["idProcesso"] = id_processo
    responses.add(responses.GET, busca_url(BASE_URL_1G), json=busca)

    with caplog.at_level("WARNING", logger="juscraper.trf3"), pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_PAGINADO)

    _linha_so_com_id_cnj(df, "resposta_inesperada")
    assert len(responses.calls) == 1
    assert "idProcesso inválido" in caplog.text


@pytest.mark.parametrize(
    ("falha", "motivo"),
    [(requests.ReadTimeout("sem resposta"), "timeout"), (requests.ConnectionError("caiu"), "conexao")],
    ids=["timeout", "conexao"],
)
@responses.activate
def test_cpopg_erro_de_rede_em_recurso_deixa_o_recurso_none_com_o_motivo(falha, motivo) -> None:
    """Timeout ou erro de conexão que persiste num recurso paginado é falha do recurso, como o erro HTTP.

    O processo sai com os dados que vieram, o recurso ``None`` e o motivo em
    ``motivo_falha``.
    """
    id_processo = id_processo_do_cenario("cpopg", "paginado")
    for _ in range(4):  # uma falha por tentativa do perfil "api"
        responses.add(responses.GET, recurso_url(BASE_URL_1G, id_processo, "movimentacoes"), body=falha)
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")

    with pytest.warns(UserWarning, match=motivo):
        df = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_PAGINADO)

    row = df.iloc[0]
    assert row["processo"] == "5003536-21.2025.4.03.6342"
    assert row["movimentacoes"] is None
    assert row["polo_ativo"]
    assert row["motivo_falha"] == motivo
    url_movs = recurso_url(BASE_URL_1G, id_processo, "movimentacoes")
    assert sum(url.startswith(url_movs) for url in urls_enviadas()) == 4


@responses.activate
def test_cpopg_erro_em_dados_derruba_o_processo() -> None:
    """``/dados`` com erro HTTP depois das tentativas derruba o processo, sem pedir os recursos."""
    id_processo = id_processo_do_cenario("cpopg", "paginado")
    registrar_busca(BASE_URL_1G, "cpopg", "paginado", "5003536-21.2025.4.03.6342")
    responses.add(responses.GET, recurso_url(BASE_URL_1G, id_processo, "dados"), status=500, json={"status": 500})

    with pytest.warns(UserWarning, match="retry_esgotado_500"):
        df = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_PAGINADO)

    _linha_so_com_id_cnj(df, "retry_esgotado_500")
    assert len(responses.calls) == 1 + 4
    assert not any("poloAtivo" in url for url in urls_enviadas())


@responses.activate
def test_cpopg_envelope_com_status_diferente_de_ok_derruba_o_processo() -> None:
    """``/dados`` com HTTP 200 mas ``status`` diferente de ``"ok"`` não vira processo com dados."""
    id_processo = id_processo_do_cenario("cpopg", "paginado")
    dados = carregar("cpopg", "paginado_dados.json")
    dados["status"] = "error"
    registrar_busca(BASE_URL_1G, "cpopg", "paginado", "5003536-21.2025.4.03.6342")
    responses.add(responses.GET, recurso_url(BASE_URL_1G, id_processo, "dados"), json=dados)

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_PAGINADO)

    _linha_so_com_id_cnj(df, "resposta_inesperada")
    assert len(responses.calls) == 2


@responses.activate
def test_cpopg_retenta_erro_de_conexao() -> None:
    """O perfil ``api`` retenta erro de conexão, como diz o CHANGELOG."""
    responses.add(responses.GET, busca_url(BASE_URL_1G), body=requests.ConnectionError("caiu"))
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    df = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_PAGINADO)

    assert df.iloc[0]["processo"] == "5003536-21.2025.4.03.6342"


@responses.activate
def test_cpopg_preserva_jurisdicao_endereco_segredo_e_documento_da_movimentacao() -> None:
    """Campos que o parser copia da API saem com o valor capturado, não ``None``."""
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    row = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_PAGINADO).iloc[0]

    dados = carregar("cpopg", "paginado_dados.json")["result"]
    assert row["jurisdicao"] == dados["jurisdicao"] == "Subseção Judiciária de Barueri (Juizado Especial Federal Cível)"
    assert row["endereco_orgao"] == dados["endereco"]
    assert row["endereco_orgao"].startswith("Avenida Piracema, 1362")
    assert row["polo_ativo"][0]["segredo_justica"] is False
    movs_com_documento = [m for m in row["movimentacoes"] if m["documento"] is not None]
    assert movs_com_documento
    assert row["movimentacoes"][2]["documento"] == "22/09/2026 13:33:36 - Sentença (Sentença)"


@responses.activate
def test_cpopg_parse_aceita_brutos_por_nome() -> None:
    """``brutos=`` e ``id_cnj_list=`` por nome produzem o mesmo DataFrame da chamada por posição."""
    registrar_processo(BASE_URL_1G, "cpopg", "paginado")
    scraper = jus.scraper("trf3", sleep_time=0)
    brutos = scraper.cpopg_download(CNJ_PAGINADO)

    por_nome = scraper.cpopg_parse(brutos=brutos, id_cnj_list=[CNJ_PAGINADO])

    pd.testing.assert_frame_equal(por_nome, scraper.cpopg_parse(brutos, [CNJ_PAGINADO]))
    assert por_nome.iloc[0]["processo"] == "5003536-21.2025.4.03.6342"


def test_cpopg_parse_recusa_html_do_portal_antigo() -> None:
    """HTML passado por posição ou por nome levanta ``TypeError`` explicando o formato novo."""
    scraper = jus.scraper("trf3", sleep_time=0)
    html = "<html><body>Detalhe do processo</body></html>"
    with pytest.raises(TypeError, match="envelopes JSON da API"):
        # HTML de propósito.
        scraper.cpopg_parse([html, None], [CNJ_PAGINADO, CNJ_SEM_RESULTADO])  # type: ignore[list-item]
    with pytest.raises(TypeError, match="não o HTML do portal antigo"):
        scraper.cpopg_parse(brutos=[html], id_cnj_list=[CNJ_PAGINADO])  # type: ignore[list-item]  # HTML de propósito
    with pytest.raises(TypeError, match="envelopes JSON da API"):
        # HTML de propósito.
        scraper.cposg_parse([html], [CNJ_PAGINADO])  # type: ignore[list-item]


# Conferência das páginas dos recursos. As páginas são as reais do cenário ``paginado`` (5 de
# movimentações), com a mudança de cada teste feita em memória.


def _cpopg_paginado_falha(movimentacoes: list[dict]) -> str:
    """O ``motivo_falha`` do processo paginado com as páginas de movimentações dadas."""
    registrar_processo(BASE_URL_1G, "cpopg", "paginado", substituir={"movimentacoes": movimentacoes})
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_PAGINADO)
    motivo: str = df.iloc[0]["motivo_falha"]
    return motivo


@pytest.mark.parametrize("chave", ["count", "size", "last"])
@responses.activate
def test_cpopg_page_info_sem_a_contagem_derruba_o_processo(chave: str) -> None:
    """``pageInfo`` sem ``count``, ``size`` ou ``last`` levanta em vez de virar página única.

    Antes, ``last`` ausente dava uma página só: as movimentações saíam com as
    15 da primeira, sem aviso. A falha é do processo, e não só do recurso,
    como no 500 conhecido da API: não há caso conhecido de ``pageInfo`` fora
    do formato que justifique seguir.
    """
    paginas = paginas_do_cenario("cpopg", "paginado", "movimentacoes")
    del paginas[0]["pageInfo"][chave]
    assert _cpopg_paginado_falha(paginas) == "resposta_inesperada"
    assert not any("page=1" in url for url in urls_enviadas() if "movimentacoes" in url)


@responses.activate
def test_cpopg_last_diferente_da_contagem_derruba_o_processo() -> None:
    """``last`` que não bate com ``count``/``size`` levanta, em vez de baixar menos páginas."""
    paginas = paginas_do_cenario("cpopg", "paginado", "movimentacoes")
    paginas[0]["pageInfo"]["last"] = 1
    assert _cpopg_paginado_falha(paginas) == "resposta_inesperada"


@responses.activate
def test_cpopg_pagina_que_repete_a_anterior_derruba_o_processo() -> None:
    """A API que ignora ``page`` e devolve a página anterior não duplica movimentações sem erro."""
    paginas = paginas_do_cenario("cpopg", "paginado", "movimentacoes")
    paginas[2] = paginas[1]
    assert _cpopg_paginado_falha(paginas) == "resposta_inesperada"


@responses.activate
def test_cpopg_pagina_vazia_dentro_do_total_derruba_o_processo() -> None:
    """Página dentro do total sem itens não vira coleta menor sem erro."""
    paginas = paginas_do_cenario("cpopg", "paginado", "movimentacoes")
    paginas[3]["result"] = []
    assert _cpopg_paginado_falha(paginas) == "resposta_inesperada"


@responses.activate
def test_cpopg_busca_sem_lista_de_processos_derruba_o_processo() -> None:
    """Envelope ``ok`` da busca sem a lista ``result`` não vira processo ausente."""
    busca = carregar("cpopg", "paginado_busca.json")
    del busca["result"]
    responses.add(responses.GET, busca_url(BASE_URL_1G), json=busca)

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf3", sleep_time=0).cpopg(CNJ_PAGINADO)

    _linha_so_com_id_cnj(df, "resposta_inesperada")


def test_cpopg_parse_recusa_alias_removido_htmls() -> None:
    """O alias ``htmls`` saiu na 0.7.0: levanta ``TypeError``, sozinho ou junto de ``brutos``."""
    scraper: Any = jus.scraper("trf3", sleep_time=0)  # o mypy recusaria a chamada errada de propósito
    with pytest.raises(TypeError, match="htmls"):
        scraper.cpopg_parse(htmls=[None], id_cnj_list=[CNJ_PAGINADO])
    with pytest.raises(TypeError, match="htmls"):
        scraper.cpopg_parse(brutos=[None], id_cnj_list=[CNJ_PAGINADO], htmls=[None])
