"""Offline contract tests for TJMG ``cposg`` (consulta processual 2a instancia).

Samples capturados de ``www4.tjmg.jus.br/juridico/sf`` em 26/09/2026:

* ``resultado_single`` — CNJ com um recurso (apelacao criminal).
* ``resultado_multi`` — CNJ com dois recursos (apelacao + embargos).
* ``resultado_segredo`` — todos os recursos em segredo de justica.
* ``resultado_baixado`` — processo fisico antigo (2010), sem "NUMERO TJMG".
* ``resultado_not_found`` — "Nenhum processo encontrado".
* ``resultado_numero_tjmg`` e ``partes_numero_tjmg`` — o recurso do ``single``
  consultado pelo numero TJMG (``listaProcessos=10000264083767001``),
  capturados em 16/11/2026, ja baixado e com os nomes anonimizados.
* ``partes_*`` — pagina "Todas as Partes/Advogados" de cada recurso
  (``partes_baixado`` e o recurso ``/002``; ``partes_baixado_1``, o agravo
  ``/001``, capturado em 14/11/2026 pelo script abaixo).
* ``captcha.png`` e ``dwr_validate.txt`` — imagem do captcha e resposta DWR 3
  que aceita o codigo, capturadas em 01/12/2026 pelo script abaixo. O 401 da
  pagina sem sessao validada e simulado so pelo status, que e o que o
  raspador le: o portal so pede o captcha em parte do dia (o 401 foi as 10h40 de 01/12/2026, e as 20h30 a
  consulta respondia sem captcha).

Recaptura: ``python -m tests.fixtures.capture.tjmg_cposg``. Os processos
evoluem no tribunal (baixa, novos recursos, anonimizacao de nomes), entao
uma recaptura pode exigir ajustar os valores esperados abaixo.
"""
from __future__ import annotations

import pandas as pd
import pytest
import requests
import responses
from pydantic import ValidationError
from responses import matchers

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.failures import EXEMPLOS_NO_AVISO
from juscraper.courts.tjmg.client import TJMGScraper
from juscraper.courts.tjmg.cposg_parse import cposg_parse, parse_partes
from juscraper.courts.tjmg.schemas import OutputCPOSGTJMG
from tests._helpers import (
    assert_unknown_kwarg_raises,
    chamadas_para,
    corpo_enviado,
    load_sample,
    load_sample_bytes,
    relogio_do_intervalo,
    timeout_enviado,
    trocar,
    urls_enviadas,
)
from tests.tjmg._helpers import FALHAS_DE_REDE, add_captcha, add_dwr

BASE = "https://www4.tjmg.jus.br/juridico/sf"
RESULTADO_URL = f"{BASE}/proc_resultado2.jsp"
PARTES_URL = f"{BASE}/proc_partes_advogados2.jsp"

EXPECTED_COLUMNS = {
    "id_cnj",
    "processo",
    "processo_interno",
    "segredo_justica",
    "situacao",
    "secretaria",
    "classe",
    "assunto",
    "orgao_julgador",
    "data_cadastramento",
    "data_distribuicao",
    "partes",
    "motivo_falha",
}


def _add(url: str, numero: str, sample: str = "", status: int = 200, *, corpo: bytes | None = None) -> None:
    """Página ``sample`` da pasta ``cposg`` (ou ``corpo``, já montado) para o ``numero`` consultado."""
    responses.add(
        responses.GET,
        url,
        body=load_sample_bytes("tjmg", f"cposg/{sample}.html") if corpo is None else corpo,
        status=status,
        content_type="text/html; charset=ISO-8859-1",
        match=[matchers.query_param_matcher({"listaProcessos": numero})],
    )


@pytest.fixture
def scraper():
    return jus.scraper("tjmg", sleep_time=0)


TENTATIVAS = TJMGScraper.perfis_http["cposg"].max_retries


@responses.activate
def test_cposg_single_returns_partes_and_advogados(scraper):
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    _add(PARTES_URL, "10000264083767001", "partes_single")

    df = scraper.cposg("0000359-79.2020.8.13.0205")

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= EXPECTED_COLUMNS
    assert len(df) == 1
    row = df.iloc[0]
    assert row["id_cnj"] == "00003597920208130205"
    assert row["processo"] == "0000359-79.2020.8.13.0205"
    assert row["processo_interno"] == "1.0000.26.408376-7/001"
    assert row["classe"] == "Apelação Criminal"
    assert row["orgao_julgador"] == "3ª CÂMARA CRIMINAL"
    assert row["situacao"] == "ATIVO"
    assert not row["segredo_justica"]
    assert str(row["data_distribuicao"]) == "2026-06-09"
    assert row["partes"][0] == {
        "tipo": "Apelante",
        "nome": "Parte Ficticia 3",
        "baixa": None,
        "advogados": [{"oab": "000000N/MG", "nome": "Advogado Ficticio 12"}],
    }
    assert [p["tipo"] for p in row["partes"]] == ["Apelante", "Apelado", "Vítima"]
    assert row["motivo_falha"] is None
    for record in df.to_dict(orient="records"):
        OutputCPOSGTJMG.model_validate(record)


