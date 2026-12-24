"""Contrato de falha do PDPJ sobre a política HTTP do core.

Métodos com uma linha por item (``cpopg``, ``documentos``, ``movimentos``,
``partes``, ``existe`` com lista e ``download_documents``) devolvem a linha de
falha com ``motivo_falha`` e emitem um ``UserWarning`` agregado; o 401
interrompe, com as falhas anteriores numa nota do erro. ``existe`` com ``str``,
``contar`` e ``pesquisa`` levantam o erro.

A fixture ``esperas_do_backoff`` (``conftest.py``) troca o ``time.sleep`` do
core por um mock, e os testes de backoff leem as esperas dele.
"""
from __future__ import annotations

import json
import logging
import warnings
from dataclasses import replace

import pandas as pd
import pytest
import requests
import responses

from juscraper.aggregators._pdpj_sso.renovacao import SsoPdpjIndisponivelError
from juscraper.aggregators.pdpj.client import PdpjScraper
from juscraper.aggregators.pdpj.download import BASE_URL, USER_AGENT, levantar_parcial_da_pesquisa
from juscraper.core.exceptions import (
    ColetaParcialError,
    InvalidJSONResponseError,
    RetryExhaustedError,
    WafChallengeError,
)
from juscraper.core.failures import STATUS_CONSULTA_FALHA, notas_do_erro
from juscraper.core.http import RequestPolicy
from tests._helpers import avisos_de_falha, load_sample, perfis_efetivos, timeout_enviado, urls_enviadas
from tests.pdpj._raspador import METODOS_DE_LISTA, OUTRO, OUTRO_CNJ, PROC, PROC_CNJ, _mk_scraper


def _mock(path: str, status: int = 200, body: str | bytes | Exception = "", content_type: str = "application/json"):
    responses.add(responses.GET, f"{BASE_URL}{path}", body=body, status=status, content_type=content_type)


def _mock_sample(path: str, sample: str) -> None:
    _mock(path, body=load_sample("pdpj", sample))


# ---------------------------------------------------------------------
# perfis HTTP
# ---------------------------------------------------------------------

def test_perfis_http_declarados():
    comum = RequestPolicy(
        max_retries=6,
        base_backoff=2.0,
        retryable_statuses=frozenset({429, 500, 502, 503, 504}),
        retry_on_timeout=True,
        retry_on_connection_error=False,
    )
    assert PdpjScraper.perfis_http == {
        "listagem": replace(comum, timeout=30.0),
        "documento": replace(comum, timeout=60.0),
    }


@responses.activate
def test_backoff_do_perfil_espera_de_2_a_32_segundos(esperas_do_backoff):
    _mock(f"/processos/{PROC}", status=503)

    with pytest.warns(UserWarning, match="retry_esgotado_503"):
        _mk_scraper().cpopg(PROC)

    assert len(responses.calls) == 6
    assert [chamada.args[0] for chamada in esperas_do_backoff.call_args_list] == [2.0, 4.0, 8.0, 16.0, 32.0]


@responses.activate
def test_timeout_de_cada_perfil_chega_a_requisicao():
    _mock_sample(f"/processos/{PROC}/documentos", "documentos/lista_normal.json")
    _mock(f"/processos/{PROC}/documentos/doc-a/texto", body="texto", content_type="text/plain")
    s = _mk_scraper()

    s.documentos(PROC)
    s.download_documents(pd.DataFrame([{"processo": PROC, "numero_processo": PROC, "id_documento": "doc-a"}]))

    assert [timeout_enviado(call.request) for call in responses.calls] == [30.0, 60.0]


# Cada ``fetch_*`` com o perfil que usa e uma chamada que o exercita. Um
# ``timeout=`` literal em qualquer um deles venceria o perfil e anularia o ajuste.
_FETCHES = {
    "existe": ("listagem", f"/processos/{PROC}/existe", "true", lambda s: s.existe(PROC)),
    "cpopg": ("listagem", f"/processos/{PROC}", "[]", lambda s: s.cpopg(PROC)),
    "documentos": ("listagem", f"/processos/{PROC}/documentos", "{}", lambda s: s.documentos(PROC)),
    "movimentos": ("listagem", f"/processos/{PROC}/movimentos", "{}", lambda s: s.movimentos(PROC)),
    "partes": ("listagem", f"/processos/{PROC}/partes", "{}", lambda s: s.partes(PROC)),
    "pesquisa": ("listagem", "/processos", '{"content": []}', lambda s: s.pesquisa(paginas=1)),
    "contar": ("listagem", "/processos:contar", "0", lambda s: s.contar()),
    "texto": (
        "documento", f"/processos/{PROC}/documentos/doc-a/texto", "t",
        lambda s: s.download_documents(_docs_df()),
    ),
    "binario": (
        "documento", f"/processos/{PROC}/documentos/doc-a/binario", "b",
        lambda s: s.download_documents(_docs_df(), with_text=False, with_binary=True),
    ),
}


