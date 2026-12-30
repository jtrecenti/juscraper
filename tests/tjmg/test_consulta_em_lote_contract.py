"""Contrato da página de resultado do TJMG pedida para até 20 números de uma vez (``cposg`` e ``vinculos``, #1479).

``resultado_lote.html`` é a resposta real a cinco números, capturada em 26/12/2026 por
``tests/fixtures/capture/tjmg_cposg.py``: um processo com dois agravos de CNJ próprio, um número que não existe, um
desses agravos, um processo em segredo de justiça e um de 2010, sem o número TJMG no cabeçalho. A
referência são os samples de um número só.
"""
from __future__ import annotations

import re

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.courts.tjmg.cposg_parse import parse_resultado, separar_por_numero
from tests._helpers import linhas_com_none, relogio_do_intervalo, trocar, trocar_todas
from tests.tjmg._helpers import (
    MULTI,
    NAO_ENCONTRADO,
    NUMEROS_401,
    PARTES_URL,
    RESULTADO_URL,
    SINGLE,
    add_captcha_cposg,
    add_cposg,
    add_cposg_numero,
    numeros_consultados,
    pagina_de_resultado,
)

COM_AGRAVOS, AGRAVO, SEGREDO = "50000905320218130064", "07722407420218130000", "50055464220238130701"
ANTIGO = "00370502120108130439"
LOTE = [COM_AGRAVOS, NAO_ENCONTRADO, AGRAVO, SEGREDO, ANTIGO]
DE_UM_SO = {COM_AGRAVOS: "agravos", AGRAVO: "agravos", SEGREDO: "segredo", ANTIGO: "baixado"}
TENTATIVAS = jus.scraper("tjmg").perfis_http["cposg"].max_retries


def _pedidos() -> list[list[str]]:
    """Os números de cada pedido à página de resultado, na ordem."""
    return [numeros.split(",") for numeros in numeros_consultados()]


def _add_lote_que_falha(numeros: list[str], status: int) -> None:
    for _ in range(TENTATIVAS):
        add_cposg(RESULTADO_URL, ",".join(numeros), status=status)


def test_cada_numero_recebe_os_recursos_da_consulta_de_um_so():
    """Mesmos recursos, campos e ordem, inclusive os do agravo, que divide a base com outro número pedido."""
    paginas = separar_por_numero(pagina_de_resultado("lote"), LOTE)

    assert paginas is not None
    assert list(paginas) == LOTE
    assert paginas[NAO_ENCONTRADO] is None
    # A situação e o cartório mudam com o processo; o resto da página é o do sample de um número só.
    vivos = {"situacao", "secretaria"}
    for numero, sample in DE_UM_SO.items():
        lidos, esperados = parse_resultado(paginas[numero] or ""), parse_resultado(pagina_de_resultado(sample))
        assert [{k: v for k, v in r.items() if k not in vivos} for r in lidos] == [
            {k: v for k, v in r.items() if k not in vivos} for r in esperados
        ]
        assert f"gina</u>: {len(esperados)} </b>" in (paginas[numero] or "")


def test_numero_tjmg_recebe_so_o_recurso_dele():
    paginas = separar_por_numero(pagina_de_resultado("multi"), ["10000261492847002", MULTI])

    assert paginas is not None
    internos = [[r["processo_interno"] for r in parse_resultado(pagina or "")] for pagina in paginas.values()]
    assert internos == [["1.0000.26.149284-7/002"], ["1.0000.26.149284-7/001", "1.0000.26.149284-7/002"]]


def test_so_numeros_que_o_portal_nao_tem():
    assert separar_por_numero(pagina_de_resultado("not_found"), NUMEROS_401) == dict.fromkeys(NUMEROS_401)


@pytest.mark.parametrize(
    ("html", "numeros"),
    [
        pytest.param(
            trocar_todas(pagina_de_resultado("multi"), "paginar=-19\">", "paginar=21\"><a>"),
            [MULTI, SINGLE],
            id="com-proxima-pagina",
        ),
        pytest.param(pagina_de_resultado("lote"), LOTE[:-1], id="recurso-de-numero-que-nao-foi-pedido"),
        pytest.param(
            trocar(pagina_de_resultado("multi"), "gina</u>: 2", "gina</u>: 3"), [MULTI, SINGLE], id="recurso-faltando"
        ),
        pytest.param(trocar(pagina_de_resultado("multi"), "gina</u>: 2", "gina"), [MULTI, SINGLE], id="sem-total"),
        pytest.param("<html>Sistema em manutenção</html>", [MULTI, SINGLE], id="outra-pagina"),
    ],
)
def test_ligacao_incerta_e_recusada(html, numeros):
    assert separar_por_numero(html, numeros) is None


