"""Testes de ``juscraper.core.failures``: o vocabulário do motivo, o aviso agregado e a nota do 401."""
from __future__ import annotations

import logging
from typing import NamedTuple

import pandas as pd
import pytest
import requests

from juscraper.aggregators._pdpj_sso.renovacao import RenovacaoPdpjError
from juscraper.core import failures
from juscraper.core.download import ErroDeGravacaoError
from juscraper.core.exceptions import (
    BloqueioAntiBotWarning,
    BotChallengeBlockedError,
    CaptchaEsgotadoError,
    CredencialRecusadaError,
    ExtraAusenteError,
    InvalidJSONResponseError,
    PaginaInesperadaError,
    RetryExhaustedError,
    TxtcaptchaAusenteError,
    WafChallengeError,
)
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    EXEMPLOS_NO_AVISO,
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_RESPOSTA_INESPERADA,
    MOTIVOS_FALHA,
    STATUS_CONSULTA_FALHA,
    Destino,
    anotar_falhas_anteriores,
    avisar_falhas,
    avisar_falhas_de_processos,
    descrever_erro,
    destino_da_falha,
    e_status,
    falhas_de_documentos,
    falhas_de_processos,
    linha_com_colunas,
    motivo_de_varios_pedidos,
    motivo_falha,
    motivo_falha_ou_inesperada,
    resumir_falhas,
    rotulo_do_documento,
    status_http,
    texto_do_erro,
)
from juscraper.utils.consulta_em_lote import LoteDeItens, consultar_em_lote, consultar_processo, linhas_de_processos
from tests._helpers import erro_http, relogio_do_intervalo, resposta_falsa


@pytest.mark.parametrize(
    ("exc", "esperado"),
    [
        (erro_http(404), "http_404"),
        (erro_http(403), "http_403"),
        (RetryExhaustedError(503, 3), "retry_esgotado_503"),
        (requests.ReadTimeout(), "timeout"),
        (requests.Timeout(), "timeout"),
        (requests.ConnectionError(), "conexao"),
        (requests.exceptions.ChunkedEncodingError(), "conexao"),
        (requests.exceptions.ContentDecodingError(), "resposta_inesperada"),
        (InvalidJSONResponseError("https://example.test", 200, 3), "json_invalido"),
        (requests.JSONDecodeError("Expecting value", "<html>", 0), "json_invalido"),
        (BotChallengeBlockedError("TRF3", "https://example.test", bot_manager="Akamai"), "bloqueio_anti_bot"),
        (WafChallengeError("TJPE", "https://example.test"), "bloqueio_anti_bot"),
    ],
)
def test_motivo_falha_por_excecao(exc, esperado):
    assert motivo_falha(exc) == esperado


def test_connect_timeout_e_conexao_e_nao_timeout():
    """``ConnectTimeout`` herda de ``ConnectionError`` e de ``Timeout``; sai ``conexao``."""
    assert isinstance(requests.ConnectTimeout(), requests.Timeout)
    assert motivo_falha(requests.ConnectTimeout()) == "conexao"


@pytest.mark.parametrize(
    "exc",
    [
        requests.TooManyRedirects(),
        requests.exceptions.InvalidURL(),
        ValueError("parse"),
        requests.HTTPError("sem resposta"),
        RetryExhaustedError(None, 3),
    ],
)
def test_motivo_falha_fora_do_vocabulario_levanta_typeerror(exc):
    with pytest.raises(TypeError) as info:
        motivo_falha(exc)
    assert info.value.__cause__ is exc


def test_vocabulario_publicado():
    assert COLUNA_MOTIVO_FALHA == "motivo_falha"
    assert set(MOTIVOS_FALHA) == {
        "http_<status>", "retry_esgotado_<status>", "timeout", "conexao", "json_invalido", "nao_encontrado",
        "sem_acordao", "nao_pdf", "resposta_inesperada", "entrada_invalida", "bloqueio_anti_bot",
        "captcha_esgotado", "limite_de_requisicoes", "erro_de_gravacao", "resposta_parcial",
        "compressao_nao_suportada", "sem_consulta",
    }