@pytest.mark.parametrize("fetch", list(_FETCHES))
@responses.activate
def test_politica_sobrepoe_o_timeout_do_perfil_em_cada_endpoint(fetch):
    """Sem ``timeout=`` literal nas chamadas, o ajuste do usuário chega à requisição."""
    perfil, caminho, corpo, chamar = _FETCHES[fetch]
    _mock(caminho, body=corpo)
    s = _mk_scraper(politica={perfil: {"timeout": 7}})

    chamar(s)

    assert timeout_enviado(responses.calls[0].request) == 7
    assert perfis_efetivos(s)[perfil].max_retries == 6


@responses.activate
def test_user_agent_de_navegador_e_accept():
    """A API recusa User-Agent que não é de navegador, e o default do core é ``juscraper/<versão>``."""
    _mock(f"/processos/{PROC}/existe", body="true")

    _mk_scraper().existe(PROC)

    headers = responses.calls[0].request.headers
    assert headers["User-Agent"] == USER_AGENT
    assert headers["Accept"] == "application/json, text/plain, */*"


@pytest.mark.parametrize("status", [500, 502, 504])
@responses.activate
def test_5xx_passa_a_ser_retentado(status):
    responses.add(responses.GET, f"{BASE_URL}/processos/{PROC}/existe", status=status)
    responses.add(responses.GET, f"{BASE_URL}/processos/{PROC}/existe", body="true", status=200)

    assert _mk_scraper().existe(PROC) is True
    assert len(responses.calls) == 2


@responses.activate
def test_timeout_e_retentado_e_depois_vira_motivo():
    _mock(f"/processos/{PROC}", body=requests.ReadTimeout("lento"))

    with pytest.warns(UserWarning, match=f"processo {PROC_CNJ}: timeout"):
        df = _mk_scraper().cpopg(PROC)

    assert len(responses.calls) == 6
    assert df.iloc[0]["motivo_falha"] == "timeout"
    assert df.iloc[0]["status_consulta"] == STATUS_CONSULTA_FALHA


@responses.activate
def test_timeout_seguido_de_resposta_nao_e_falha():
    responses.add(responses.GET, f"{BASE_URL}/processos/{PROC}", body=requests.ReadTimeout("lento"))
    _mock_sample(f"/processos/{PROC}", "cpopg/processo_encontrado.json")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = _mk_scraper().cpopg(PROC)

    assert df.iloc[0]["sigla_tribunal"] == "TRF1"
    assert df.iloc[0]["motivo_falha"] is None


@responses.activate
def test_403_numa_requisicao_so_nos_metodos_de_lista():
    _mock(f"/processos/{PROC}/partes", status=403)

    with pytest.warns(UserWarning, match="http_403"):
        df = _mk_scraper().partes(PROC)

    assert len(responses.calls) == 1
    assert df.iloc[0]["motivo_falha"] == "http_403"


# ---------------------------------------------------------------------
# linha de falha nos métodos por processo
# ---------------------------------------------------------------------

@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_404_vira_linha_nao_encontrado_e_o_outro_processo_segue(metodo):
    sufixo, sample = METODOS_DE_LISTA[metodo]
    _mock(f"/processos/{OUTRO}{sufixo}", status=404)
    _mock_sample(f"/processos/{PROC}{sufixo}", sample)

    with pytest.warns(UserWarning, match="falharam") as avisos:
        df = getattr(_mk_scraper(), metodo)([OUTRO, PROC])

    falha = df[df["processo"] == OUTRO_CNJ]
    assert len(falha) == 1
    assert falha.iloc[0]["motivo_falha"] == "nao_encontrado"
    sucesso = df[df["processo"] == PROC_CNJ]
    assert len(sucesso) >= 1
    assert sucesso["motivo_falha"].isna().all()
    assert len(avisos) == 1
    mensagem = str(avisos[0].message)
    assert f"PdpjScraper.{metodo}: 1 consulta(s) de processo falharam" in mensagem
    assert f"processo {OUTRO_CNJ}: nao_encontrado" in mensagem
    assert (
        f"processo {OUTRO_CNJ}: nao_encontrado. nao_encontrado: a API respondeu 404 no endpoint do processo, ou 500 "
        "com 404 na pesquisa por numeroProcesso. As linhas"
    ) in mensagem