@responses.activate
def test_vinculos_pede_todos_juntos_com_a_tabela_da_consulta_de_um_so(mocker):
    pausas = relogio_do_intervalo(mocker)
    add_cposg(RESULTADO_URL, ",".join(LOTE), "resultado_lote")
    tjmg = jus.scraper("tjmg", sleep_time=0.25)

    with pytest.warns(UserWarning, match=r"2 consulta\(s\) falharam.*nao_encontrado"):
        df = tjmg.vinculos([*LOTE, "123"])

    assert _pedidos() == [LOTE]
    assert pausas == []
    for numero, sample in DE_UM_SO.items():
        add_cposg(RESULTADO_URL, numero, f"resultado_{sample}")
        esperado = tjmg.vinculos(numero)
        assert linhas_com_none(df[df["id_cnj"] == esperado["id_cnj"][0]]) == linhas_com_none(esperado)
    sem_dados = df[df["motivo_falha"].notna()]
    assert sem_dados["motivo_falha"].tolist() == ["nao_encontrado", "entrada_invalida"]


@responses.activate
def test_cposg_pede_os_resultados_juntos_e_as_partes_de_cada_recurso(mocker):
    relogio_do_intervalo(mocker)
    add_cposg(RESULTADO_URL, f"{MULTI},{NAO_ENCONTRADO}", "resultado_multi")
    add_cposg_numero(MULTI)
    add_cposg_numero(NAO_ENCONTRADO)
    tjmg = jus.scraper("tjmg")

    with pytest.warns(UserWarning, match="nao_encontrado"):
        junto = tjmg.cposg([MULTI, NAO_ENCONTRADO])
    assert _pedidos() == [[MULTI, NAO_ENCONTRADO]]
    assert len(responses.calls) == 3

    with pytest.warns(UserWarning, match="nao_encontrado"):
        separados = [tjmg.cposg(MULTI), tjmg.cposg(NAO_ENCONTRADO)]
    assert linhas_com_none(junto[:2]) == linhas_com_none(separados[0])
    assert junto["motivo_falha"][2] == separados[1]["motivo_falha"][0] == "nao_encontrado"


@pytest.mark.usefixtures("pausas")
@responses.activate
def test_partes_do_recurso_que_dois_numeros_dividem_sao_pedidas_uma_vez():
    """O agravo traz os mesmos quatro recursos do processo de origem."""
    add_cposg(RESULTADO_URL, f"{COM_AGRAVOS},{AGRAVO}", "resultado_agravos")
    for sequencia in range(1, 5):
        add_cposg(PARTES_URL, f"10000210772232{sequencia:03d}", "partes_single")

    df = jus.scraper("tjmg").cposg([COM_AGRAVOS, AGRAVO])

    assert len(responses.calls) == 5
    assert df["id_cnj"].tolist() == [COM_AGRAVOS] * 4 + [AGRAVO] * 4
    assert df["partes"].notna().all()


@pytest.mark.usefixtures("pausas")
@responses.activate
def test_vinte_numeros_por_pedido():
    numeros = [f"{i:07d}8920208130024" for i in range(41)]
    for lote in (numeros[:20], numeros[20:40], numeros[40:]):
        add_cposg(RESULTADO_URL, ",".join(lote), "resultado_not_found")

    with pytest.warns(UserWarning, match="41 consulta"):
        df = jus.scraper("tjmg").vinculos([*numeros, numeros[0]])

    assert [len(lote) for lote in _pedidos()] == [20, 20, 1]
    assert set(df["motivo_falha"]) == {"nao_encontrado"}


@pytest.mark.parametrize("sample", [None, "resultado_lote"], ids=["erro-500", "ligacao-incerta"])
@pytest.mark.usefixtures("pausas")
@responses.activate
def test_lote_que_falha_e_refeito_um_por_um_sem_parar_os_seguintes(mocker, monkeypatch, sample):
    mocker.patch("time.sleep")
    monkeypatch.setattr("juscraper.courts.tjmg.cposg_download.NUMEROS_POR_PEDIDO", 2)
    primeiro, segundo = [MULTI, NAO_ENCONTRADO], [SEGREDO, NUMEROS_401[1]]
    if sample is None:
        _add_lote_que_falha(primeiro, 500)
    else:
        add_cposg(RESULTADO_URL, ",".join(primeiro), sample)
    add_cposg(RESULTADO_URL, MULTI, "resultado_multi")
    add_cposg(RESULTADO_URL, NAO_ENCONTRADO, "resultado_not_found")
    add_cposg(RESULTADO_URL, ",".join(segundo), "resultado_segredo")

    with pytest.warns(UserWarning, match=r"2 consulta\(s\) falharam.*nao_encontrado"):
        df = jus.scraper("tjmg").vinculos([*primeiro, *segundo])

    assert _pedidos() == [*[primeiro] * (TENTATIVAS if sample is None else 1), [MULTI], [NAO_ENCONTRADO], segundo]
    assert df["motivo_falha"].dropna().tolist() == ["nao_encontrado"] * 2