# ---------------------------------------------------------------------------
# Aviso agregado, nota do 401 e classificação das exceções
# ---------------------------------------------------------------------------


def test_resumir_falhas_cita_tres_e_conta_o_resto():
    falhas = [f"item {i}: http_500" for i in range(5)]
    resumo = resumir_falhas(falhas, "consulta(s) de processo")
    assert resumo == (
        "5 consulta(s) de processo falharam. Falhas: item 0: http_500; item 1: http_500; "
        "item 2: http_500; e mais 2."
    )
    assert EXEMPLOS_NO_AVISO == 3


def test_resumir_falhas_sem_excedente_nao_diz_e_mais():
    assert "e mais" not in resumir_falhas(["a", "b", "c"], "download(s) de documento")


def test_avisar_falhas_emite_um_aviso_com_o_metodo():
    with pytest.warns(UserWarning, match=r"^Scraper\.metodo: 1 download\(s\) de documento falharam") as avisos:
        avisar_falhas(["doc 1: timeout"], "Scraper.metodo", "download(s) de documento")
    assert len(avisos) == 1
    assert avisos[0].category is UserWarning


def test_avisar_falhas_com_bloqueio_usa_categoria_propria_mesmo_fora_dos_exemplos():
    falhas = [f"doc {i}: timeout" for i in range(EXEMPLOS_NO_AVISO)] + ["doc 9: bloqueio_anti_bot"]
    with pytest.warns(BloqueioAntiBotWarning) as avisos:
        avisar_falhas(falhas, "Scraper.metodo", "download(s) de documento")
    assert len(avisos) == 1
    assert "bloqueio_anti_bot" not in str(avisos[0].message)


def test_avisar_falhas_fecha_com_a_consequencia_pedida():
    with pytest.warns(UserWarning, match=r"falharam\. Falhas: peça 1: http_404\. Veja a coluna x\.$"):
        avisar_falhas(["peça 1: http_404"], "Scraper.metodo", "download(s) de peça", "Veja a coluna x.")


def test_avisar_falhas_explica_o_nao_encontrado_com_o_sinal_do_chamador():
    """Com ``nao_encontrado`` na lista, o aviso acaba com o sinal que o scraper passou."""
    falhas = ["processo 1: timeout", "processo 2: nao_encontrado"]
    with pytest.warns(UserWarning, match=r"nao_encontrado\. nao_encontrado: a fonte diz 404\. Veja a coluna x\.$"):
        avisar_falhas(falhas, "X.cpopg", "consulta(s)", "Veja a coluna x.", sinal_nao_encontrado="a fonte diz 404")


@pytest.mark.parametrize(
    ("falhas", "sinal"),
    [
        (["processo 1: timeout"], "a fonte diz 404"),
        (["processo 2: nao_encontrado"], None),
    ],
    ids=["sem_nao_encontrado", "sem_sinal"],
)
def test_avisar_falhas_sem_nao_encontrado_ou_sem_sinal_nao_acrescenta_frase(falhas, sinal):
    with pytest.warns(UserWarning, match=r"Veja a coluna x\.$"):
        avisar_falhas(falhas, "X.cpopg", "consulta(s)", "Veja a coluna x.", sinal_nao_encontrado=sinal)


class _ComMotivo(RuntimeError, failures.ErroComMotivo):
    motivo = "limite_de_requisicoes"


class _BaseDeFamilia(failures.ErroComMotivo):
    """Base de família que deixa o ``motivo`` para as subclasses."""


