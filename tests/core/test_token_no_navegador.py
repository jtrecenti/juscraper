"""O Chrome dos tokens (:mod:`juscraper.core.token_no_navegador`), com um Chrome falso atrás de um servidor CDP local.

O que vale para toda fonte: o Chrome abre no primeiro token e serve aos
seguintes; a falha, o Ctrl-C, ``fechar()`` e a coleta do objeto o fecham, e
o token seguinte abre outro; o raspador guarda um por CAPTCHA, fechado por
``close()`` e pelo ``with``. A página de cada fonte fica no teste dela
(``tests/tse/test_hcaptcha.py``, ``tests/_esaj/test_recaptcha_navegador.py``).
"""
import ast
import copy
import dataclasses
import gc
import pickle

import pytest

from juscraper.core.exceptions import BotChallengeBlockedError, NavegadorIndisponivelError
from juscraper.core.token_no_navegador import (
    CaptchaNaPagina,
    ChromeDoCaptcha,
    TokenDoCaptchaError,
    TokenNoNavegadorMixin,
)
from tests._ast_do_pacote import achados_no_pacote, nome_chamado, nomes_do_modulo, nos_da_arvore
from tests._chrome_falso import ErroNaPaginaFalsa, JanelaFechadaFalsa, montar_chrome

CAPTCHA = CaptchaNaPagina(
    fonte="TJXX", captcha="CAPTCHA", uso="a busca do TJXX", parametro='jus.scraper("tjxx", navegador=...)',
    url="https://portal.tjxx.jus.br/busca", pronto="() => true", executar="async (ms) => 'token'",
    bloqueio=("Akamai", "Access Denied"),
)


class Raspador(TokenNoNavegadorMixin):
    """O mínimo de um raspador com o Chrome dos tokens."""

    def coletar(self, n: int) -> list[str]:
        gerar = self._gerador_de_token(CAPTCHA)
        return [gerar() for _ in range(n)]


@pytest.fixture
def chrome(request, mocker):
    """Troca o Chrome por um falso; devolve uma função que monta a página."""

    def montar(tokens, titulo="Portal"):
        return montar_chrome(request, mocker, tokens, titulo=titulo)

    return montar


def test_o_chrome_abre_no_primeiro_token_e_serve_aos_seguintes(chrome):
    estado = chrome(["a", "b", "c"])
    gerador = ChromeDoCaptcha(CAPTCHA)

    assert [gerador.token(), gerador.token(), gerador.token()] == ["a", "b", "c"]
    assert estado["abrir"].call_count == 1
    assert estado["page"].urls == [CAPTCHA.url]
    # O Chrome é controlado de uma thread só, fora da de quem chama.
    assert estado["page"].threads == {"juscraper-tjxx-captcha"}
    assert not estado["processo"].encerrado

    gerador.fechar()

    assert estado["processo"].encerrado


def test_a_conexao_fica_sem_eventos_entre_os_tokens_e_a_pagina_segue_visivel(chrome):
    """Com ``Page`` ligado, os eventos da página ociosa derrubaram a conexão; ``Runtime.enable`` é detectável.

    Sem a emulação de foco, a janela minimizada deixa a página ``hidden`` e freia os timers dela
    (medido no Chrome 159 em 26/12/2026).
    """
    comandos = chrome(["a"])["page"].comandos

    with ChromeDoCaptcha(CAPTCHA) as gerador:
        gerador.token()

    assert comandos == [
        "Emulation.setFocusEmulationEnabled", "Page.enable", "Page.navigate", "Page.disable",
        "Runtime.evaluate", "Runtime.evaluate", "Runtime.evaluate",
    ]


def test_sem_token_o_chrome_nem_abre(chrome):
    estado = chrome(["a"])

    ChromeDoCaptcha(CAPTCHA).fechar()

    estado["abrir"].assert_not_called()


@pytest.mark.parametrize(
    ("falha", "erro"),
    [
        (ErroNaPaginaFalsa("prazo esgotado"), TokenDoCaptchaError),
        (JanelaFechadaFalsa(), TokenDoCaptchaError),
        ("", TokenDoCaptchaError),
        (None, TokenDoCaptchaError),
        (KeyboardInterrupt(), KeyboardInterrupt),
    ],
    ids=["desafio", "janela_fechada", "token_vazio", "token_nulo", "ctrl_c"],
)
def test_a_falha_fecha_o_chrome_e_o_token_seguinte_abre_outro(chrome, falha, erro):
    """O Chrome que falhou (desafio, janela fechada, Ctrl-C) não dá o token seguinte, que abre outro."""
    estado = chrome([falha, "b"])
    gerador = ChromeDoCaptcha(CAPTCHA)

    with pytest.raises(erro):
        gerador.token()
    assert estado["fechado"].wait(5)

    assert gerador.token() == "b"
    assert estado["abrir"].call_count == 2
    gerador.fechar()


