"""O Chrome, Chromium ou Edge da máquina, aberto como processo comum e ligado por CDP.

Serve ao login pelo gov.br (:mod:`juscraper.aggregators._pdpj_sso.login`) e ao
token do reCAPTCHA do cpopg do TJMS (:mod:`juscraper.courts.tjms.recaptcha`).
O navegador abre como processo comum, sem o ``launch()`` do Playwright, que o
marca como automatizado, e o Playwright só se conecta pela porta de depuração.
"""
from __future__ import annotations

import os
import shutil
import subprocess  # nosec B404
import sys
import threading
import time
from collections.abc import Mapping
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Protocol

ESPERA_PELA_PORTA = 30.0
"""Prazo, em segundos, para o navegador recém-aberto publicar a porta de depuração."""

# Intervalo entre as leituras do arquivo da porta, no disco local; não é requisição ao portal.
_INTERVALO_LEITURA_DA_PORTA = 0.2

_NOMES_NAVEGADOR = (
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
    "microsoft-edge", "microsoft-edge-stable", "chrome", "msedge",
)
# No macOS e no Windows o executavel costuma ficar fora do PATH. Cada sufixo
# e procurado abaixo de cada raiz de instalacao, na ordem de preferencia dos
# navegadores (Chrome antes do Edge em qualquer raiz).
_SUFIXOS_MACOS = (
    "Google Chrome.app/Contents/MacOS/Google Chrome",
    "Chromium.app/Contents/MacOS/Chromium",
    "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)
_SUFIXOS_WINDOWS = (
    r"Google\Chrome\Application\chrome.exe",
    r"Microsoft\Edge\Application\msedge.exe",
)


class AberturaCancelavel(Protocol):
    """Quem pode cancelar a abertura do navegador e recebe o processo aberto (o login pelo gov.br)."""

    cancelar: threading.Event
    processo: subprocess.Popen[bytes] | None


def caminhos_navegador(sistema: str = sys.platform, ambiente: Mapping[str, str] | None = None,
                       casa: str | None = None) -> list[str]:
    """Lista os caminhos de instalação do Chrome, Chromium e Edge fora do PATH.

    No Windows, usa as raízes do Playwright (``LOCALAPPDATA``, ``PROGRAMFILES``,
    ``PROGRAMFILES(X86)`` e, por último, ``HOMEDRIVE``), ignorando variável vazia;
    no macOS, ``/Applications`` e ``~/Applications``.
    """
    if sistema == "darwin":
        pastas = [PurePosixPath("/Applications"), PurePosixPath(casa or Path.home()) / "Applications"]
        return [str(pasta / sufixo) for sufixo in _SUFIXOS_MACOS for pasta in pastas]
    if sistema == "win32":
        raizes = _raizes_windows(os.environ if ambiente is None else ambiente)
        return [str(PureWindowsPath(raiz, sufixo)) for sufixo in _SUFIXOS_WINDOWS for raiz in raizes]
    return []


def _raizes_windows(ambiente: Mapping[str, str]) -> list[str]:
    """Raízes de instalação do Windows, na ordem descrita em :func:`caminhos_navegador`."""
    variaveis = ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)")
    raizes = [ambiente[nome] for nome in variaveis if ambiente.get(nome)]
    unidade = ambiente.get("HOMEDRIVE")
    if unidade:
        raizes += [unidade + "\\Program Files", unidade + "\\Program Files (x86)"]
    return raizes


def localizar_navegador(
    navegador: str | None = None,
    *,
    uso: str = "O login pelo gov.br",
    parametro: str | None = "auth_govbr(navegador=...)",
) -> str:
    """Devolve o executável do navegador: o informado ou o primeiro instalado.

    Args:
        navegador: Executável informado por quem usa; ``None`` procura um instalado.
        uso: O que precisa do navegador, no começo da mensagem de erro.
        parametro: Onde quem usa informa o executável; ``None`` quando não há onde.

    Raises:
        RuntimeError: Quando nenhum Chrome, Chromium ou Edge é encontrado.
    """
    if navegador is not None:
        encontrado = shutil.which(navegador) or (navegador if Path(navegador).is_file() else None)
        if encontrado is None:
            raise RuntimeError(f"Navegador nao encontrado: {navegador}")
        return encontrado
    for nome in _NOMES_NAVEGADOR:
        encontrado = shutil.which(nome)
        if encontrado is not None:
            return encontrado
    for caminho in caminhos_navegador():
        if Path(caminho).is_file():
            return caminho
    onde = f" ou informe o executavel em {parametro}" if parametro is not None else ""
    raise RuntimeError(
        f"{uso} precisa do Google Chrome, Chromium ou Microsoft Edge instalado. Instale um deles{onde}."
    )