@responses.activate
def test_404_no_cpopg_e_linha_de_falha_nao_encontrado():
    """O 404 é ausência medida, mas sai na linha de falha, com o motivo; a lista vazia segue sem motivo."""
    _mock(f"/processos/{OUTRO}", status=404)
    _mock_sample(f"/processos/{PROC}", "cpopg/processo_nao_encontrado.json")

    with pytest.warns(UserWarning, match="nao_encontrado"):
        df = _mk_scraper().cpopg([OUTRO, PROC])

    assert df["status_consulta"].tolist() == [STATUS_CONSULTA_FALHA, "Nao encontrado"]
    assert df["motivo_falha"].tolist() == ["nao_encontrado", None]
    assert df["detalhes"].tolist() == [None, None]


@responses.activate
def test_existe_lista_404_vira_linha_com_existe_none():
    _mock(f"/processos/{OUTRO}/existe", status=404)
    _mock(f"/processos/{PROC}/existe", body="true")

    with pytest.warns(UserWarning, match=f"processo {OUTRO_CNJ}: nao_encontrado"):
        df = _mk_scraper().existe([OUTRO, PROC])

    assert df.columns.tolist() == ["processo", "existe", "motivo_falha"]
    assert df["existe"].tolist() == [None, True]
    assert df["motivo_falha"].tolist() == ["nao_encontrado", None]


@responses.activate
def test_conexao_caida_vira_motivo_sem_retry():
    _mock(f"/processos/{PROC}/movimentos", body=requests.ConnectionError("recusada"))

    with pytest.warns(UserWarning, match="conexao"):
        df = _mk_scraper().movimentos(PROC)

    assert len(responses.calls) == 1
    assert df.iloc[0]["motivo_falha"] == "conexao"


@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_corpo_comprimido_corrompido_no_meio_do_lote_vira_linha(metodo):
    """Antes, o ``ContentDecodingError`` interrompia o lote e as outras consultas se perdiam."""
    sufixo, sample = METODOS_DE_LISTA[metodo]
    _mock(f"/processos/{OUTRO}{sufixo}", body=requests.exceptions.ContentDecodingError("gzip inválido"))
    _mock_sample(f"/processos/{PROC}{sufixo}", sample)

    with pytest.warns(UserWarning, match=f"processo {OUTRO_CNJ}: resposta_inesperada"):
        df = getattr(_mk_scraper(), metodo)([PROC, OUTRO, PROC])

    assert df.loc[df["processo"] == OUTRO_CNJ, "motivo_falha"].tolist() == ["resposta_inesperada"]
    assert df[df["processo"] == PROC_CNJ]["motivo_falha"].isna().all()
    assert len(urls_enviadas()) == 3


@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_desafio_anti_bot_no_meio_do_lote_encerra_o_lote(metodo):
    """Desafio na consulta 2 de 3: a linha sai ``bloqueio_anti_bot``, a anterior fica, e a 3ª não é pedida (#471)."""
    sufixo, sample = METODOS_DE_LISTA[metodo]
    _mock(f"/processos/{OUTRO}{sufixo}", body=WafChallengeError("PDPJ", f"{BASE_URL}/processos/{OUTRO}"))
    _mock_sample(f"/processos/{PROC}{sufixo}", sample)

    with pytest.warns(UserWarning, match=f"processo {OUTRO_CNJ}: bloqueio_anti_bot"):
        df = getattr(_mk_scraper(), metodo)([PROC, OUTRO, PROC])

    assert df.loc[df["processo"] == OUTRO_CNJ, "motivo_falha"].tolist() == ["bloqueio_anti_bot"]
    assert df[df["processo"] == PROC_CNJ]["motivo_falha"].tolist()[-1] == "bloqueio_anti_bot"
    assert df[df["processo"] == PROC_CNJ]["motivo_falha"].iloc[:-1].isna().all()
    assert len(urls_enviadas()) == 2


@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_401_interrompe_com_as_falhas_anteriores_na_nota(metodo):
    """Sem aviso: com avisos promovidos a erro, o aviso trocaria o 401 durante a propagação."""
    sufixo, _sample = METODOS_DE_LISTA[metodo]
    _mock(f"/processos/{OUTRO}{sufixo}", status=404)
    _mock(f"/processos/{PROC}{sufixo}", status=401)

    with pytest.raises(requests.HTTPError) as erro:
        getattr(_mk_scraper(), metodo)([OUTRO, PROC])

    assert erro.value.response.status_code == 401
    notas = " ".join(notas_do_erro(erro.value))
    assert "Antes do 401, 1 consulta(s) de processo falharam" in notas
    assert f"processo {OUTRO_CNJ}: nao_encontrado" in notas