@responses.activate
def test_cposg_multi_recursos_one_row_each(scraper):
    _add(RESULTADO_URL, "50003445720258130461", "resultado_multi")
    _add(PARTES_URL, "10000261492847001", "partes_multi_1")
    _add(PARTES_URL, "10000261492847002", "partes_multi_2")

    df = scraper.cposg(["5000344-57.2025.8.13.0461"])

    assert list(df["processo_interno"]) == ["1.0000.26.149284-7/001", "1.0000.26.149284-7/002"]
    assert list(df["classe"]) == ["Apelação Cível", "Embargos de Declaração-Cv"]
    apelante = df.iloc[0]["partes"][0]
    assert apelante["nome"] == "Parte Ficticia 2"
    assert [a["oab"] for a in apelante["advogados"]] == ["000000N/MG", "000000N/MG", "000000N/MG"]
    assert df.iloc[1]["partes"][1]["tipo"] == "Embargado"


@responses.activate
def test_cposg_pausa_de_sleep_time_entre_as_paginas_do_lote(mocker):
    """Cada página do lote, de resultado ou de partes, sai a ``sleep_time`` da anterior; a primeira não espera.

    Dois números, um com um recurso e outro com dois: cinco páginas, quatro pausas.
    """
    pausas = relogio_do_intervalo(mocker)
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    _add(PARTES_URL, "10000264083767001", "partes_single")
    _add(RESULTADO_URL, "50003445720258130461", "resultado_multi")
    _add(PARTES_URL, "10000261492847001", "partes_multi_1")
    _add(PARTES_URL, "10000261492847002", "partes_multi_2")

    df = jus.scraper("tjmg", sleep_time=0.25).cposg(["0000359-79.2020.8.13.0205", "5000344-57.2025.8.13.0461"])

    assert len(df) == 3
    assert len(responses.calls) == 5
    assert pausas == [0.25] * 4


@responses.activate
def test_cposg_accepts_numero_tjmg(scraper):
    _add(RESULTADO_URL, "10000264083767001", "resultado_numero_tjmg")
    _add(PARTES_URL, "10000264083767001", "partes_numero_tjmg")

    df = scraper.cposg("1.0000.26.408376-7/001")

    assert len(df) == 1
    row = df.iloc[0]
    assert row["id_cnj"] == "10000264083767001"
    assert row["processo"] == "0000359-79.2020.8.13.0205"
    assert row["processo_interno"] == "1.0000.26.408376-7/001"
    assert row["situacao"] == "BAIXADO"
    assert [(p["tipo"], p["nome"]) for p in row["partes"]] == [
        ("Apelante", "L.S.D."),
        ("Apelado", "M.P.M."),
        ("Vítima", "M.F.S."),
    ]


@responses.activate
def test_cposg_baixado_without_numero_tjmg_header(scraper):
    _add(RESULTADO_URL, "00370502120108130439", "resultado_baixado")
    _add(PARTES_URL, "10439100037050001", "partes_baixado_1")
    _add(PARTES_URL, "10439100037050002", "partes_baixado")

    df = scraper.cposg("0037050-21.2010.8.13.0439")

    assert list(df["processo_interno"]) == ["1.0439.10.003705-0/001", "1.0439.10.003705-0/002"]
    assert list(df["situacao"]) == ["BAIXADO", "BAIXADO"]
    agravante = df.iloc[0]["partes"][0]
    assert (agravante["tipo"], agravante["nome"]) == ("Agravante", "MUNICIPIO DE MURIAE")
    assert agravante["baixa"] == "30/07/2010 - REMETIDOS à COMARCA DE ORIGEM"
    apelado = df.iloc[1]["partes"][1]
    assert apelado["baixa"] == "04/05/2012 - REMETIDOS à COMARCA DE ORIGEM"
    assert apelado["nome"] == "MUNICIPIO DE MURIAE"
    assert len(apelado["advogados"]) == 2


@responses.activate
def test_cposg_segredo_skips_partes_request(scraper):
    _add(RESULTADO_URL, "50055464220238130701", "resultado_segredo")

    df = scraper.cposg("5005546-42.2023.8.13.0701")

    assert len(df) == 4
    assert df["segredo_justica"].all()
    assert df["partes"].isna().all()
    assert df["motivo_falha"].isna().all()
    assert len(responses.calls) == 1