@pytest.mark.parametrize(
    ("exc", "esperado"),
    [
        (ErroDeGravacaoError(28, "No space left on device", "/pasta/1.pdf"), "erro_de_gravacao"),
        (_ComMotivo("aviso de consultas simultâneas"), "limite_de_requisicoes"),
        (_BaseDeFamilia("levantada direto"), "resposta_inesperada"),
        (CaptchaEsgotadoError("captcha"), "captcha_esgotado"),
        (OSError("leitura"), "resposta_inesperada"),
        (erro_http(404), "http_404"),
        (requests.TooManyRedirects(), "resposta_inesperada"),
        (ValueError("layout"), "resposta_inesperada"),
        (RetryExhaustedError(None, 3), "resposta_inesperada"),
        (requests.HTTPError("sem resposta"), "resposta_inesperada"),
    ],
)
def test_motivo_falha_ou_inesperada(exc, esperado):
    """É a fonte única do motivo: o erro de gravação e o ``motivo`` da ``ErroComMotivo`` saem daqui, e não de cada lote.

    O que :func:`motivo_falha` recusa (sem status ou sem resposta) sai
    ``resposta_inesperada``, em vez de levantar ``TypeError`` no ``except`` do lote.
    """
    assert motivo_falha_ou_inesperada(exc) == esperado


@pytest.mark.parametrize(
    ("motivos", "esperado"),
    [
        ((), None),
        ((None, None), None),
        (("http_404", "timeout"), "http_404"),
        (("nao_encontrado", None), "nao_encontrado"),
        (("nao_encontrado", "sem_acordao"), "nao_encontrado"),
        (("nao_encontrado", "timeout"), "timeout"),
        (("nao_encontrado", "timeout", "bloqueio_anti_bot"), "bloqueio_anti_bot"),
    ],
)
def test_motivo_de_varios_pedidos_poe_o_passageiro_antes_do_definitivo(motivos, esperado):
    assert motivo_de_varios_pedidos(*motivos) == esperado


def test_pagina_inesperada_tem_motivo_resposta_inesperada():
    erro = PaginaInesperadaError("não é a lista", tribunal="TRF3", etapa="cjsg")
    assert motivo_falha(erro) == MOTIVO_RESPOSTA_INESPERADA
    assert motivo_falha_ou_inesperada(erro) == MOTIVO_RESPOSTA_INESPERADA


def test_avisar_falhas_sem_falha_nao_avisa(recwarn):
    avisar_falhas([], "Scraper.metodo", "download(s) de documento")
    assert len(recwarn) == 0


def test_descrever_erro_traz_o_repr_e_as_notas():
    erro = ValueError("x")
    assert descrever_erro(erro) == "ValueError('x')"
    erro.add_note("Primeira.")
    erro.add_note("Segunda.")
    # Sem o ponto final, que a frase de quem chama fecha.
    assert descrever_erro(erro) == "ValueError('x') Primeira. Segunda"
    assert texto_do_erro(erro) == "x Primeira. Segunda."


def test_descrever_erro_cita_o_caminho_do_windows_com_barra_simples():
    """O ``repr`` dobra a barra invertida; o caminho citado no erro sai como o usuário o copia."""
    erro = ValueError(r"Nenhum arquivo em C:\Users\ana\cjsg\janela_2 pôde ser lido")
    assert descrever_erro(erro) == r"ValueError('Nenhum arquivo em C:\Users\ana\cjsg\janela_2 pôde ser lido')"


def test_descrever_erro_aceita_nota_que_nao_e_texto():
    """A nota fora de ``str`` (que o traceback aceita) sai pelo ``str`` dela, sem derrubar a mensagem."""
    erro = ValueError("x")
    vars(erro)["__notes__"] = [42]
    assert descrever_erro(erro) == "ValueError('x') 42"
    vars(erro)["__notes__"] = "não é lista"
    assert descrever_erro(erro) == "ValueError('x')"


def _credencial_recusada() -> CredencialRecusadaError:
    return CredencialRecusadaError("401", response=resposta_falsa(status=401))


def test_anotar_falhas_anteriores_so_com_falhas():
    com_falhas = _credencial_recusada()
    anotar_falhas_anteriores(com_falhas, ["doc 1: http_404"], "download(s) de documento")
    assert com_falhas.__notes__ == [
        "Antes do 401, 1 download(s) de documento falharam. Falhas: doc 1: http_404."
    ]

    sem_falhas = _credencial_recusada()
    anotar_falhas_anteriores(sem_falhas, [], "download(s) de documento")
    assert not hasattr(sem_falhas, "__notes__")


