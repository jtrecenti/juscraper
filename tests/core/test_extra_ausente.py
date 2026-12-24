"""Extra opcional ausente: ``ExtraAusenteError`` e os gates que mantêm o aviso num lugar só.

Antes, cada import de extra opcional (Playwright no WAF e no login gov.br,
``curl_cffi`` no TRF3, ``txtcaptcha``) escrevia a própria mensagem num
``ImportError`` sem tipo próprio, e os lotes deixavam propagar qualquer
``ImportError``. O pacote instalado e quebrado não é extra ausente nem, no
WAF, bloqueio. O extra ausente sai ``ExtraAusenteError``, com uma mensagem só.
"""
from __future__ import annotations

import ast
from collections.abc import Callable

import pytest
import requests

from juscraper.aggregators._pdpj_sso.login import obter_credencial_govbr
from juscraper.core.captcha import exigir_txtcaptcha
from juscraper.core.exceptions import ExtraAusenteError, TxtcaptchaAusenteError, importando_extra
from juscraper.core.tls import _importar_curl_cffi
from juscraper.core.token_no_navegador import ChromeDoCaptcha
from juscraper.core.waf import WafDoPortal, obter_waf_token, requisitar_com_renovacao
from juscraper.courts.tse.client import HCAPTCHA_DO_TSE
from tests._ast_do_pacote import (
    arvore_do_teste,
    arvores_do_pacote,
    nome_chamado,
    nome_levantado,
    nos_com_escopo,
    textos_dos_testes,
)
from tests._extra_ausente import DEPENDENCIA_QUEBRADA, simular_extra_ausente, simular_extra_quebrado
from tests._extras_reais import MODULO_DO_EXTRA
from tests._helpers import resposta_falsa

ERROS_DE_IMPORT = frozenset({"ImportError", "ModuleNotFoundError"})
ERROS_DE_EXTRA = frozenset({ExtraAusenteError.__name__, TxtcaptchaAusenteError.__name__})

#: O ``except ImportError`` que decide entre extra ausente e instalação quebrada.
REGRA = ("core/exceptions.py", "importando_extra")


def test_mensagem_com_tribunal():
    erro = ExtraAusenteError("curl_cffi", "tls", uso="a consulta processual", tribunal="TRF3", complemento="Fim.")

    assert str(erro) == (
        "TRF3: a consulta processual precisa do pacote opcional `curl_cffi`. "
        "Instale o extra que o traz: `pip install 'juscraper[tls]'`. Fim."
    )
    assert isinstance(erro, ImportError)
    assert (erro.name, erro.pacote, erro.extra, erro.tribunal) == ("curl_cffi", "curl_cffi", "tls", "TRF3")


def test_mensagem_sem_tribunal_comeca_pelo_uso():
    erro = ExtraAusenteError("playwright", "navegador", uso="o login pelo gov.br")

    assert str(erro) == (
        "O login pelo gov.br precisa do pacote opcional `playwright`. "
        "Instale o extra que o traz: `pip install 'juscraper[navegador]'`."
    )
    assert erro.tribunal is None


def _importa(corpo: list[ast.stmt]) -> bool:
    return any(
        isinstance(no, (ast.Import, ast.ImportFrom)) or nome_chamado(no) == "import_module"
        for comando in corpo
        for no in ast.walk(comando)
    )


def _captura_erro_de_import(tratador: ast.ExceptHandler) -> bool:
    tipos = tratador.type.elts if isinstance(tratador.type, ast.Tuple) else [tratador.type]
    return any(isinstance(tipo, ast.Name) and tipo.id in ERROS_DE_IMPORT for tipo in tipos)


def _so_repassa(tratador: ast.ExceptHandler) -> bool:
    """``except ImportError: raise``: o erro sobe como veio."""
    return len(tratador.body) == 1 and isinstance(tratador.body[0], ast.Raise) and tratador.body[0].exc is None


def _erros_de_import_a_mao(no: ast.AST) -> list[str]:
    """``raise ImportError`` à mão, ou ``except ImportError`` sem import no ``try`` ou que levanta o extra ausente."""
    if isinstance(no, ast.Raise) and (erro := nome_levantado(no)) in ERROS_DE_IMPORT:
        return [f"{no.lineno}: raise {erro}"]
    if not isinstance(no, (ast.Try, ast.TryStar)):
        return []
    tratadores = [t for t in no.handlers if _captura_erro_de_import(t) and not _so_repassa(t)]
    achados = [f"{t.lineno}: except ImportError sem import no try" for t in tratadores if not _importa(no.body)]
    return achados + [
        f"{t.lineno}: {nome} fora de importando_extra"
        for t in tratadores
        for filho in ast.walk(t)
        if (nome := nome_levantado(filho)) in ERROS_DE_EXTRA
    ]


def test_testes_nao_importam_o_extra_na_coleta():
    """``pytest.importorskip`` fora de um teste importa o pacote na coleta, em todo worker do xdist.

    O ``txtcaptcha`` puxa o torch no import: a decisão de pular usa
    ``importlib.util.find_spec`` num ``skipif``, ou o import fica dentro do teste.
    """
    achados = [
        f"{rel}:{no.lineno}"
        for rel, texto in textos_dos_testes().items()
        if "importorskip" in texto
        for _, no, funcao in nos_com_escopo(arvore_do_teste(rel))
        if funcao is None and isinstance(no, ast.Call) and nome_chamado(no) == "importorskip"
    ]
    assert achados == []