@responses.activate
def test_cposg_not_found_keeps_id_cnj_row(scraper):
    """'Nenhum processo encontrado' sai ``nao_encontrado``, com aviso que não manda repetir a consulta."""
    _add(RESULTADO_URL, "12345678920208130024", "resultado_not_found")

    with pytest.warns(UserWarning, match="processo 12345678920208130024: nao_encontrado") as avisos:
        df = scraper.cposg("1234567-89.2020.8.13.0024")

    assert df.to_dict(orient="records") == [{"id_cnj": "12345678920208130024", "motivo_falha": "nao_encontrado"}]
    assert "o portal diz nao ter o numero" in str(avisos[0].message)
    assert "Rode o cposg de novo" not in str(avisos[0].message)


@pytest.mark.parametrize(
    "corpo",
    [
        pytest.param(
            trocar(load_sample_bytes("tjmg", "cposg/resultado_single.html"), b"0000359-79.2020.8.13.0205", b""),
            id="bloco-sem-numeracao-unica",
        ),
        pytest.param(load_sample_bytes("tjmg", "cjsg/form_acordao.html"), id="formulario-do-cjsg"),
    ],
)
@responses.activate
def test_cposg_resultado_sem_recurso_sai_resposta_inesperada(scraper, corpo):
    """Página sem bloco com a numeração única não é recurso nem número ausente: ``resposta_inesperada``, sem partes."""
    _add(RESULTADO_URL, "00003597920208130205", corpo=corpo)

    with pytest.warns(UserWarning, match="processo 00003597920208130205: resposta_inesperada"):
        df = scraper.cposg("0000359-79.2020.8.13.0205")

    assert df.to_dict(orient="records") == [{"id_cnj": "00003597920208130205", "motivo_falha": "resposta_inesperada"}]
    assert len(responses.calls) == 1


def test_cposg_rejects_unknown_kwarg(scraper):
    with pytest.raises(TypeError, match="foo"):
        scraper.cposg("0000359-79.2020.8.13.0205", foo=1)


def test_cposg_kwarg_desconhecido_texto_canonico(scraper):
    """A mensagem segue o formato canônico, com o rótulo do método e nada depois dos nomes."""
    assert_unknown_kwarg_raises(
        scraper.cposg, ["foo", "bar"], "0000359-79.2020.8.13.0205", rotulo="TJMGScraper.cposg", sugestao=False
    )


@pytest.mark.parametrize("metodo", ["cposg", "cposg_download"])
@pytest.mark.parametrize("numero", ["123", "", " ", "0000359-79.2020.8.13.0205x"])
def test_cposg_numero_solto_invalido_levanta_sem_pedido(scraper, mocker, metodo, numero):
    pedido = mocker.patch.object(scraper, "_request_with_retry")
    with pytest.raises(ValidationError, match="17 ou 20 dígitos"):
        getattr(scraper, metodo)(numero)
    pedido.assert_not_called()


@responses.activate
def test_cposg_item_invalido_da_lista_vira_entrada_invalida_sem_pedido(scraper):
    """Antes, um item inválido recusava a lista inteira; agora só ele sai ``entrada_invalida``, e os demais seguem."""
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    _add(PARTES_URL, "10000264083767001", "partes_single")

    with pytest.warns(UserWarning, match="entrada_invalida"):
        df = scraper.cposg(["0000359-79.2020.8.13.0205", "123", None])

    assert list(df["id_cnj"]) == ["00003597920208130205", "123", None]
    assert list(df["motivo_falha"].iloc[1:]) == ["entrada_invalida", "entrada_invalida"]
    assert df["processo_interno"].iloc[0] == "1.0000.26.408376-7/001"
    assert sum((c.request.url or "").startswith(RESULTADO_URL) for c in responses.calls) == 1


@pytest.mark.parametrize("falha", FALHAS_DE_REDE)
@responses.activate
def test_cposg_retries_falha_de_rede(scraper, mocker, falha):
    """Timeout e conexao derrubada ganham nova tentativa (#440)."""
    mocker.patch("time.sleep")
    responses.add(responses.GET, RESULTADO_URL, body=falha)
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    _add(PARTES_URL, "10000264083767001", "partes_single")

    df = scraper.cposg("0000359-79.2020.8.13.0205")

    assert df.iloc[0]["processo_interno"] == "1.0000.26.408376-7/001"


@responses.activate
def test_cposg_warns_when_retries_exhausted(scraper, mocker):
    mocker.patch("time.sleep")
    for _ in range(TENTATIVAS):
        responses.add(responses.GET, RESULTADO_URL, body=requests.Timeout("lento"))

    with pytest.warns(UserWarning, match="1 consulta.*processo 00003597920208130205: timeout"):
        df = scraper.cposg("0000359-79.2020.8.13.0205")

    assert df.to_dict(orient="records") == [{"id_cnj": "00003597920208130205", "motivo_falha": "timeout"}]