def test_o_chrome_que_morreu_entre_dois_tokens_e_trocado_no_mesmo_pedido(chrome):
    """A janela fechada entre duas chamadas não encerra a seguinte: o token sai de um Chrome novo."""
    estado = chrome(["a", JanelaFechadaFalsa(), "b"])
    gerador = ChromeDoCaptcha(CAPTCHA)

    assert [gerador.token(), gerador.token()] == ["a", "b"]
    assert estado["abrir"].call_count == 2
    gerador.fechar()


def test_o_chrome_novo_que_tambem_falha_levanta_sem_abrir_um_terceiro(chrome):
    estado = chrome(["a", JanelaFechadaFalsa(), ErroNaPaginaFalsa("prazo esgotado")])
    gerador = ChromeDoCaptcha(CAPTCHA)
    gerador.token()

    with pytest.raises(TokenDoCaptchaError, match="desafio"):
        gerador.token()
    assert estado["abrir"].call_count == 2


def test_o_ctrl_c_no_chrome_reaproveitado_volta_sem_abrir_outro(chrome):
    estado = chrome(["a", KeyboardInterrupt()])
    gerador = ChromeDoCaptcha(CAPTCHA)
    gerador.token()

    with pytest.raises(KeyboardInterrupt):
        gerador.token()
    assert estado["abrir"].call_count == 1


def test_desafio_diz_o_que_fazer(chrome):
    chrome([ErroNaPaginaFalsa("prazo esgotado")])
    gerador = ChromeDoCaptcha(CAPTCHA)

    with pytest.raises(TokenDoCaptchaError, match="desafio") as erro:
        gerador.token()

    # Bloqueio anti-bot: encerra o lote em vez de virar a linha de cada item.
    assert isinstance(erro.value, BotChallengeBlockedError)
    assert erro.value.bot_manager == "CAPTCHA"


def test_portal_bloqueado_levanta_sem_esperar_o_widget_e_fecha_o_chrome(chrome):
    estado = chrome([], titulo="Access Denied")
    gerador = ChromeDoCaptcha(CAPTCHA)

    with pytest.raises(BotChallengeBlockedError) as erro:
        gerador.token()

    # O "Access Denied" é o bloqueio do IP: a mensagem é a padrão.
    assert erro.value.args == BotChallengeBlockedError("TJXX", CAPTCHA.url, bot_manager="Akamai").args
    assert estado["page"].esperas == []
    assert estado["fechado"].wait(5)


def test_navegador_ausente_sobe_como_veio(chrome):
    """O portal não bloqueou nada: o erro que diz o que instalar não vira ``TokenDoCaptchaError``."""
    estado = chrome(["a"])
    ausente = NavegadorIndisponivelError("A busca do TJXX precisa do Google Chrome", tribunal="TJXX")
    estado["localizar"].side_effect = ausente

    with pytest.raises(NavegadorIndisponivelError) as erro:
        ChromeDoCaptcha(CAPTCHA, navegador="/opt/chrome").token()

    assert erro.value is ausente
    estado["localizar"].assert_called_once_with(
        "/opt/chrome", uso=CAPTCHA.uso, parametro=CAPTCHA.parametro, tribunal="TJXX"
    )


def test_o_chrome_que_nao_abriu_continua_bloqueio(chrome):
    """Fechar ao abrir ou não publicar a porta pode passar: encerra o lote, sem perder as linhas."""
    estado = chrome(["a"])
    estado["abrir"].side_effect = RuntimeError("O navegador fechou logo ao abrir (codigo 1).")

    with pytest.raises(TokenDoCaptchaError, match="fechou logo ao abrir"):
        ChromeDoCaptcha(CAPTCHA).token()


def test_o_chrome_que_o_objeto_larga_fecha_na_coleta(chrome):
    """Sem ``fechar()``, a coleta do objeto (ou o fim do processo) fecha o Chrome, sem esperar por ele."""
    estado = chrome(["a"])
    gerador = ChromeDoCaptcha(CAPTCHA)
    gerador.token()

    del gerador
    gc.collect()

    assert estado["fechado"].wait(5)


