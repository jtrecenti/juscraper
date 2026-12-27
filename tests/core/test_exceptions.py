"""Mensagem de ``BotChallengeBlockedError`` e das subclasses que descrevem outro sintoma."""
from __future__ import annotations

import copy
import pickle

import pandas as pd
import pytest
import requests

from juscraper.aggregators.falcao.download import BuscaRecusadaPeloBackendError
from juscraper.core.exceptions import (
    BotChallengeBlockedError,
    BuscaRecusadaError,
    ColetaParcialError,
    DesafioF5Error,
    ExtraAusenteError,
    HtmlForaDosLimitesError,
    InvalidJSONResponseError,
    NavegadorIndisponivelError,
    PaginaInesperadaError,
    RetryExhaustedError,
    TxtcaptchaAusenteError,
    WafChallengeError,
    causa_original,
)
from juscraper.core.sessao import CompressaoNaoSuportadaError
from juscraper.courts._esaj.acordao import AcordaoNaoEncontradoError, ProcessoNaoEncontradoError
from juscraper.courts._esaj.pasta import DocumentoNaoPdfError, PastaInesperadaError
from juscraper.courts.tjmt.download import TJMTJSONInvalidoError
from juscraper.courts.tjrs.parse import TJRSBuscaError
from tests._helpers import resposta_falsa

URL = "https://example.test/consulta"


def test_mensagem_padrao_nomeia_o_bot_manager_sem_status():
    erro = BotChallengeBlockedError("Falcao", URL, reference="18.abc", bot_manager="CloudFront")
    assert erro.args == (
        (f"O bot manager (CloudFront) do Falcao bloqueou a requisição em {URL}, provavelmente "
        "limitando o seu IP — aguarde alguns minutos antes de tentar de novo ou troque de IP "
        "(VPN, hotspot). Reference: 18.abc."),
    )


def test_bot_manager_e_obrigatorio():
    with pytest.raises(TypeError, match="bot_manager"):
        BotChallengeBlockedError("TRF3", URL)  # type: ignore[call-arg]  # a falta de bot_manager é o que se testa


def test_mensagem_substitui_o_texto_padrao():
    erro = BotChallengeBlockedError("TRF6", URL, bot_manager="F5", mensagem="desafio JavaScript")
    assert erro.args == ("desafio JavaScript",)
    assert (erro.tribunal, erro.url, erro.bot_manager, erro.reference) == ("TRF6", URL, "F5", None)


def test_waf_challenge_passa_a_propria_mensagem():
    renovado = WafChallengeError("TJPE", URL)
    sem_cookie = WafChallengeError("TJPE", URL, motivo="cookie nao emitido")
    (mensagem_renovado,) = renovado.args
    (mensagem_sem_cookie,) = sem_cookie.args
    assert "renovacao do cookie" in mensagem_renovado
    assert mensagem_sem_cookie.endswith("nao foi obtido: cookie nao emitido")
    assert "403" not in mensagem_renovado + mensagem_sem_cookie
    assert (renovado.tribunal, renovado.url) == ("TJPE", URL)
    assert renovado.bot_manager == sem_cookie.bot_manager == "AWS WAF"


def test_desafio_f5_passa_a_propria_mensagem():
    erro = DesafioF5Error("TRF6", URL, "Confira o User-Agent.")
    (mensagem,) = erro.args
    assert mensagem.startswith(f"O bot manager (F5) do TRF6 serviu um desafio JavaScript em {URL}")
    assert mensagem.endswith("não resolve o desafio. Confira o User-Agent.")
    assert "403" not in mensagem
    assert isinstance(erro, BotChallengeBlockedError)
    assert (erro.tribunal, erro.bot_manager) == ("TRF6", "F5")