@responses.activate
def test_cposg_500_persistente_no_resultado_nao_aborta_lote(scraper, mocker):
    """``RetryExhaustedError`` (5xx esgotado) vira aviso e o lote segue para o proximo numero."""
    mocker.patch("time.sleep")
    for _ in range(TENTATIVAS):
        responses.add(
            responses.GET,
            RESULTADO_URL,
            status=500,
            match=[matchers.query_param_matcher({"listaProcessos": "12345678920208130024"})],
        )
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    _add(PARTES_URL, "10000264083767001", "partes_single")

    with pytest.warns(UserWarning, match="12345678920208130024"):
        df = scraper.cposg(["1234567-89.2020.8.13.0024", "0000359-79.2020.8.13.0205"])

    assert sum("12345678920208130024" in url for url in urls_enviadas()) == TENTATIVAS
    assert list(df["id_cnj"]) == ["12345678920208130024", "00003597920208130205"]
    assert pd.isna(df.iloc[0]["processo"])
    assert list(df["motivo_falha"]) == ["retry_esgotado_500", None]
    assert df.iloc[1]["processo_interno"] == "1.0000.26.408376-7/001"


@responses.activate
def test_cposg_500_persistente_nas_partes_mantem_recurso(scraper, mocker):
    """5xx esgotado na pagina de partes deixa ``partes=None`` sem perder os dados do recurso."""
    mocker.patch("time.sleep")
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    for _ in range(TENTATIVAS):
        responses.add(responses.GET, PARTES_URL, status=500)

    with pytest.warns(UserWarning, match="partes do recurso 10000264083767001: retry_esgotado_500"):
        df = scraper.cposg("0000359-79.2020.8.13.0205")

    row = df.iloc[0]
    assert row["processo_interno"] == "1.0000.26.408376-7/001"
    assert not row["segredo_justica"]
    assert row["partes"] is None
    assert row["motivo_falha"] == "retry_esgotado_500"
    OutputCPOSGTJMG.model_validate(row.to_dict())


@responses.activate
def test_cposg_500_seguido_de_timeout_divide_as_mesmas_tentativas(scraper, mocker):
    """O caso observado (500 e depois leitura travada) se resolve dentro do perfil."""
    mocker.patch("time.sleep")
    responses.add(responses.GET, RESULTADO_URL, status=500)
    responses.add(responses.GET, RESULTADO_URL, body=requests.ReadTimeout("lento"))
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    _add(PARTES_URL, "10000264083767001", "partes_single")

    df = scraper.cposg("0000359-79.2020.8.13.0205")

    assert df.iloc[0]["processo_interno"] == "1.0000.26.408376-7/001"
    assert [timeout_enviado(c.request) for c in responses.calls] == [(10, 30)] * 4


@responses.activate
def test_cposg_politica_ajusta_tentativas(mocker):
    """``politica={"cposg": ...}`` muda o numero de tentativas do cposg."""
    mocker.patch("time.sleep")
    scraper = jus.scraper("tjmg", sleep_time=0, politica={"cposg": {"max_retries": 1}})
    responses.add(responses.GET, RESULTADO_URL, body=requests.ConnectionError("reset"))

    with pytest.warns(UserWarning, match="1 consulta"):
        scraper.cposg("0000359-79.2020.8.13.0205")

    assert len(responses.calls) == 1


@responses.activate
def test_cposg_mantem_advogado_com_oab_fora_do_padrao(scraper):
    """Advogado e identificado pela estrutura da tabela, nao pelo formato da OAB."""
    partes = trocar(load_sample_bytes("tjmg", "cposg/partes_single.html"), b"000000N/MG", b"12.345-A/MG")
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    responses.add(
        responses.GET,
        PARTES_URL,
        body=partes,
        content_type="text/html; charset=ISO-8859-1",
        match=[matchers.query_param_matcher({"listaProcessos": "10000264083767001"})],
    )

    df = scraper.cposg("0000359-79.2020.8.13.0205")

    assert df.iloc[0]["partes"][0]["advogados"] == [{"oab": "12.345-A/MG", "nome": "Advogado Ficticio 12"}]


