"""O aviso e o erro do ``cposg`` do TJMG conferidos por inteiro, com e sem ``retomada=``.

O teste de mutação mostrou que trocar o texto do aviso, o nome do método que
o abre, a contagem das páginas que o captcha deixou sem consulta, o rótulo de
cada falha (``falhas_da_tabela``, que sem a pasta também lê a tabela) e a unidade da pasta (o número,
e não a página) passava: os contratos casavam só um trecho da mensagem. Aqui ela é comparada inteira, e as respostas
são os samples reais de ``tests/tjmg/samples/cposg``.
"""
from __future__ import annotations

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError
from juscraper.courts.tjmg.client import TJMGScraper
from tests.tjmg._helpers import (
    MULTI,
    NAO_ENCONTRADO,
    NUMEROS_401,
    PARTES_URL,
    RESULTADO_URL,
    SINGLE,
    add_captcha_cposg,
    add_cposg,
)

TENTATIVAS = TJMGScraper.perfis_http["cposg"].max_retries

_CONSEQUENCIA = (
    "Cada uma sai com o motivo em motivo_falha: o numero numa linha so com id_cnj, a pagina de partes no recurso, "
    "com partes=None."
)
_LOTE_PAROU = (
    "O captcha falhou em 3 paginas seguidas (recusado em todas as tentativas, ou HTTP 401 mesmo depois de aceito), "
    "e o lote parou: 1 pagina(s) ficaram sem consulta, com captcha_esgotado."
)
_DE_NOVO = "Rode o cposg de novo mais tarde para os que falharam."


_AVISO_DO_LOTE_PARADO = (
    "TJMGScraper.cposg: 4 consulta(s) falharam. Falhas: processo 12345678920208130024: captcha_esgotado; "
    "processo 12345678920208130025: captcha_esgotado; processo 12345678920208130026: captcha_esgotado; "
    f"e mais 1. {_CONSEQUENCIA} {_LOTE_PAROU} {_DE_NOVO}"
)


@pytest.mark.parametrize("retomada", [False, True], ids=["sem-pasta", "com-pasta"])
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_aviso_do_lote_que_o_captcha_parou_por_inteiro(mocker, tmp_path, retomada):
    """Captcha recusado em 3 números seguidos: o 4º sai sem pedido, e o aviso diz quantos ficaram sem consulta.

    O aviso abre com ``TJMGScraper.cposg``, com ou sem a pasta.
    """
    mocker.patch("time.sleep")
    for numero in NUMEROS_401:
        add_cposg(RESULTADO_URL, numero, status=401)
    add_captcha_cposg(recusado=True)

    with pytest.warns(UserWarning, match="lote parou") as avisos:
        df = jus.scraper("tjmg", sleep_time=0).cposg(NUMEROS_401, retomada=tmp_path if retomada else None)

    assert [str(aviso.message) for aviso in avisos] == [_AVISO_DO_LOTE_PARADO]
    assert df.to_dict(orient="records") == [
        {"id_cnj": numero, "motivo_falha": "captcha_esgotado"} for numero in NUMEROS_401
    ]


@pytest.mark.parametrize("retomada", [False, True], ids=["sem-pasta", "com-pasta"])
@responses.activate
def test_aviso_rotula_o_numero_e_o_recurso_pelas_linhas(mocker, tmp_path, retomada):
    """As falhas saem das linhas da tabela, com ou sem a pasta: o aviso é o mesmo nos dois modos.

    O número sem recurso sai pelo ``id_cnj``; a página de partes, pelo número TJMG do recurso
    (``processo_interno``, como na coluna), e não pelos 17 dígitos do link.
    """
    mocker.patch("time.sleep")
    add_cposg(RESULTADO_URL, SINGLE, "resultado_single")
    for _ in range(TENTATIVAS):
        add_cposg(PARTES_URL, "10000264083767001", status=500)
    add_cposg(RESULTADO_URL, NAO_ENCONTRADO, "resultado_not_found")

    with pytest.warns(UserWarning, match="2 consulta") as avisos:
        saida = jus.scraper("tjmg", sleep_time=0).cposg_download(
            [SINGLE, NAO_ENCONTRADO], retomada=tmp_path if retomada else None
        )

    assert [str(aviso.message) for aviso in avisos] == [
        (
            "TJMGScraper.cposg_download: 2 consulta(s) falharam. Falhas: partes do recurso 1.0000.26.408376-7/001: "
            "retry_esgotado_500; processo 12345678920208130024: nao_encontrado. nao_encontrado: o portal diz nao ter "
            f"o numero. {_CONSEQUENCIA} {_DE_NOVO}"
        )
    ]
    if retomada:
        assert saida == str(tmp_path)
    else:
        assert isinstance(saida, list)
        assert [item["id_cnj"] for item in saida] == [SINGLE, NAO_ENCONTRADO]


@responses.activate
def test_lote_encerrado_com_pasta_conta_os_numeros_gravados(tmp_path):
    """O bloqueio no 1º número encerra o lote com o 2º sem consulta: o erro conta os números (itens) na pasta."""
    bloqueio = BotChallengeBlockedError("TJMG", RESULTADO_URL, bot_manager="Akamai")
    responses.add(responses.GET, RESULTADO_URL, body=bloqueio)

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("tjmg", sleep_time=0).cposg([SINGLE, MULTI], retomada=tmp_path)

    assert str(erro.value) == (
        "TJMG: a coleta parou (LoteEncerradoError('o lote parou em bloqueio_anti_bot, e 1 item(ns) ficaram sem "
        f"consulta')). O que está gravado em {tmp_path} (1 item) vai para o atributo .resultado do erro, lido da "
        "pasta no primeiro acesso; repita a mesma chamada, com a mesma retomada=, para baixar só os que faltam."
    )
    assert len(responses.calls) == 1