def abrir_navegador(
    executavel: str,
    perfil: Path,
    sessao: AberturaCancelavel | None = None,
    *,
    sem_janela: bool = False,
) -> tuple[subprocess.Popen[bytes], int]:
    """Abre o navegador como processo comum, no perfil temporário ``perfil``, e devolve o processo e a porta CDP.

    Args:
        executavel: O executável de :func:`localizar_navegador`.
        perfil: Pasta do perfil, vazia; quem chama a apaga depois de :func:`encerrar_navegador`.
        sessao: Quando dada, recebe o processo assim que ele abre, e o pedido
            de cancelamento dela encerra o navegador durante a espera da porta.
        sem_janela: Com ``True``, abre sem janela (``--headless=new``).

    Raises:
        RuntimeError: Quando o navegador fecha, não publica a porta no prazo ou a abertura é cancelada.
    """
    argumentos = [
        executavel,
        f"--user-data-dir={perfil}",
        "--remote-debugging-port=0",
        "--no-first-run",
        "--no-default-browser-check",
        "--lang=pt-BR",
        # Com a porta de depuracao aberta, o Chrome liga ``navigator.webdriver``;
        # sem esta flag o captcha do gov.br recusa a resposta da pessoa.
        "--disable-blink-features=AutomationControlled",
    ]
    if sem_janela:
        argumentos.append("--headless=new")
    # Sem ``with``: o processo sobrevive a esta funcao e e encerrado por ``encerrar_navegador``.
    # O executavel vem de ``localizar_navegador`` e a lista vai sem shell.
    processo = subprocess.Popen(  # nosec B603  # pylint: disable=consider-using-with  # noqa: S603 - lista sem shell, ver acima
        [*argumentos, "about:blank"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if sessao is not None:
        sessao.processo = processo
    arquivo_porta = perfil / "DevToolsActivePort"
    prazo = time.monotonic() + ESPERA_PELA_PORTA
    while time.monotonic() < prazo:
        if sessao is not None and sessao.cancelar.is_set():
            encerrar_navegador(processo)
            raise RuntimeError("A abertura do navegador foi cancelada.")
        if processo.poll() is not None:
            raise RuntimeError(f"O navegador {executavel} fechou logo ao abrir (codigo {processo.returncode}).")
        linhas = _linhas_do_arquivo_da_porta(arquivo_porta)
        if linhas and linhas[0].isdigit():
            return processo, int(linhas[0])
        time.sleep(_INTERVALO_LEITURA_DA_PORTA)
    encerrar_navegador(processo)
    raise RuntimeError(f"O navegador {executavel} nao abriu a porta de depuracao em {ESPERA_PELA_PORTA:.0f}s.")


def _linhas_do_arquivo_da_porta(arquivo: Path) -> list[str]:
    """As linhas do ``DevToolsActivePort``; vazio enquanto ele não existe ou o navegador o escreve.

    No Windows, ler o arquivo no instante em que o navegador o escreve levanta
    ``PermissionError``; a leitura seguinte o acha pronto.
    """
    try:
        return arquivo.read_text(encoding="utf-8").split()
    except OSError:
        return []


def encerrar_navegador(processo: subprocess.Popen[bytes]) -> None:
    """Encerra o navegador aberto por :func:`abrir_navegador`; o que não fecha em 10 s é morto."""
    if processo.poll() is not None:
        return
    processo.terminate()
    try:
        processo.wait(timeout=10)
    except subprocess.TimeoutExpired:
        processo.kill()
        processo.wait()