def test_o_intervalo_entre_tokens_vale_para_todas_as_instancias(chrome, pausas):
    """O portal vê o navegador e o IP: o segundo Chrome da fonte espera o intervalo do primeiro."""
    chrome(["a", "b"])
    captcha = dataclasses.replace(CAPTCHA, intervalo_entre_tokens=3.0)
    primeiro, segundo = ChromeDoCaptcha(captcha), ChromeDoCaptcha(captcha)

    primeiro.token()
    segundo.token()

    assert pausas == [3.0]
    primeiro.fechar()
    segundo.fechar()


def test_o_raspador_usa_um_chrome_nas_chamadas_seguidas_e_close_o_fecha(chrome):
    estado = chrome(["a", "b", "c"])
    raspador = Raspador()

    assert raspador.coletar(2) == ["a", "b"]
    assert raspador.coletar(1) == ["c"]
    assert estado["abrir"].call_count == 1

    raspador.close()

    assert estado["processo"].encerrado


def test_depois_de_close_a_chamada_seguinte_abre_outro_chrome(chrome):
    estado = chrome(["a", "b"])
    raspador = Raspador()

    raspador.coletar(1)
    raspador.close()
    assert raspador.coletar(1) == ["b"]

    assert estado["abrir"].call_count == 2
    raspador.close()


def test_a_saida_do_with_fecha_o_chrome_tambem_com_erro(chrome):
    estado = chrome(["a"])

    def coletar() -> None:
        with Raspador() as raspador:
            raspador.coletar(1)
            raise RuntimeError("falha na coleta")

    with pytest.raises(RuntimeError, match="falha na coleta"):
        coletar()

    assert estado["processo"].encerrado


def test_o_raspador_com_o_chrome_aberto_aceita_pickle_e_deepcopy(chrome):
    """O raspador vai a um worker de ``multiprocessing``: a cópia vai sem o Chrome e abre o seu."""
    estado = chrome(["a", "b", "c"])
    raspador = Raspador(navegador="/opt/chrome")
    raspador.coletar(1)

    for copia in (pickle.loads(pickle.dumps(raspador)), copy.deepcopy(raspador)):
        assert copia.navegador == "/opt/chrome"
        copia.coletar(1)
        copia.close()

    assert estado["abrir"].call_count == 3
    raspador.close()


def test_o_navegador_do_raspador_vai_ao_chrome(chrome):
    estado = chrome(["a"])

    with Raspador(navegador="/opt/chrome") as raspador:
        raspador.coletar(1)

    assert estado["localizar"].call_args.args == ("/opt/chrome",)


DONO_DO_CHROME = "core/token_no_navegador.py"


def _cria_o_chrome(arvore: ast.Module) -> list[str]:
    criadores = {"ChromeDoCaptcha", "_Chrome", "ThreadDedicada"}
    return [
        f"{no.lineno}: {nome}"
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.Call) and (nome := nome_chamado(no)) in criadores
    ]


def test_o_chrome_dos_tokens_so_se_cria_no_core():
    """O raspador pede o token por ``self._gerador_de_token(captcha)`` e guarda o Chrome até ``close()``.

    Criado em outro lugar, o Chrome volta a abrir a cada chamada: no TJGO, 14
    aberturas em 7 minutos deixaram o IP sem resposta do Projudi (23/12/2026).
    """
    achados = achados_no_pacote(_cria_o_chrome, pistas=("ChromeDoCaptcha", "_Chrome", "ThreadDedicada"))
    achados.pop(DONO_DO_CHROME, None)
    assert not achados, (
        f"Chrome dos tokens criado fora de {DONO_DO_CHROME}: {achados}. O raspador herda TokenNoNavegadorMixin e "
        "pede a função dos tokens a self._gerador_de_token(captcha); o intervalo entre tokens vai em "
        "CaptchaNaPagina.intervalo_entre_tokens."
    )


def _contagens_de_tokens(arvore: ast.Module) -> list[str]:
    return sorted(nome for nome in nomes_do_modulo(arvore) if nome.startswith("TOKENS_POR_"))


def test_a_contagem_de_tokens_por_recusa_e_uma_so():
    """Quantos tokens a busca recusada tenta é ``TOKENS_POR_RECUSA``, do core, e não uma constante de cada fonte."""
    achados = achados_no_pacote(_contagens_de_tokens, pistas=("TOKENS_POR_",))
    assert achados.pop(DONO_DO_CHROME, None) == ["TOKENS_POR_RECUSA"]
    assert not achados, (
        f"Contagem de tokens própria de uma fonte: {achados}. Use TOKENS_POR_RECUSA de {DONO_DO_CHROME}; "
        "a fonte que precisar de outra mede e muda a de todas."
    )