@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_aviso_do_bloqueio_tem_o_processo_que_o_encerramento_deixou_sem_pedido(metodo):
    """O aviso sai das linhas: antes, sem ``retomada``, saía da lista montada na consulta, sem o processo pulado."""
    sufixo, _sample = METODOS_DE_LISTA[metodo]
    _mock(f"/processos/{OUTRO}{sufixo}", body=WafChallengeError("PDPJ", f"{BASE_URL}/processos/{OUTRO}"))

    with pytest.warns(UserWarning, match="bloqueio_anti_bot") as avisos:
        getattr(_mk_scraper(), metodo)([OUTRO, PROC, None])

    texto = " ".join(avisos_de_falha(avisos))
    assert "3 consulta(s) de processo falharam" in texto
    assert f"processo {PROC_CNJ}: bloqueio_anti_bot" in texto
    assert "processo (vazio): entrada_invalida" in texto


@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_401_leva_na_nota_o_numero_que_o_laco_recusou_antes(metodo):
    """O número recusado pelo laço comum entra na nota no lugar dele; o de depois, não.

    A conferência saiu da consulta para o ``valido=`` do laço, que chama o
    ``sem_consulta`` na ordem da entrada: é ele que anota o recusado na
    lista; sem isso, a nota perderia os números inválidos de antes do 401.
    """
    sufixo, _sample = METODOS_DE_LISTA[metodo]
    _mock(f"/processos/{PROC}{sufixo}", status=401)

    with pytest.raises(requests.HTTPError) as erro:
        getattr(_mk_scraper(), metodo)([None, "123", PROC, "456"])

    notas = " ".join(notas_do_erro(erro.value))
    assert "Antes do 401, 2 consulta(s) de processo falharam" in notas
    assert "processo (vazio): entrada_invalida; processo 123: entrada_invalida" in notas
    assert "456" not in notas


@responses.activate
def test_401_no_existe_lista_interrompe():
    _mock(f"/processos/{PROC}/existe", status=401)

    with pytest.raises(requests.HTTPError):
        _mk_scraper().existe([PROC])


@responses.activate
def test_excecao_fora_do_vocabulario_vira_resposta_inesperada():
    """Pela matriz de falhas, a exceção sem motivo no vocabulário vira linha, e o lote segue."""
    _mock(f"/processos/{PROC}", body=requests.TooManyRedirects("laço"))

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = _mk_scraper().cpopg([PROC])

    assert df["motivo_falha"].tolist() == ["resposta_inesperada"]


# ---------------------------------------------------------------------
# forma errada da resposta
# ---------------------------------------------------------------------

@pytest.mark.parametrize(
    "body",
    ['{"numeroProcesso": "1002988-64.2019.4.01.4100"}', "<html>manutenção</html>", "null"],
    ids=["objeto-no-lugar-da-lista", "nao-json", "null"],
)
@responses.activate
def test_cpopg_forma_errada_vira_json_invalido(body):
    _mock(f"/processos/{PROC}", body=body)

    with pytest.warns(UserWarning, match="json_invalido"):
        df = _mk_scraper().cpopg(PROC)

    assert df.iloc[0]["motivo_falha"] == "json_invalido"
    assert df.iloc[0]["status_consulta"] == STATUS_CONSULTA_FALHA
    # Forma errada não é status transitório: uma requisição só.
    assert len(responses.calls) == 1


@pytest.mark.parametrize("metodo", ["documentos", "movimentos", "partes"])
@responses.activate
def test_lista_no_lugar_do_objeto_vira_json_invalido(metodo):
    sufixo, _sample = METODOS_DE_LISTA[metodo]
    _mock(f"/processos/{PROC}{sufixo}", body="[]")

    with pytest.warns(UserWarning, match="json_invalido"):
        df = getattr(_mk_scraper(), metodo)(PROC)

    esperado: dict[str, str | None] = {"processo": PROC_CNJ, "motivo_falha": "json_invalido"}
    if metodo == "documentos":
        esperado = {"processo": PROC_CNJ, "id_documento": None, "motivo_falha": "json_invalido"}
    assert df.to_dict("records") == [esperado]


@responses.activate
def test_existe_aceita_o_booleano_json_com_espacos():
    _mock(f"/processos/{PROC}/existe", body=" false\n")
    assert _mk_scraper().existe(PROC) is False


