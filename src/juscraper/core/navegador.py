"""O Chrome da máquina aberto como processo comum, ligado pela porta de depuração (CDP).

Os portais que recusam o navegador lançado pelo ``launch()`` do Playwright,
marcado como automatizado, aceitam o Chrome instalado aberto como processo
comum, com perfil temporário: o captcha do gov.br (``auth_govbr()``, via
:mod:`juscraper.core.cdp`) e os CAPTCHAs de TSE, TJGO e TJMS (via Playwright
ligado por CDP). Aqui ficam a procura do executável, a abertura, o encerramento
e o atalho do Playwright sobre CDP; o que cada fonte faz na página fica com ela.
"""
from __future__ import annotations

import os
import shutil
import subprocess  # nosec B404  # o Popen do navegador (ver abrir_navegador)
import sys
import tempfile
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import ModuleType
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - só o verificador de tipos lê este bloco
    # Só para anotar: o Playwright é dependência opcional, importada por quem chama.
    from playwright.sync_api import BrowserContext, Page

# Prazo para o navegador recem-aberto publicar a porta de depuracao.
ESPERA_PELA_PORTA = 30.0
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


class SessaoDoNavegador:
    """Estado que quem chama divide com o worker: o pedido de cancelamento e o navegador aberto."""

    def __init__(self) -> None:
        """Começa sem cancelamento e sem navegador."""
        self.cancelar = threading.Event()
        self.processo: subprocess.Popen[bytes] | None = None

    def cancelar_e_fechar(self) -> None:
        """Pede ao worker que pare e fecha o navegador, sem esperar por ele."""
        self.cancelar.set()
        # So ``terminate``, sem esperar: quem cancela quer o controle de volta ja.
        # Com o navegador fechado, a chamada do Playwright em que o worker estiver
        # falha e o worker termina.
        if self.processo is not None and self.processo.poll() is None:
            self.processo.terminate()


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


def localizar_navegador(navegador: str | None, *, uso: str, parametro: str) -> str:
    """Devolve o executável do navegador: o informado ou o primeiro instalado.

    Args:
        navegador: Executável informado por quem chama; ``None`` procura um instalado.
        uso: O que precisa do navegador, para a mensagem de erro.
        parametro: Onde informar o executável, para a mensagem de erro.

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
    raise RuntimeError(
        f"{uso[:1].upper()}{uso[1:]} precisa do Google Chrome, Chromium ou Microsoft Edge instalado. "
        f"Instale um deles ou informe o executavel em {parametro}."
    )


def abrir_navegador(
    executavel: str,
    perfil: Path,
    sessao: SessaoDoNavegador | None = None,
) -> tuple[subprocess.Popen[bytes], int]:
    """Abre o navegador como processo comum, no perfil temporário ``perfil``, e devolve o processo e a porta CDP.

    Raises:
        RuntimeError: Quando o navegador fecha, não publica a porta no prazo ou a sessão é cancelada.
    """
    # Sem ``with``: o processo sobrevive a esta funcao e e encerrado por ``encerrar_navegador``.
    # O executavel vem de ``localizar_navegador`` e a lista vai sem shell.
    processo = subprocess.Popen(  # nosec B603  # pylint: disable=consider-using-with  # noqa: S603 - lista sem shell, ver acima
        [
            executavel,
            f"--user-data-dir={perfil}",
            "--remote-debugging-port=0",
            "--no-first-run",
            "--no-default-browser-check",
            "--lang=pt-BR",
            # Com a porta de depuracao aberta, o Chrome liga ``navigator.webdriver``;
            # sem esta flag o captcha do gov.br recusa a resposta da pessoa.
            "--disable-blink-features=AutomationControlled",
            "about:blank",
        ],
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
            raise RuntimeError("Abertura do navegador cancelada.")
        if processo.poll() is not None:
            raise RuntimeError(f"O navegador {executavel} fechou logo ao abrir (codigo {processo.returncode}).")
        linhas = _linhas_do_arquivo_da_porta(arquivo_porta)
        # A porta só vale com a segunda linha (o caminho do navegador): o arquivo em escrita pode ter só parte dela.
        if len(linhas) >= 2 and linhas[0].isdigit():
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
    except (FileNotFoundError, PermissionError):
        return []


def encerrar_navegador(processo: subprocess.Popen[bytes]) -> None:
    """Encerra o navegador aberto por :func:`abrir_navegador`, se ainda estiver aberto."""
    if processo.poll() is not None:
        return
    processo.terminate()
    try:
        processo.wait(timeout=10)
    except subprocess.TimeoutExpired:
        processo.kill()
        processo.wait()


@contextmanager
def contexto_por_cdp(
    sync_api: ModuleType, executavel: str, *, prefixo: str, sessao: SessaoDoNavegador
) -> Iterator[BrowserContext]:
    """Abre o navegador num perfil temporário e entrega o contexto do Playwright ligado a ele por CDP.

    Na saída, desliga o Playwright, encerra o navegador e apaga o perfil, nessa ordem.

    Args:
        sync_api: O ``playwright.sync_api`` que quem chama importou (extra opcional ``navegador``).
        executavel: O de :func:`localizar_navegador`.
        prefixo: Prefixo da pasta do perfil temporário.
        sessao: Recebe o processo, para o cancelamento de quem chama fechá-lo.
    """
    # ``ignore_cleanup_errors``: no Windows, processos filhos do navegador podem
    # segurar arquivos do perfil por um instante, e o erro da limpeza trocaria o
    # resultado já obtido por uma exceção.
    with tempfile.TemporaryDirectory(prefix=prefixo, ignore_cleanup_errors=True) as diretorio:
        processo, porta = abrir_navegador(executavel, Path(diretorio), sessao)
        try:
            with sync_api.sync_playwright() as pw:
                contexto: BrowserContext = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{porta}").contexts[0]
                yield contexto
        finally:
            encerrar_navegador(processo)


def primeira_pagina(contexto: BrowserContext) -> Page:
    """A aba que o navegador abriu com ``about:blank`` ou, sem ela, uma nova."""
    return contexto.pages[0] if contexto.pages else contexto.new_page()