def test_anotar_falhas_anteriores_diz_o_que_interrompeu():
    """A falha do SSO usa a mesma nota, com o que interrompeu (``interrupcao`` da classe) no lugar do 401."""
    erro = RenovacaoPdpjError("sso")
    anotar_falhas_anteriores(erro, ["1: http_500"], "consulta(s) de processo")
    assert erro.__notes__ == ["Antes da falha do SSO, 1 consulta(s) de processo falharam. Falhas: 1: http_500."]


@pytest.mark.parametrize(
    ("exc", "status", "esperado"),
    [
        (erro_http(404), 404, True),
        (erro_http(404), 401, False),
        (requests.HTTPError("sem resposta"), 404, False),
        (RetryExhaustedError(404, 3), 404, False),
        (requests.ConnectionError(), 404, False),
    ],
)
def test_e_status(exc, status, esperado):
    """Só o ``HTTPError`` com resposta e o status pedido; o ``RetryExhaustedError`` não é ``HTTPError``."""
    assert e_status(exc, status) is esperado
    assert e_status(exc, 500, status) is esperado


@pytest.mark.parametrize(
    ("exc", "esperado"),
    [
        (erro_http(503), 503),
        (requests.HTTPError("sem resposta"), None),
        (RetryExhaustedError(503, 3), None),
        (requests.Timeout(), None),
    ],
)
def test_status_http(exc, esperado):
    assert status_http(exc) == esperado


@pytest.mark.parametrize(
    "exc",
    [
        erro_http(500),
        RetryExhaustedError(503, 3),
        requests.ReadTimeout(),
        requests.ConnectTimeout(),
        requests.ConnectionError(),
        requests.exceptions.ChunkedEncodingError(),
        requests.exceptions.ContentDecodingError(),
        InvalidJSONResponseError("https://example.test", 200, 3),
        BotChallengeBlockedError("TRF3", "https://example.test", bot_manager="Akamai"),
        WafChallengeError("TJPE", "https://example.test"),
    ],
)
def test_excecoes_de_falha_por_linha_tem_motivo(exc):
    """Toda falha de transporte e de resposta tem motivo no vocabulário e não propaga."""
    motivo_falha(exc)
    assert destino_da_falha(exc) is not Destino.PROPAGA


@pytest.mark.parametrize(
    ("exc", "motivo"),
    [
        (requests.TooManyRedirects(), MOTIVO_RESPOSTA_INESPERADA),
        (requests.exceptions.InvalidURL(), MOTIVO_RESPOSTA_INESPERADA),
        (ValueError(), MOTIVO_RESPOSTA_INESPERADA),
        (requests.JSONDecodeError("Expecting value", "", 0), "json_invalido"),
    ],
)
def test_excecoes_fora_do_vocabulario_viram_linha(exc, motivo):
    """A exceção sem motivo próprio vira linha ``resposta_inesperada``, pela matriz de falhas."""
    assert destino_da_falha(exc) is Destino.LINHA
    assert motivo_falha_ou_inesperada(exc) == motivo


def test_status_consulta_falha():
    assert STATUS_CONSULTA_FALHA == "Falha na consulta"


class _Consulta(NamedTuple):
    html: str | None
    motivo: str | None
    pecas: list[str]


def _falha(_cnj: str, motivo: str | None) -> _Consulta:
    return _Consulta(None, motivo, [])


def test_consultar_em_lote_para_no_bloqueio_e_preenche_os_seguintes(mocker):
    """O CNJ bloqueado encerra o lote; os seguintes não são consultados e recebem cada um o seu resultado."""
    pausas = relogio_do_intervalo(mocker)
    motivos = {"a": None, "b": "http_500", "c": "bloqueio_anti_bot"}
    consultados: list[str] = []

    def consultar(cnj: str) -> _Consulta:
        consultados.append(cnj)
        return _Consulta(cnj if motivos[cnj] is None else None, motivos[cnj], [])

    consultas = consultar_em_lote(["a", "b", "c", "d", "e"], LoteDeItens(consultar, _falha, sleep_time=0.5))

    assert consultados == ["a", "b", "c"]
    assert [c.motivo for c in consultas] == [None, "http_500", *["bloqueio_anti_bot"] * 3]
    assert pausas == [0.5, 0.5]  # entre a/b e b/c; nada depois do bloqueio
    assert consultas[3].pecas is not consultas[4].pecas