@pytest.mark.parametrize(
    ("body", "forma_errada"),
    [
        ('{"existe": true}', True),
        ("null", True),
        ("<html>manutenção</html>", False),
        # O corpo é lido como JSON: a grafia do Python ou em maiúsculas não é booleano JSON.
        ("TRUE", False),
        ("True", False),
    ],
    ids=["objeto", "null", "html", "maiusculas", "python"],
)
@responses.activate
def test_existe_resposta_sem_true_ou_false(body, forma_errada):
    _mock(f"/processos/{PROC}/existe", body=body)
    s = _mk_scraper()

    with pytest.raises(InvalidJSONResponseError) as info:
        s.existe(PROC)
    assert info.value.forma_errada is forma_errada
    with pytest.warns(UserWarning, match="json_invalido"):
        df = s.existe([PROC])
    assert df.iloc[0]["motivo_falha"] == "json_invalido"
    assert df.iloc[0]["existe"] is None


@pytest.mark.parametrize(
    "body",
    # ``count`` e ``valor`` não estão na especificação (``/processo-api/v2/api-docs``, v1.7.36).
    [
        "muitos", "true", "4.5", '{"total": "3"}', '{"total": true}', "[]", '{"count": 3}', '{"valor": 3}',
        # ``int()`` aceitaria estes.
        "-1", "+3", "1_000", '{"total": -2}',
    ],
)
@responses.activate
def test_contar_sem_inteiro_levanta_json_invalido(body):
    _mock("/processos:contar", body=body)

    with pytest.raises(InvalidJSONResponseError) as info:
        _mk_scraper().contar(tribunal="TRF1")
    # ``muitos``, ``+3`` e ``1_000`` não são JSON; os demais são JSON fora da forma.
    assert info.value.forma_errada is (body not in {"muitos", "+3", "1_000"})


# ---------------------------------------------------------------------
# métodos sem linha por item levantam
# ---------------------------------------------------------------------

@responses.activate
def test_existe_str_levanta_em_vez_de_false():
    _mock(f"/processos/{PROC}/existe", status=500)

    with pytest.raises(RetryExhaustedError) as erro:
        _mk_scraper().existe(PROC)

    assert erro.value.status_code == 500


@responses.activate
def test_existe_str_404_levanta():
    _mock(f"/processos/{PROC}/existe", status=404)

    with pytest.raises(requests.HTTPError):
        _mk_scraper().existe(PROC)


@responses.activate
def test_contar_levanta_em_vez_de_zero():
    _mock("/processos:contar", status=503)

    with pytest.raises(RetryExhaustedError):
        _mk_scraper().contar(tribunal="TRF1")


@responses.activate
def test_contar_zero_legitimo():
    _mock("/processos:contar", body="0")

    assert _mk_scraper().contar(tribunal="TRF1") == 0


@responses.activate
def test_pesquisa_levanta_na_falha_da_pagina_2():
    """Antes, a página que falhava virava lista vazia e encerrava o laço com as anteriores.

    Agora a falha sobe como ``ColetaParcialError``, com a página 1 no ``resultado``.
    """
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos",
        body=load_sample("pdpj", "pesquisa/single_page.json"),
        status=200,
        content_type="application/json",
    )
    responses.add(responses.GET, f"{BASE_URL}/processos", status=500)

    with pytest.raises(ColetaParcialError) as parcial:
        _mk_scraper().pesquisa(tribunal="TRF1", paginas=2)

    assert isinstance(parcial.value.__cause__, RetryExhaustedError)
    assert len(parcial.value.resultado) == 1
    assert "faltam as pedidas da 2 em diante" in str(parcial.value)
    assert "searchAfter" in urls_enviadas()[1]


@responses.activate
def test_pesquisa_falha_antes_de_pagina_pedida_sobe_como_veio():
    """Com ``paginas=[2]``, a página 1 só passa o cursor: sem linha lida, a falha da 2 não vira parcial."""
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos",
        body=load_sample("pdpj", "pesquisa/single_page.json"),
        status=200,
        content_type="application/json",
    )
    responses.add(responses.GET, f"{BASE_URL}/processos", status=500)

    with pytest.raises(RetryExhaustedError):
        _mk_scraper().pesquisa(tribunal="TRF1", paginas=[2])