@pytest.mark.parametrize(
    ("sample", "esperado"),
    [
        pytest.param(
            "partes_single",
            [
                {
                    "tipo": "Apelante",
                    "nome": "Parte Ficticia 3",
                    "baixa": None,
                    "advogados": [{"oab": "000000N/MG", "nome": "Advogado Ficticio 12"}],
                },
                {"tipo": "Apelado", "nome": "MINISTÉRIO PÚBLICO - MPMG", "baixa": None, "advogados": []},
                {"tipo": "Vítima", "nome": "M.F.S.", "baixa": None, "advogados": []},
            ],
            id="single",
        ),
        pytest.param(
            "partes_multi_1",
            [
                {
                    "tipo": "Apelante",
                    "nome": "Parte Ficticia 2",
                    "baixa": None,
                    "advogados": [
                        {"oab": "000000N/MG", "nome": "Advogado Ficticio 8"},
                        {"oab": "000000N/MG", "nome": "Advogado Ficticio 9"},
                        {"oab": "000000N/MG", "nome": "Advogado Ficticio 10"},
                    ],
                },
                {
                    "tipo": "Apelado",
                    "nome": "VALE S/A",
                    "baixa": None,
                    "advogados": [{"oab": "00000N/MG", "nome": "Advogado Ficticio 11"}],
                },
            ],
            id="multi-1",
        ),
        pytest.param(
            "partes_multi_2",
            [
                {
                    "tipo": "Embargante",
                    "nome": "Parte Ficticia 2",
                    "baixa": None,
                    "advogados": [{"oab": "000000N/MG", "nome": "Advogado Ficticio 9"}],
                },
                {
                    "tipo": "Embargado",
                    "nome": "VALE S/A",
                    "baixa": None,
                    "advogados": [{"oab": "00000N/MG", "nome": "Advogado Ficticio 11"}],
                },
            ],
            id="multi-2",
        ),
        pytest.param(
            "partes_baixado",
            [
                {
                    "tipo": "Apelante",
                    "nome": "DEFENSORIA PÚBLICA ESTADO MINAS GERAIS",
                    "baixa": "04/05/2012 - REMETIDOS à COMARCA DE ORIGEM",
                    "advogados": [{"oab": "000D/MG", "nome": "Advogado Ficticio 1"}],
                },
                {
                    "tipo": "Apelado",
                    "nome": "MUNICIPIO DE MURIAE",
                    "baixa": "04/05/2012 - REMETIDOS à COMARCA DE ORIGEM",
                    "advogados": [
                        {"oab": "00000N/MG", "nome": "Advogado Ficticio 2"},
                        {"oab": "00000N/MG", "nome": "Advogado Ficticio 3"},
                    ],
                },
            ],
            id="baixado",
        ),
    ],
)
def test_parse_partes_preserva_campos_dos_samples_reais(sample, esperado):
    """Os samples capturados preservam tipo, nome, baixa e advogados."""
    html = load_sample("tjmg", f"cposg/{sample}.html", encoding="iso-8859-1")

    assert parse_partes(html) == esperado


@pytest.mark.parametrize("metodo", ["cposg", "cposg_download"])
@responses.activate
def test_cposg_aviso_de_falha_aponta_para_quem_chamou(scraper, mocker, metodo):
    """O ``UserWarning`` sai atribuido ao codigo do usuario, nao ao ``client.py``."""
    mocker.patch("time.sleep")
    for _ in range(TENTATIVAS):
        responses.add(responses.GET, RESULTADO_URL, status=500)

    with pytest.warns(UserWarning, match="processo 00003597920208130205: retry_esgotado_500") as avisos:
        getattr(scraper, metodo)("0000359-79.2020.8.13.0205")

    assert avisos[0].filename == __file__


@pytest.mark.parametrize(
    ("substituto", "esperado"),
    [
        pytest.param(
            b"<td>&nbsp;</td><td>&nbsp;</td></tr><tr><td>000000N/MG</td>",
            [{"oab": "000000N/MG", "nome": "Advogado Ficticio 12"}],
            id="linha-vazia-ignorada",
        ),
        pytest.param(
            b"<td></td>",
            [{"oab": None, "nome": "Advogado Ficticio 12"}],
            id="sem-oab-mantido",
        ),
    ],
)
def test_parse_partes_linhas_de_advogado_incompletas(substituto, esperado):
    """Linha com as duas celulas vazias nao vira advogado; OAB vazia com nome vira."""
    html = trocar(load_sample_bytes("tjmg", "cposg/partes_single.html"), b"<td>000000N/MG</td>", substituto)
    html = html.decode("iso-8859-1")

    assert parse_partes(html)[0]["advogados"] == esperado


def test_parse_partes_baixa_dentro_de_tag():
    """Data de baixa numa tag depois do rótulo sai em ``baixa``, e não colada ao nome."""
    original = load_sample_bytes("tjmg", "cposg/partes_baixado.html")
    baixa = b"04/05/2012 - REMETIDOS \xe0 COMARCA DE ORIGEM"
    com_tag = trocar(original, b"<b>Baixa: </b>" + baixa, b"<b>Baixa: </b><span>" + baixa + b"</span>", vezes=2)

    assert parse_partes(com_tag.decode("iso-8859-1")) == parse_partes(original.decode("iso-8859-1"))