@pytest.mark.parametrize(
    "erro",
    [
        BotChallengeBlockedError("TRF3", URL, reference="18.abc", bot_manager="Akamai"),
        BotChallengeBlockedError("Falcao", URL, bot_manager="CloudFront", mensagem="bloqueio"),
        WafChallengeError("TJPE", URL, motivo="cookie nao emitido"),
        DesafioF5Error("TRF6", URL, "dica"),
        InvalidJSONResponseError(URL, 200, 3, content_type="text/html", snippet="<html>"),
        TJMTJSONInvalidoError(URL, 200, 3, content_type="text/html", snippet="<html>"),
        InvalidJSONResponseError(URL, 200, 1, "application/json", "[]", forma_errada=True),
        TJMTJSONInvalidoError(URL, 200, 1, "application/json", "[]", forma_errada=True),
        RetryExhaustedError(503, 3),
        ProcessoNaoEncontradoError("1000000-00.2024.8.26.0001", "não existe"),
        AcordaoNaoEncontradoError("1000000-00.2024.8.26.0001", "sem acórdão"),
        DocumentoNaoPdfError("123", "não é PDF"),
        PastaInesperadaError("123", "sem parametros"),
        TJRSBuscaError("Cannot parse", codigo=400),
        PaginaInesperadaError("não é a lista", tribunal="TRF3", etapa="cjsg", pagina=2, url=URL),
        BuscaRecusadaError("Preencha ao menos um campo.", tribunal="TJSP", etapa="cjpg", url=URL),
        HtmlForaDosLimitesError("O HTML tem 60 MB"),
        TxtcaptchaAusenteError("TJMG"),
        ExtraAusenteError("playwright", "navegador", uso="o login pelo gov.br", complemento="Ou passe um token."),
        CompressaoNaoSuportadaError(URL, "gzip, br", ("br",)),
        NavegadorIndisponivelError("STF", "do Chromium", "playwright install chromium", "Ou passe um cookie."),
    ],
    ids=["padrao", "mensagem", "waf", "f5", "json", "tjmt-json", "json-forma", "tjmt-json-forma", "retry",
         "esaj-processo", "esaj-acordao", "esaj-nao-pdf", "esaj-pasta", "tjrs", "pagina-inesperada",
         "busca-recusada", "html-fora-dos-limites", "txtcaptcha-ausente", "extra-ausente", "compressao",
         "navegador-indisponivel"],
)
@pytest.mark.parametrize("copiar", [lambda e: pickle.loads(pickle.dumps(e)), copy.copy, copy.deepcopy])
def test_erro_com_init_proprio_sobrevive_a_pickle_e_copy(erro, copiar):
    """``args`` só guarda a mensagem; o ``__init__`` pede outros argumentos."""
    copia = copiar(erro)
    assert type(copia) is type(erro)
    assert copia.args == erro.args
    assert vars(copia) == vars(erro)
    assert str(copia) == str(erro)
    # ``name`` e ``msg`` do ``ImportError`` não ficam no ``__dict__``.
    assert getattr(copia, "name", None) == getattr(erro, "name", None)
    assert getattr(copia, "msg", None) == getattr(erro, "msg", None)


@pytest.mark.parametrize(
    "erro",
    [ProcessoNaoEncontradoError("1000000-00.2024.8.26.0001", "não existe"), TJRSBuscaError("Cannot parse")],
    ids=["esaj", "tjrs"],
)
@pytest.mark.parametrize("copiar", [lambda e: pickle.loads(pickle.dumps(e)), copy.copy, copy.deepcopy])
def test_erro_com_init_proprio_preserva_causa(erro, copiar):
    try:
        raise erro from ValueError("causa original")
    except type(erro) as capturado:
        copia = copiar(capturado)

    assert type(copia) is type(erro)
    assert copia.args == erro.args
    assert vars(copia) == vars(erro)
    assert type(copia.__cause__) is ValueError
    assert copia.__cause__.args == ("causa original",)


@pytest.mark.parametrize("copiar", [lambda e: pickle.loads(pickle.dumps(e)), copy.copy, copy.deepcopy])
def test_recusa_que_tambem_e_http_error_sobrevive_a_pickle_e_copy(copiar):
    """O formato do objeto é o do ``OSError``, base do ``requests.HTTPError``, e não o do ``ValueError``.

    ``_recriar_sem_init`` usa o ``__new__`` da base em C (``ValueError.__new__`` levantaria ``TypeError``) e
    repõe ``args``, que o ``OSError`` de ``__init__`` próprio deixa vazio.
    """
    erro = BuscaRecusadaPeloBackendError("Erro", response=resposta_falsa(status=400, url=URL))

    copia = copiar(erro)

    assert type(copia) is type(erro)
    assert copia.args == erro.args == ('Falcao pesquisa: o portal recusou a busca: "Erro"',)
    assert str(copia) == str(erro)
    assert (copia.mensagem_do_portal, copia.tribunal, copia.etapa, copia.url) == ("Erro", "Falcao", "pesquisa", URL)
    assert copia.response.status_code == 400


def test_pagina_inesperada_e_capturada_como_os_erros_que_substitui():
    """Quem capturava ``ValueError`` (contagem) ou ``RuntimeError`` (TRF3) continua capturando."""
    erro = PaginaInesperadaError("x", tribunal="STM", etapa="contagem")
    assert isinstance(erro, ValueError)
    assert isinstance(erro, RuntimeError)
    assert (erro.tribunal, erro.etapa, erro.pagina, erro.url) == ("STM", "contagem", None, None)