@responses.activate
def test_pesquisa_pagina_sem_content_levanta_em_vez_de_truncar():
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos",
        body=load_sample("pdpj", "pesquisa/single_page.json"),
        status=200,
        content_type="application/json",
    )
    responses.add(responses.GET, f"{BASE_URL}/processos", json={"content": None, "searchAfter": None}, status=200)

    with pytest.raises(ColetaParcialError) as parcial:
        _mk_scraper().pesquisa(tribunal="TRF1", paginas=2)

    assert isinstance(parcial.value.__cause__, InvalidJSONResponseError)


@responses.activate
def test_pesquisa_pagina_terminal_com_content_null_e_zero_elementos_encerra():
    """A última página traz ``searchAfter`` preenchido, e a seguinte pode vir com ``content: null``."""
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos",
        body=load_sample("pdpj", "pesquisa/single_page.json"),
        status=200,
        content_type="application/json",
    )
    responses.add(
        responses.GET,
        f"{BASE_URL}/processos",
        json={"content": None, "numberOfElements": 0, "searchAfter": None},
        status=200,
    )

    df = _mk_scraper().pesquisa(tribunal="TRF1")

    assert len(df) == 1
    assert len(responses.calls) == 2


@pytest.mark.parametrize(
    "pagina",
    [
        {"numberOfElements": 0},
        {"content": None, "numberOfElements": False},
        {"content": None, "numberOfElements": 0.0},
        {"content": None, "numberOfElements": "0"},
        {"content": None},
    ],
    ids=["sem_content", "zero_bool", "zero_float", "zero_str", "sem_contagem"],
)
@responses.activate
def test_pesquisa_so_aceita_null_com_zero_inteiro_explicito(pagina):
    _mock("/processos", body=json.dumps(pagina))

    with pytest.raises(InvalidJSONResponseError):
        _mk_scraper().pesquisa(tribunal="TRF1", paginas=1)


@responses.activate
def test_cpopg_item_que_nao_e_objeto_vira_json_invalido():
    _mock(f"/processos/{PROC}", body="[null]")

    with pytest.warns(UserWarning, match="json_invalido"):
        df = _mk_scraper().cpopg(PROC)

    assert df.iloc[0]["motivo_falha"] == "json_invalido"
    assert df.iloc[0]["status_consulta"] == STATUS_CONSULTA_FALHA


@pytest.mark.parametrize("metodo", ["documentos", "movimentos", "partes"])
@responses.activate
def test_motivo_falha_e_a_ultima_coluna_mesmo_com_a_falha_primeiro(metodo):
    sufixo, sample = METODOS_DE_LISTA[metodo]
    _mock(f"/processos/{OUTRO}{sufixo}", status=404)
    _mock_sample(f"/processos/{PROC}{sufixo}", sample)

    with pytest.warns(UserWarning, match="falharam"):
        df = getattr(_mk_scraper(), metodo)([OUTRO, PROC])

    with pytest.warns(UserWarning, match="falharam"):
        df_sucesso_primeiro = getattr(_mk_scraper(), metodo)([PROC, OUTRO])

    assert df.columns[-1] == "motivo_falha"
    assert df.columns[0] == "processo"
    assert list(df.columns) == list(df_sucesso_primeiro.columns)


@responses.activate
def test_download_de_documentos_que_so_falharam_devolve_vazio(caplog):
    _mock(f"/processos/{PROC}/documentos", status=404)
    s = _mk_scraper()
    with pytest.warns(UserWarning, match="falharam"):
        docs = s.documentos(PROC)

    with caplog.at_level(logging.WARNING, logger="juscraper.aggregators.pdpj.client"):
        out = s.download_documents(docs)

    assert out.empty
    assert len(responses.calls) == 1
    # A falha já saiu no aviso de ``documentos``; o log de "documento sem id" não a repete.
    assert "sem id_documento" not in caplog.text


@responses.activate
def test_pesquisa_forma_errada_levanta():
    _mock("/processos", body="[]")

    with pytest.raises(InvalidJSONResponseError) as info:
        _mk_scraper().pesquisa(tribunal="TRF1", paginas=1)
    assert info.value.forma_errada


# ---------------------------------------------------------------------
# texto e binário
# ---------------------------------------------------------------------

def _docs_df() -> pd.DataFrame:
    return pd.DataFrame([{"processo": PROC, "numero_processo": PROC, "id_documento": "doc-a"}])


@responses.activate
def test_texto_e_binario_falhando_com_motivos_diferentes():
    _mock(f"/processos/{PROC}/documentos/doc-a/texto", status=404, content_type="text/plain")
    _mock(f"/processos/{PROC}/documentos/doc-a/binario", status=500, content_type="text/plain")

    with pytest.warns(UserWarning, match="falharam") as avisos:
        out = _mk_scraper().download_documents(_docs_df(), with_binary=True)

    linha = out.iloc[0]
    assert linha["texto"] is None
    assert linha["binario"] is None
    assert linha["motivo_falha"] == "http_404"
    mensagem = str(avisos[0].message)
    assert "2 download(s) de documento falharam" in mensagem
    assert "doc-a, texto: http_404" in mensagem
    assert "doc-a, binario: retry_esgotado_500" in mensagem