# ---------------------------------------------------------------------------
# Captcha: o portal pede em parte do dia e responde HTTP 401 sem sessao validada
# ---------------------------------------------------------------------------


def _add_401(url: str, numero: str) -> None:
    """Pagina que o portal recusa enquanto a sessao nao validou o captcha."""
    responses.add(
        responses.GET,
        url,
        status=401,
        match=[matchers.query_param_matcher({"listaProcessos": numero})],
    )


def _add_captcha(*, recusado: bool = False) -> None:
    """Imagem e resposta DWR 3 reais do ``www4``; ``recusado`` troca o ``true`` da resposta por ``false``."""
    add_captcha(BASE, "cposg")
    dwr = load_sample_bytes("tjmg", "cposg/dwr_validate.txt")
    add_dwr(BASE, "cposg", trocar(dwr, b'"0","0",true', b'"0","0",false') if recusado else dwr)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_resolve_captcha_e_repete_resultado_no_401(scraper):
    """401 no resultado: resolve o captcha (DWR 3) na mesma sessao e repete a pagina."""
    _add_401(RESULTADO_URL, "00003597920208130205")
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    _add(PARTES_URL, "10000264083767001", "partes_single")
    _add_captcha()

    df = scraper.cposg("0000359-79.2020.8.13.0205")

    assert df.iloc[0]["processo_interno"] == "1.0000.26.408376-7/001"
    assert any(p["advogados"] for p in df.iloc[0]["partes"])
    assert len(chamadas_para("proc_resultado2.jsp")) == 2
    corpo = corpo_enviado(chamadas_para("isCaptchaValid.dwr")[0])
    assert "c0-param0=string:12345" in corpo
    assert "instanceId=0" in corpo


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_resolve_captcha_e_repete_partes_no_401(scraper):
    """A validacao que expira entre o resultado e as partes tambem e refeita."""
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    _add_401(PARTES_URL, "10000264083767001")
    _add(PARTES_URL, "10000264083767001", "partes_single")
    _add_captcha()

    df = scraper.cposg("0000359-79.2020.8.13.0205")

    assert df.iloc[0]["partes"]
    assert len(chamadas_para("proc_partes_advogados2.jsp")) == 2
    assert len(chamadas_para("isCaptchaValid.dwr")) == 1


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_captcha_recusado_vira_falha_do_numero_sem_abortar_lote(scraper, mocker):
    """Captcha recusado nas 3 tentativas: o numero sai sem dados, com aviso, e o lote segue."""
    mocker.patch("time.sleep")
    _add_401(RESULTADO_URL, "12345678920208130024")
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    _add(PARTES_URL, "10000264083767001", "partes_single")
    _add_captcha(recusado=True)

    with pytest.warns(UserWarning, match="12345678920208130024"):
        df = scraper.cposg(["1234567-89.2020.8.13.0024", "0000359-79.2020.8.13.0205"])

    assert len(chamadas_para("isCaptchaValid.dwr")) == 3
    assert list(df["id_cnj"]) == ["12345678920208130024", "00003597920208130205"]
    assert pd.isna(df.iloc[0]["processo"])
    assert list(df["motivo_falha"]) == ["captcha_esgotado", None]
    assert df.iloc[1]["processo_interno"] == "1.0000.26.408376-7/001"


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_401_que_persiste_apos_revalidar_vira_falha_do_numero(scraper, mocker):
    """Captcha aceito e 401 de novo: depois de 2 revalidacoes, o numero sai sem dados, com aviso."""
    mocker.patch("time.sleep")
    _add_401(RESULTADO_URL, "00003597920208130205")
    _add_captcha()

    with pytest.warns(UserWarning, match="processo 00003597920208130205: http_401"):
        df = scraper.cposg("0000359-79.2020.8.13.0205")

    assert df.to_dict(orient="records") == [{"id_cnj": "00003597920208130205", "motivo_falha": "http_401"}]
    assert len(chamadas_para("proc_resultado2.jsp")) == 3
    assert len(chamadas_para("isCaptchaValid.dwr")) == 2


# ---------------------------------------------------------------------------
# Disjuntor: a validacao vale para a sessao, e o captcha que falha em
# MAX_FALHAS_DE_CAPTCHA_SEGUIDAS paginas seguidas para o lote
# ---------------------------------------------------------------------------

NUMEROS_401 = ["12345678920208130024", "12345678920208130025", "12345678920208130026", "12345678920208130027"]
"""Numeros cujo resultado responde 401 (sessao sem captcha validado)."""