def test_extra_ausente_so_por_extra_ausente_error():
    """``raise ImportError(...)`` à mão não passa: o extra ausente sai ``ExtraAusenteError``.

    E ``except ImportError`` só envolve um import, ou só repassa o erro (o
    WAF): quem deixa o extra ausente propagar (lotes, peças) captura
    ``ExtraAusenteError``, e não qualquer ``ImportError``. O extra ausente sai
    de :func:`importando_extra`, a regra única entre pacote ausente e
    instalação quebrada, e não de um ``except ImportError`` de cada import.
    """
    achados = [
        f"{modulo}:{achado}"
        for modulo, arvore in arvores_do_pacote().items()
        for _, no, funcao in nos_com_escopo(arvore)
        if (modulo, getattr(funcao, "name", None)) != REGRA
        for achado in _erros_de_import_a_mao(no)
    ]
    assert achados == []


def test_importando_extra_separa_o_pacote_das_dependencias():
    erro = ExtraAusenteError("pacote", "extra", uso="o teste")

    for nome in ("pacote", "pacote.sub"):
        with pytest.raises(ExtraAusenteError) as convertido, importando_extra(erro):
            raise ModuleNotFoundError(nome, name=nome)
        assert convertido.value is erro
        assert isinstance(erro.__cause__, ModuleNotFoundError)
        assert erro.__cause__.name == nome

    originais = [
        *(ModuleNotFoundError("falhou", name=nome) for nome in ("pacotes", "greenlet", None)),
        # ``cannot import name`` (versão sem o nome) e extensão nativa que não carrega: o pacote existe.
        ImportError("cannot import name 'X' from 'pacote.sub'", name="pacote.sub"),
    ]
    for original in originais:
        with pytest.raises(ImportError) as repassado, importando_extra(erro):
            raise original
        assert repassado.value is original


def _pelo_waf() -> None:
    """:func:`obter_waf_token` chamado por :func:`requisitar_com_renovacao`, depois de um desafio do WAF."""

    def renovar() -> None:
        obter_waf_token("https://example.test", 1, tribunal="TJX")

    def enviar(_method: str, _url: str, *, on_response: Callable[[requests.Response], None]) -> requests.Response:
        resp = resposta_falsa(status=202, headers={"x-amzn-waf-action": "challenge"})
        on_response(resp)
        return resp

    requisitar_com_renovacao(enviar, "GET", "https://example.test", WafDoPortal(renovar, "TJX"))


def _token_do_tse() -> str:
    """O primeiro token do TSE, que é quando o Chrome abre e o Playwright é importado."""
    chrome = ChromeDoCaptcha(HCAPTCHA_DO_TSE)
    try:
        return chrome.token()
    finally:
        chrome.fechar()


#: Cada ponto de import de extra em ``src/``, pela função que contém o ``with importando_extra``:
#: ``(pacote, módulo que o teste do extra ausente esvazia, chamada que chega ao import)``.
PONTOS_DE_IMPORT: dict[tuple[str, str], tuple[str, str, Callable[[], object]]] = {
    ("core/waf.py", "_obtain_waf_token"): (
        "playwright",
        "playwright.sync_api",
        _pelo_waf,
    ),
    ("core/tls.py", "_importar_curl_cffi"): (
        "curl_cffi",
        "curl_cffi.requests",
        lambda: _importar_curl_cffi("TRF3"),
    ),
    ("core/captcha.py", "exigir_txtcaptcha"): ("txtcaptcha", "txtcaptcha", lambda: exigir_txtcaptcha("TJMG")),
    ("aggregators/_pdpj_sso/login.py", "_obter_credencial"): (
        "playwright",
        "playwright.sync_api",
        lambda: obter_credencial_govbr(timeout=1),
    ),
    ("core/token_no_navegador.py", "_abrir"): (
        "playwright",
        "playwright.sync_api",
        _token_do_tse,
    ),
}


def test_todo_import_de_extra_esta_na_tabela():
    """O ponto de import novo entra em :data:`PONTOS_DE_IMPORT`, e o teste abaixo o exercita."""
    pontos = {
        (modulo, funcao.name)
        for modulo, arvore in arvores_do_pacote().items()
        for _, no, funcao in nos_com_escopo(arvore)
        if funcao is not None and nome_chamado(no) == "importando_extra"
    }
    assert pontos == set(PONTOS_DE_IMPORT)


@pytest.mark.parametrize("ponto", list(PONTOS_DE_IMPORT), ids=lambda ponto: f"{ponto[0]}:{ponto[1]}")
def test_dependencia_quebrada_sobe_como_veio(monkeypatch, ponto):
    """O pacote instalado com uma dependência quebrada não vira extra ausente nem, no WAF, bloqueio."""
    pacote, _, chamar = PONTOS_DE_IMPORT[ponto]
    simular_extra_quebrado(monkeypatch, pacote)

    with pytest.raises(ImportError) as info:
        chamar()

    assert type(info.value) is ModuleNotFoundError
    assert info.value.name == DEPENDENCIA_QUEBRADA


@pytest.mark.parametrize("ponto", list(PONTOS_DE_IMPORT), ids=lambda ponto: f"{ponto[0]}:{ponto[1]}")
def test_pacote_ausente_vira_extra_ausente(monkeypatch, ponto):
    """Controle do teste acima: a mesma chamada chega ao import e, sem o pacote, sai ``ExtraAusenteError``."""
    pacote, modulo, chamar = PONTOS_DE_IMPORT[ponto]
    simular_extra_ausente(monkeypatch, modulo)

    with pytest.raises(ExtraAusenteError) as info:
        chamar()

    assert info.value.pacote == pacote
    # O extra da mensagem existe e traz o pacote: um extra renomeado sem trocar o nome aqui reprova.
    # MODULO_DO_EXTRA é a lista dos extras do pyproject.toml (gate em tests/ci_workflows/).
    assert MODULO_DO_EXTRA[info.value.extra].split(".")[0] == pacote