def test_consultar_em_lote_consulta_uma_vez_o_item_repetido(mocker):
    """O CNJ repetido na entrada tem a linha dele sem novo pedido nem espera; o que falhou por conexão é refeito."""
    pausas = relogio_do_intervalo(mocker)
    motivos = {"a": None, "b": "conexao", "c": "nao_encontrado"}
    consultados: list[str] = []

    def consultar(cnj: str) -> _Consulta:
        consultados.append(cnj)
        return _Consulta(cnj, motivos[cnj], [])

    consultas = consultar_em_lote(["a", "b", "c", "a", "b", "c"], LoteDeItens(consultar, _falha, sleep_time=1))

    assert consultados == ["a", "b", "c", "b"]
    assert [(c.html, c.motivo) for c in consultas] == [*motivos.items()] * 2
    assert consultas[0].pecas is not consultas[3].pecas
    assert pausas == [1, 1, 1]


def test_consultar_em_lote_sem_pausa_depois_do_ultimo(mocker):
    pausas = relogio_do_intervalo(mocker)
    consultas = consultar_em_lote(["a", "b"], LoteDeItens(lambda cnj: _Consulta(cnj, None, []), _falha, sleep_time=1))
    assert [c.html for c in consultas] == ["a", "b"]
    assert pausas == [1]


def test_consultar_em_lote_item_que_valido_recusa_sai_entrada_invalida_sem_consulta_nem_espera(mocker):
    """Antes, o item inválido passava pelo intervalo: sem pedido, esperava ``sleep_time`` mesmo assim."""
    pausas = relogio_do_intervalo(mocker)
    consultados: list[str] = []

    def consultar(cnj: str) -> _Consulta:
        consultados.append(cnj)
        return _Consulta(cnj, None, [])

    consultas = consultar_em_lote(
        ["a", "x", "y", "b"], LoteDeItens(consultar, _falha, sleep_time=1, valido=lambda cnj: cnj in {"a", "b"})
    )

    assert consultados == ["a", "b"]
    assert [c.motivo for c in consultas] == [None, "entrada_invalida", "entrada_invalida", None]
    assert pausas == [1]  # só entre a e b


def test_consultar_em_lote_item_que_valido_recusa_depois_do_encerramento_sai_entrada_invalida():
    """O encerramento preenche os itens seguintes com o motivo dele, menos o inválido, que sai ``entrada_invalida``.

    Repetir a chamada não muda o inválido: o motivo do bloqueio diria o contrário.
    """
    consultas = consultar_em_lote(
        ["a", "x", "b"],
        LoteDeItens(
            lambda cnj: _Consulta(cnj, MOTIVO_BLOQUEIO_ANTI_BOT, []),
            _falha,
            sleep_time=0,
            valido=lambda cnj: cnj != "x",
        ),
    )

    assert [c.motivo for c in consultas] == [MOTIVO_BLOQUEIO_ANTI_BOT, "entrada_invalida", MOTIVO_BLOQUEIO_ANTI_BOT]