@pytest.mark.parametrize(
    ("recusado", "pedidos_de_resultado", "validacoes"),
    [
        pytest.param(True, 3, 9, id="captcha-recusado"),
        pytest.param(False, 9, 6, id="401-persiste-apos-captcha-aceito"),
    ],
)
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_falha_de_captcha_em_paginas_seguidas_para_o_lote(
    scraper, mocker, recusado, pedidos_de_resultado, validacoes
):
    """Falha de captcha em 3 numeros seguidos: o 4o sai sem dados e sem requisicao, e o aviso diz que o lote parou."""
    mocker.patch("time.sleep")
    for numero in NUMEROS_401:
        _add_401(RESULTADO_URL, numero)
    _add_captcha(recusado=recusado)

    with pytest.warns(UserWarning, match=r"lote parou: 1 pagina\(s\) ficaram sem consulta") as avisos:
        df = scraper.cposg(NUMEROS_401)

    assert len(avisos) == 1
    assert list(df["id_cnj"]) == NUMEROS_401
    motivo = "captcha_esgotado" if recusado else "http_401"
    assert list(df["motivo_falha"]) == [motivo] * 3 + ["captcha_esgotado"]
    assert not any(NUMEROS_401[3] in url for url in urls_enviadas())
    assert len(chamadas_para("proc_resultado2.jsp")) == pedidos_de_resultado
    assert len(chamadas_para("isCaptchaValid.dwr")) == validacoes


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_falhas_de_captcha_seguidas_contam_paginas_de_partes(scraper, mocker):
    """As paginas de partes contam: 2 partes e 1 resultado seguidos param o lote antes do numero seguinte."""
    mocker.patch("time.sleep")
    _add(RESULTADO_URL, "50003445720258130461", "resultado_multi")
    _add_401(PARTES_URL, "10000261492847001")
    _add_401(PARTES_URL, "10000261492847002")
    _add_401(RESULTADO_URL, NUMEROS_401[0])
    _add_captcha(recusado=True)

    with pytest.warns(UserWarning, match=r"lote parou: 1 pagina\(s\) ficaram sem consulta"):
        df = scraper.cposg(["5000344-57.2025.8.13.0461", NUMEROS_401[0], NUMEROS_401[1]])

    assert not any(NUMEROS_401[1] in url for url in urls_enviadas())
    assert list(df["processo_interno"].iloc[:2]) == ["1.0000.26.149284-7/001", "1.0000.26.149284-7/002"]
    assert df["partes"].iloc[:2].isna().all()
    assert list(df["motivo_falha"]) == ["captcha_esgotado"] * 4


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_sucesso_entre_falhas_de_captcha_zera_a_contagem(scraper, mocker):
    """Duas falhas de captcha, um sucesso e outra falha: o lote vai ate o fim, com o aviso comum."""
    mocker.patch("time.sleep")
    for numero in NUMEROS_401[:2] + NUMEROS_401[3:]:
        _add_401(RESULTADO_URL, numero)
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    _add(PARTES_URL, "10000264083767001", "partes_single")
    _add_captcha(recusado=True)
    numeros = [*NUMEROS_401[:2], "00003597920208130205", NUMEROS_401[3]]

    with pytest.warns(UserWarning, match="3 consulta") as avisos:
        df = scraper.cposg(numeros)

    assert "lote parou" not in str(avisos[0].message)
    assert any(NUMEROS_401[3] in url for url in urls_enviadas())
    assert len(chamadas_para("isCaptchaValid.dwr")) == 9
    assert df.loc[df["id_cnj"] == "00003597920208130205", "processo_interno"].item() == "1.0000.26.408376-7/001"


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_falha_que_nao_e_de_captcha_zera_a_contagem(scraper, mocker):
    """Duas falhas de captcha, um 500 persistente e outra falha de captcha: o lote vai ate o fim."""
    mocker.patch("time.sleep")
    for numero in NUMEROS_401[:2] + NUMEROS_401[3:]:
        _add_401(RESULTADO_URL, numero)
    for _ in range(TENTATIVAS):
        _add(RESULTADO_URL, NUMEROS_401[2], "resultado_single", status=500)
    _add_captcha(recusado=True)

    with pytest.warns(UserWarning, match="4 consulta") as avisos:
        scraper.cposg(NUMEROS_401)

    assert "lote parou" not in str(avisos[0].message)
    assert any(NUMEROS_401[3] in url for url in urls_enviadas())


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_terceira_falha_de_captcha_na_ultima_pagina_nao_diz_que_o_lote_parou(scraper, mocker):
    """Sem pagina deixada de lado, o aviso e o comum, mesmo com 3 falhas de captcha seguidas no fim."""
    mocker.patch("time.sleep")
    for numero in NUMEROS_401[:3]:
        _add_401(RESULTADO_URL, numero)
    _add_captcha(recusado=True)

    with pytest.warns(UserWarning, match="3 consulta") as avisos:
        scraper.cposg(NUMEROS_401[:3])

    assert "lote parou" not in str(avisos[0].message)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_aviso_do_lote_que_parou_resume_os_numeros(scraper, mocker):
    """Lote grande parado cedo: o aviso cita os primeiros números e conta os demais, que saem ``captcha_esgotado``."""
    mocker.patch("time.sleep")
    numeros = [f"123456789202081300{n:02d}" for n in range(10)]
    for numero in numeros[:3]:
        _add_401(RESULTADO_URL, numero)
    _add_captcha(recusado=True)

    with pytest.warns(UserWarning, match=r"lote parou: 7 pagina\(s\)") as avisos:
        df = scraper.cposg(numeros)

    mensagem = str(avisos[0].message)
    assert "10 consulta(s) falharam" in mensagem
    assert f"e mais {len(numeros) - EXEMPLOS_NO_AVISO}" in mensagem
    assert not any(numero in mensagem for numero in numeros[EXEMPLOS_NO_AVISO:])
    assert list(df["motivo_falha"]) == ["captcha_esgotado"] * len(numeros)
    assert len(chamadas_para("proc_resultado2.jsp")) == 3


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_cposg_falha_de_transporte_do_captcha_nao_para_o_lote(scraper, mocker):
    """A imagem do captcha com 500 persistente é falha de transporte: não conta para o disjuntor (limite conhecido)."""
    mocker.patch("time.sleep")
    for numero in NUMEROS_401:
        _add_401(RESULTADO_URL, numero)
    responses.add(responses.GET, f"{BASE}/captcha.svl", status=500)

    with pytest.warns(UserWarning, match="4 consulta") as avisos:
        df = scraper.cposg(NUMEROS_401)

    assert "lote parou" not in str(avisos[0].message)
    assert list(df["motivo_falha"]) == ["retry_esgotado_500"] * 4
    assert len(chamadas_para("proc_resultado2.jsp")) == 4
    assert not chamadas_para("isCaptchaValid.dwr")