# HIPÓTESE, não medida no host do PDPJ (#1393): são os corpos que o JusBR deu em 24/12/2026 (#1030).
SEM_REGISTROS_NAO_MEDIDO = json.dumps({"code": 404, "message": "Não foram encontrados registros"})
PROCESSO_INEXISTENTE_NAO_MEDIDO = json.dumps(
    {"code": 404, "message": "Processo informado não existe no ambiente consultado."}
)
ID_INVALIDO_NAO_MEDIDO = json.dumps({"code": 400, "message": "Filtro Id do Documento inválido"})


@pytest.mark.parametrize(
    ("status", "corpo", "motivo"),
    [
        (404, SEM_REGISTROS_NAO_MEDIDO, "nao_encontrado"),
        (404, PROCESSO_INEXISTENTE_NAO_MEDIDO, "http_404"),
        (404, "<html>Not Found</html>", "http_404"),
        (400, ID_INVALIDO_NAO_MEDIDO, "entrada_invalida"),
        (400, json.dumps({"code": 400, "message": "Requisição inválida"}), "http_400"),
    ],
    ids=["sem_registros", "processo_inexistente", "404_sem_mensagem", "id_invalido", "400_com_outra_mensagem"],
)
@responses.activate
def test_motivo_do_documento_sai_do_corpo(status, corpo, motivo):
    _mock(f"/processos/{PROC}/documentos/doc-a/texto", status=status, body=corpo)
    _mock(f"/processos/{PROC}/documentos/doc-a/binario", status=status, body=corpo)

    with pytest.warns(UserWarning, match=f"texto: {motivo}.*binario: {motivo}") as avisos:
        out = _mk_scraper().download_documents(_docs_df(), with_binary=True)

    assert out.iloc[0]["motivo_falha"] == motivo
    sinal = "nao_encontrado: a API respondeu 404 com a mensagem de que não há registro do documento."
    assert (sinal in str(avisos[0].message)) is (motivo == "nao_encontrado")


@responses.activate
def test_falha_passageira_do_binario_vence_o_texto_nao_encontrado():
    _mock(f"/processos/{PROC}/documentos/doc-a/texto", status=404, body=SEM_REGISTROS_NAO_MEDIDO)
    _mock(f"/processos/{PROC}/documentos/doc-a/binario", status=403)

    with pytest.warns(UserWarning, match="texto: nao_encontrado.*binario: http_403"):
        out = _mk_scraper().download_documents(_docs_df(), with_binary=True)

    assert out.iloc[0]["motivo_falha"] == "http_403"


@responses.activate
def test_texto_falho_com_binario_bom_guarda_o_motivo_do_texto():
    _mock(f"/processos/{PROC}/documentos/doc-a/texto", status=403, content_type="text/plain")
    _mock(f"/processos/{PROC}/documentos/doc-a/binario", body=b"%PDF", content_type="application/pdf")

    with pytest.warns(UserWarning, match="doc-a, texto: http_403"):
        out = _mk_scraper().download_documents(_docs_df(), with_binary=True)

    assert out.iloc[0]["texto"] is None
    assert out.iloc[0]["binario"] == b"%PDF"
    assert out.iloc[0]["motivo_falha"] == "http_403"


@responses.activate
def test_aviso_do_download_sem_retomada_tem_o_documento_que_o_bloqueio_deixou_sem_pedido():
    """O documento do processo sem pedido entra no aviso, como no da pasta.

    Antes, sem ``retomada``, o aviso saía só da lista montada nos pedidos, e
    o processo seguinte ao bloqueio ficava de fora; a linha dele já trazia o motivo.
    """
    _mock(
        f"/processos/{PROC}/documentos/doc-a/texto",
        body=WafChallengeError("PDPJ", f"{BASE_URL}/processos/{PROC}/documentos/doc-a/texto"),
    )
    docs = pd.concat([_docs_df(), _docs_df().assign(processo=OUTRO, numero_processo=OUTRO, id_documento="doc-b")])

    with pytest.warns(UserWarning, match="bloqueio_anti_bot") as avisos:
        out = _mk_scraper().download_documents(docs)

    assert out["motivo_falha"].tolist() == ["bloqueio_anti_bot", "bloqueio_anti_bot"]
    texto = " ".join(avisos_de_falha(avisos))
    assert "2 download(s) de documento falharam" in texto
    assert "doc-a, texto: bloqueio_anti_bot" in texto  # o detalhe do pedido que falhou continua
    assert f"processo {OUTRO}, documento doc-b: bloqueio_anti_bot" in texto