def test_consultar_em_lote_passa_a_falha_o_item_recusado_e_o_deixado_pelo_encerramento_na_ordem():
    """``falha`` recebe o item sem consulta, no lugar dele: a lista de falhas montada durante o laço o anota.

    Antes, ``falha`` recebia só o motivo, e cada raspador recolocava o item
    pela posição (o STM, o TJMG) ou o anotava no ``valido`` (o PDPJ, o JusBR).
    """
    chamadas: list[tuple[str, str]] = []

    def falha(cnj: str, motivo: str | None) -> _Consulta:
        chamadas.append((f"falha {cnj}", motivo or ""))
        return _Consulta(cnj, motivo, [])

    def consultar(cnj: str) -> _Consulta:
        chamadas.append((f"consulta {cnj}", ""))
        return _Consulta(cnj, MOTIVO_BLOQUEIO_ANTI_BOT if cnj == "b" else None, [])

    consultas = consultar_em_lote(
        ["x", "a", "y", "b", "c", "z"],
        LoteDeItens(consultar, falha, sleep_time=0, valido=lambda cnj: cnj not in {"x", "y", "z"}),
    )

    assert chamadas == [
        ("falha x", "entrada_invalida"),
        ("consulta a", ""),
        ("falha y", "entrada_invalida"),
        ("consulta b", ""),
        ("falha c", MOTIVO_BLOQUEIO_ANTI_BOT),
        ("falha z", "entrada_invalida"),
    ]
    assert [c.html for c in consultas] == ["x", "a", "y", "b", "c", "z"]


def test_falhas_de_processos_le_a_coluna_e_escreve_a_celula_vazia_como_vazio():
    tabela = pd.DataFrame({"numero": ["1", None, "3"], "motivo_falha": ["timeout", "entrada_invalida", None]})

    assert falhas_de_processos(tabela, "numero") == ["processo 1: timeout", "processo (vazio): entrada_invalida"]
    assert falhas_de_processos(pd.DataFrame(), "numero") == []


def test_falhas_de_documentos_dao_o_processo_e_o_documento_da_tabela_e_das_linhas():
    """A tabela (a da pasta) e as linhas do item sem pedido dão a mesma entrada, com o rótulo do consultado."""
    linhas: list[dict[str, object]] = [
        {"numero": "1", "doc": "a", "motivo_falha": "timeout"},
        {"numero": "1", "doc": "b", "motivo_falha": None},
        {"numero": None, "doc": 7.0, "motivo_falha": "bloqueio_anti_bot"},  # o id ``float`` de CSV, sem o ``.0``
    ]
    esperadas = ["processo 1, documento a: timeout", "processo (vazio), documento 7: bloqueio_anti_bot"]

    def ler(coluna):
        return lambda linha: linha.get(coluna)

    assert falhas_de_documentos(linhas, ler("numero"), ler("doc")) == esperadas
    assert falhas_de_documentos(pd.DataFrame(linhas), ler("numero"), ler("doc")) == esperadas
    assert falhas_de_documentos(pd.DataFrame(), ler("numero"), ler("doc")) == []
    assert esperadas[0].startswith(rotulo_do_documento("1", "a"))


def test_consultar_em_lote_desconta_da_pausa_o_tempo_entre_as_consultas(mocker):
    """O intervalo conta do fim de uma consulta ao começo da seguinte: o processamento no meio abate da espera.

    O laço é o de ``IntervaloEntrePedidos``, o mesmo da divisão por data e do eSAJ.
    """
    # fim de "a" em 10.0; antes de "b", 10.4 (0,4 s gravando a pasta); fim de "b" em 11.4.
    pausas = relogio_do_intervalo(mocker, 10.0, 10.4, 11.4)
    consultar_em_lote(["a", "b"], LoteDeItens(lambda cnj: _Consulta(cnj, None, []), _falha, sleep_time=1))
    assert pausas == [pytest.approx(0.6)]


def test_consultar_em_lote_encerrar_preenche_com_o_motivo_da_ultima():
    """``encerrar`` vê as consultas feitas; os CNJs seguintes recebem o motivo da que encerrou."""
    vistas: list[int] = []

    def encerrar(consultas: list[_Consulta]) -> bool:
        vistas.append(len(consultas))
        return [c.motivo for c in consultas[-2:]] == ["captcha_esgotado"] * 2

    consultas = consultar_em_lote(
        ["a", "b", "c", "d"],
        LoteDeItens(lambda _cnj: _Consulta(None, "captcha_esgotado", []), _falha, sleep_time=0, encerrar=encerrar),
    )
    assert vistas == [1, 2]
    assert [c.motivo for c in consultas] == ["captcha_esgotado"] * 4