def test_busca_recusada_traz_a_mensagem_do_portal():
    """A recusa é uma página inesperada com o texto do portal na mensagem."""
    erro = BuscaRecusadaError("Preencha ao menos um campo.", tribunal="TJSP", etapa="cjpg", url=URL)
    assert isinstance(erro, PaginaInesperadaError)
    assert erro.args == ('TJSP cjpg: o portal recusou a busca: "Preencha ao menos um campo."',)
    assert (erro.mensagem_do_portal, erro.tribunal, erro.etapa, erro.url) == (
        "Preencha ao menos um campo.", "TJSP", "cjpg", URL,
    )


def test_bloqueio_guarda_a_referencia_do_bot_manager():
    erro = BotChallengeBlockedError("TRF1", "https://pje1g.trf1.jus.br/consulta", "18.6f2e", bot_manager="Akamai")

    assert erro.reference == "18.6f2e"
    assert str(erro).endswith(" Reference: 18.6f2e.")


def test_json_invalido_junta_o_inicio_do_corpo_a_mensagem():
    erro = InvalidJSONResponseError("https://exemplo.test/api", 200, 3, "text/html", "<html>erro</html>")

    assert str(erro) == (
        "Resposta sem JSON válido em https://exemplo.test/api após 3 tentativa(s) "
        "(status 200, content-type 'text/html'). Início do corpo: '<html>erro</html>'"
    )


def test_json_invalido_sem_corpo_fica_so_com_o_contexto():
    erro = InvalidJSONResponseError("https://exemplo.test/api", 200, 1)

    assert str(erro) == (
        "Resposta sem JSON válido em https://exemplo.test/api após 1 tentativa(s) (status 200, content-type None)."
    )


def test_json_fora_da_forma_diz_que_o_corpo_e_json():
    """O corpo é JSON válido: a mensagem aponta a forma, não um corpo quebrado."""
    erro = InvalidJSONResponseError("https://exemplo.test/api", 200, 1, "application/json", "[]", forma_errada=True)

    assert erro.forma_errada
    assert str(erro) == (
        "Resposta JSON fora da forma esperada em https://exemplo.test/api após 1 tentativa(s) "
        "(status 200, content-type 'application/json'). Início do corpo: '[]'"
    )


@pytest.mark.parametrize("classe", [InvalidJSONResponseError, TJMTJSONInvalidoError])
def test_json_invalido_de_pickle_antigo_nao_e_forma_errada(classe):
    """O estado de antes do atributo não traz ``forma_errada``; o default de classe responde."""
    erro = classe.__new__(classe)
    erro.__setstate__({"url": URL, "status_code": 200, "attempts": 1, "content_type": None, "snippet": None})

    assert erro.forma_errada is False


def test_estado_antigo_so_com_o_dicionario_restaura_os_atributos():
    """Pickle de antes da causa encadeada guardava só ``__dict__`` como estado."""
    erro = RetryExhaustedError.__new__(RetryExhaustedError)
    erro.__setstate__({"status_code": 503, "attempts": 4})

    assert (erro.status_code, erro.attempts) == (503, 4)
    assert erro.__cause__ is None


def _parcial(mensagem: str, falhas: list | None = None) -> ColetaParcialError:
    return ColetaParcialError(mensagem, resultado=pd.DataFrame(), falhas=falhas or [])


def test_causa_original_percorre_as_etapas_ate_a_falha():
    """Do de fora ao de dentro e dele à falha, quantas etapas houver."""
    falha = requests.ConnectionError("caiu")
    de_dentro, do_meio, de_fora = _parcial("dentro"), _parcial("meio"), _parcial("fora")
    de_dentro.__cause__, do_meio.__cause__, de_fora.__cause__ = falha, de_dentro, do_meio

    assert causa_original(de_fora) is falha
    assert causa_original(de_dentro) is falha


def test_causa_original_sem_cause_segue_a_primeira_falha():
    falha = requests.HTTPError("404")
    de_dentro = _parcial("dentro", [(None, None, falha)])
    de_fora = _parcial("fora", [(None, None, falha)])
    de_fora.__cause__ = de_dentro

    assert causa_original(de_fora) is falha
    # A janela do auto-chunk que falhou em parte entra em ``.falhas`` com o próprio parcial.
    assert causa_original(_parcial("auto_chunk", [("2024-01-01", "2024-01-31", de_dentro)])) is falha


def test_causa_original_sem_falha_volta_o_proprio_parcial_e_outra_excecao_como_veio():
    sem_nada = _parcial("vazio")
    outra = ValueError("outra")

    assert causa_original(sem_nada) is sem_nada
    assert causa_original(outra) is outra


def test_causa_original_nao_entra_em_laco_na_cadeia_circular():
    a, b = _parcial("a"), _parcial("b")
    a.__cause__, b.__cause__ = b, a

    assert causa_original(a) in {a, b}