@responses.activate
def test_documento_sem_arquivo_deixado_sem_pedido_sai_sem_motivo_e_fora_do_aviso():
    """Como no processo consultado, o documento sem arquivo, que não seria pedido, não leva o motivo do bloqueio."""
    _mock(
        f"/processos/{PROC}/documentos/doc-a/texto",
        body=WafChallengeError("PDPJ", f"{BASE_URL}/processos/{PROC}/documentos/doc-a/texto"),
    )
    outro = _docs_df().assign(processo=OUTRO, numero_processo=OUTRO, arquivo_id="arq-b")
    outro = pd.concat([outro.assign(id_documento="doc-b"), outro.assign(id_documento="doc-c", arquivo_id=None)])
    docs = pd.concat([_docs_df().assign(arquivo_id="arq-a"), outro])

    with pytest.warns(UserWarning, match="bloqueio_anti_bot") as avisos:
        out = _mk_scraper().download_documents(docs)

    assert out["motivo_falha"].tolist() == ["bloqueio_anti_bot", "bloqueio_anti_bot", None]
    texto = " ".join(avisos_de_falha(avisos))
    assert f"processo {OUTRO}, documento doc-b: bloqueio_anti_bot" in texto
    assert "doc-c" not in texto


@responses.activate
def test_download_json_invalido_nao_se_aplica_ao_texto():
    """Texto e binário não são JSON: um 200 qualquer é conteúdo."""
    _mock(f"/processos/{PROC}/documentos/doc-a/texto", body="[]", content_type="text/plain")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        out = _mk_scraper().download_documents(_docs_df())

    assert out.iloc[0]["texto"] == "[]"
    assert out.iloc[0]["motivo_falha"] is None


# ---------------------------------------------------------------------
# origem do aviso
# ---------------------------------------------------------------------

@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_aviso_aponta_para_quem_chamou_o_metodo(metodo):
    sufixo, _sample = METODOS_DE_LISTA[metodo]
    _mock(f"/processos/{PROC}{sufixo}", status=404)

    with pytest.warns(UserWarning, match="falharam") as avisos:
        getattr(_mk_scraper(), metodo)(PROC)

    assert avisos[0].filename == __file__


@responses.activate
def test_aviso_do_download_aponta_para_quem_chamou_o_metodo():
    _mock(f"/processos/{PROC}/documentos/doc-a/texto", status=404, content_type="text/plain")

    with pytest.warns(UserWarning, match="falharam") as avisos:
        _mk_scraper().download_documents(_docs_df())

    assert avisos[0].filename == __file__


@pytest.mark.parametrize("metodo", list(METODOS_DE_LISTA))
@responses.activate
def test_falha_do_sso_interrompe_com_as_falhas_anteriores_na_nota(metodo):
    """A renovação do token falha na segunda requisição, como faria o ``AuthPdpj``."""
    sufixo, _sample = METODOS_DE_LISTA[metodo]
    _mock(f"/processos/{OUTRO}{sufixo}", status=404)
    scraper = _mk_scraper()
    chamadas = {"n": 0}

    def auth(requisicao):
        chamadas["n"] += 1
        if chamadas["n"] == 2:
            raise SsoPdpjIndisponivelError("O SSO do PJe respondeu HTTP 503 ao renovar o token; tente de novo.")
        return requisicao

    scraper.session.auth = auth

    with pytest.raises(SsoPdpjIndisponivelError) as erro:
        getattr(scraper, metodo)([OUTRO, PROC])

    notas = " ".join(notas_do_erro(erro.value))
    assert "Antes da falha do SSO, 1 consulta(s) de processo falharam" in notas


def test_nota_da_falha_da_pesquisa_entra_na_mensagem():
    """A nota do erro da página sai na mensagem do ``ColetaParcialError``, que o ``{exc!r}`` não mostrava."""
    exc = requests.HTTPError("503")
    exc.add_note("Antes da falha do SSO, 1 página(s) falharam.")

    with pytest.raises(ColetaParcialError, match=r"falhou \(HTTPError\('503'\) Antes da falha do SSO, 1 "):
        levantar_parcial_da_pesquisa([{"numeroProcesso": "1"}], 2, exc)