# ---------------------------------------------------------------------------
# motivo_falha: do download ao parse
# ---------------------------------------------------------------------------


@responses.activate
def test_cposg_download_leva_os_motivos_e_o_parse_os_le(scraper, mocker):
    """O fluxo em duas etapas devolve a mesma coluna ``motivo_falha`` do ``cposg``."""
    mocker.patch("time.sleep")
    _add(RESULTADO_URL, "12345678920208130024", "resultado_not_found")
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    for _ in range(TENTATIVAS):
        responses.add(responses.GET, PARTES_URL, status=500)

    with pytest.warns(UserWarning, match="TJMGScraper.cposg_download: 2 consulta"):
        raw = scraper.cposg_download(["1234567-89.2020.8.13.0024", "0000359-79.2020.8.13.0205"])

    assert [(item["motivo_falha"], item["motivo_falha_partes"]) for item in raw] == [
        ("nao_encontrado", {}),
        (None, {"10000264083767001": "retry_esgotado_500"}),
    ]
    df = scraper.cposg_parse(raw)
    assert list(df["motivo_falha"]) == ["nao_encontrado", "retry_esgotado_500"]


def test_cposg_parse_le_item_sem_motivo_pela_pagina():
    """Item gravado antes de ``motivo_falha`` existir: o motivo sai da página de resultado."""
    nao_encontrado = load_sample("tjmg", "cposg/resultado_not_found.html", encoding="iso-8859-1")
    single = load_sample("tjmg", "cposg/resultado_single.html", encoding="iso-8859-1")
    raw: list[dict] = [
        {"id_cnj": "1", "resultado": nao_encontrado, "partes": {}},
        {"id_cnj": "2", "resultado": None, "partes": {}},
        {"id_cnj": "3", "resultado": single, "partes": {"10000264083767001": None}},
    ]

    df = cposg_parse(raw)

    assert df["motivo_falha"].iloc[0] == "nao_encontrado"
    assert df["motivo_falha"].iloc[1:].isna().all()


@responses.activate
def test_cposg_bloqueio_na_pagina_de_partes_encerra_o_lote(scraper):
    """O bloqueio anti-bot na página de partes encerra o lote como na de resultado: o número seguinte não é pedido."""
    _add(RESULTADO_URL, "00003597920208130205", "resultado_single")
    responses.add(responses.GET, PARTES_URL, body=BotChallengeBlockedError("TJMG", PARTES_URL, bot_manager="Akamai"))

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        df = scraper.cposg(["0000359-79.2020.8.13.0205", "5000344-57.2025.8.13.0461"])

    assert df["motivo_falha"].tolist() == ["bloqueio_anti_bot", "bloqueio_anti_bot"]
    assert not any("50003445720258130461" in url for url in urls_enviadas())