@pytest.mark.usefixtures("pausas")
@responses.activate
def test_retomada_pede_juntos_so_os_que_faltam(mocker, tmp_path):
    """O 500 num número só, depois do lote que falhou, é o que volta ao portal, com os números que faltavam."""
    mocker.patch("time.sleep")
    numeros = [MULTI, NAO_ENCONTRADO, SEGREDO, AGRAVO]
    _add_lote_que_falha(numeros, 500)
    add_cposg(RESULTADO_URL, MULTI, "resultado_multi")
    add_cposg(RESULTADO_URL, NAO_ENCONTRADO, "resultado_not_found")
    for numero in (SEGREDO, AGRAVO):
        for _ in range(TENTATIVAS):
            add_cposg(RESULTADO_URL, numero, status=500)
    tjmg = jus.scraper("tjmg")
    with pytest.warns(UserWarning, match="retry_esgotado_500"):
        tjmg.vinculos(numeros, retomada=tmp_path / "pasta")
    feitos = len(_pedidos())
    add_cposg(RESULTADO_URL, f"{SEGREDO},{AGRAVO}", "resultado_not_found")

    with pytest.warns(UserWarning, match="nao_encontrado"):
        df = tjmg.vinculos(numeros, retomada=tmp_path / "pasta")

    assert _pedidos()[feitos:] == [[SEGREDO, AGRAVO]]
    assert df["motivo_falha"].dropna().tolist() == ["nao_encontrado"] * 3


@responses.activate
def test_bloqueio_no_lote_encerra_sem_repetir_os_numeros():
    responses.add(
        responses.GET, RESULTADO_URL, body=BotChallengeBlockedError("TJMG", RESULTADO_URL, bot_manager="Akamai")
    )

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        df = jus.scraper("tjmg", sleep_time=0).vinculos(LOTE)

    assert _pedidos() == [LOTE]
    assert set(df["motivo_falha"]) == {"bloqueio_anti_bot"}


@pytest.mark.usefixtures("txtcaptcha_falso", "pausas")
@responses.activate
def test_captcha_recusado_no_lote_conta_uma_das_tres_falhas_seguidas():
    for numeros in (",".join(NUMEROS_401), *NUMEROS_401):
        add_cposg(RESULTADO_URL, numeros, status=401)
    add_captcha_cposg(recusado=True)

    with pytest.warns(UserWarning, match=r"2 pagina\(s\) ficaram sem consulta"):
        df = jus.scraper("tjmg").vinculos(NUMEROS_401)

    assert df["motivo_falha"].tolist() == ["captcha_esgotado"] * 4
    assert _pedidos() == [NUMEROS_401, NUMEROS_401[:1], NUMEROS_401[1:2]]


# O trecho da página do HTTP 500 de 28/12/2026, 0h20 de Brasília.
FORA_DO_AR = """<p id="localizacao">&raquo; Consultas &raquo; Andamento Processual &raquo; Serviço Indisponível</p>
<p>Lembramos que nossos servidores ficam indispon&iacute;veis diariamente
dentro do per&iacute;odo de 23:00 &agrave;s 03:00 para procedimentos internos.</p>""".encode("iso-8859-1")


@pytest.mark.parametrize("metodo", ["cposg", "vinculos"])
@pytest.mark.usefixtures("pausas")
@responses.activate
def test_portal_fora_do_ar_para_o_lote_e_o_aviso_diz(metodo):
    """Antes, os números do pedido que falhava iam um por um, com todas as tentativas de cada um."""
    numeros = [f"{n:07d}8920208130024" for n in range(1, 23)]
    responses.get(RESULTADO_URL, body=FORA_DO_AR, status=500)

    with pytest.warns(UserWarning, match=r"fora do ar.*23h as 3h.*2 pagina\(s\) ficaram sem consulta") as avisos:
        df = getattr(jus.scraper("tjmg", sleep_time=0), metodo)(numeros)

    assert _pedidos() == [numeros[:20]] * TENTATIVAS
    assert len(avisos) == 1
    assert df["motivo_falha"].tolist() == ["retry_esgotado_500"] * 22


@pytest.mark.usefixtures("txtcaptcha_falso", "pausas")
@responses.activate
def test_portal_que_sai_do_ar_no_captcha_tambem_para_o_lote():
    responses.get(RESULTADO_URL, status=401)
    responses.get(re.compile(r".*/captcha\.svl"), body=FORA_DO_AR, status=500)

    with pytest.warns(UserWarning, match="fora do ar"):
        df = jus.scraper("tjmg", sleep_time=0).vinculos(LOTE)

    assert _pedidos() == [LOTE]
    assert df["motivo_falha"].tolist() == ["retry_esgotado_500"] * len(LOTE)


@pytest.mark.usefixtures("pausas")
@responses.activate
def test_portal_que_volta_nas_tentativas_nao_para_o_lote():
    add_cposg(RESULTADO_URL, ",".join(LOTE), status=500, corpo=FORA_DO_AR)
    add_cposg(RESULTADO_URL, ",".join(LOTE), "resultado_lote")

    with pytest.warns(UserWarning, match="nao_encontrado") as avisos:
        jus.scraper("tjmg", sleep_time=0).vinculos(LOTE)

    assert _pedidos() == [LOTE, LOTE]
    assert not any("fora do ar" in str(aviso.message) for aviso in avisos)