def _parse(html: str) -> dict[str, str]:
    if html == "quebrado":
        raise ValueError("layout novo")
    return {"processo": html}


def test_linhas_de_processos():
    """Parse ok, download que falhou e HTML recusado (sem e com motivo do download) viram uma linha cada."""
    linhas = linhas_de_processos(
        ["1", "2", "3", "4"],
        ["ok", None, "quebrado", "quebrado"],
        [None, "timeout", None, "bloqueio_anti_bot"],
        parse=_parse,
        logger=logging.getLogger("teste"),
    )
    assert linhas == [
        {"processo": "ok", "id_cnj": "1", COLUNA_MOTIVO_FALHA: None},
        {"id_cnj": "2", COLUNA_MOTIVO_FALHA: "timeout"},
        {"id_cnj": "3", COLUNA_MOTIVO_FALHA: "resposta_inesperada"},
        {"id_cnj": "4", COLUNA_MOTIVO_FALHA: "bloqueio_anti_bot"},
    ]


def test_linha_com_colunas_mantem_os_valores_e_as_chaves_de_fora():
    assert linha_com_colunas({"extra": 1, "b": 2}, ("a", "b")) == {"a": None, "b": 2, "extra": 1}
    assert list(linha_com_colunas({"extra": 1, "b": 2}, ("a", "b"))) == ["a", "b", "extra"]


def test_avisar_falhas_de_processos():
    esperado = r"X\.cpopg: 1 consulta\(s\) de processo falharam. Falhas: processo 2: timeout\."
    with pytest.warns(UserWarning, match=esperado):
        avisar_falhas_de_processos(["1", "2"], [None, "timeout"], "X.cpopg")


def test_avisar_falhas_de_processos_sem_falha_nao_avisa(recwarn):
    avisar_falhas_de_processos(["1"], [None], "X.cpopg")
    assert not recwarn.list


def _buscar(erro: BaseException | None, html: str | None = None):
    def buscar(_cnj: str) -> str | None:
        if erro is not None:
            raise erro
        return html

    return buscar


@pytest.mark.parametrize(
    ("buscar", "esperado"),
    [
        (_buscar(None, "<html>"), ("<html>", None)),
        (_buscar(None), (None, "nao_encontrado")),
        (
            _buscar(BotChallengeBlockedError("TRF6", "https://example.test", bot_manager="Akamai")),
            (None, "bloqueio_anti_bot"),
        ),
        (_buscar(requests.ReadTimeout()), (None, "timeout")),
        (_buscar(CaptchaEsgotadoError("TRF6: captcha recusado")), (None, "captcha_esgotado")),
        (_buscar(RuntimeError("formulário sem captcha")), (None, "resposta_inesperada")),
        (_buscar(KeyError("resultado")), (None, "resposta_inesperada")),
    ],
)
def test_consultar_processo(buscar, esperado):
    assert consultar_processo(buscar, "1", tribunal="TRF6", logger=logging.getLogger("teste")) == esperado


def test_consultar_processo_propaga_instalacao_quebrada():
    """O ``ImportError`` que não é de extra ausente propaga também: nenhum CNJ seguinte passaria."""
    erro = ImportError("cannot import name 'x'")
    with pytest.raises(ImportError) as capturado:
        consultar_processo(_buscar(erro), "1", tribunal="TRF6", logger=logging.getLogger("t"))
    assert capturado.value is erro


def test_consultar_processo_propaga_extra_ausente():
    erro = TxtcaptchaAusenteError("TRF6")
    with pytest.raises(ExtraAusenteError) as capturado:
        consultar_processo(_buscar(erro), "1", tribunal="TRF6", logger=logging.getLogger("t"))
    assert capturado.value is erro


def test_consultar_processo_busca_o_cnj_pedido():
    pedidos: list[str] = []

    def buscar(cnj: str) -> str:
        pedidos.append(cnj)
        return "<html>"

    consultar_processo(buscar, "0000001-02.2024.4.01.3400", tribunal="TRF1", logger=logging.getLogger("teste"))

    assert pedidos == ["0000001-02.2024.4.01.3400"]
