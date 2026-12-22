"""Abertura do navegador da máquina (:mod:`juscraper.core.navegador`), com processo falso."""
import subprocess
import threading
from typing import Any, cast

import pytest

from juscraper.core import navegador


class _Processo:
    returncode = 0

    def __init__(self):
        self.encerrado = False

    def poll(self):
        return 0 if self.encerrado else None

    def terminate(self):
        self.encerrado = True

    def wait(self, **_kwargs):
        return 0


class _Sessao:
    def __init__(self):
        self.cancelar = threading.Event()
        self.processo = None


def test_localizar_navegador_usa_o_primeiro_instalado(mocker):
    mocker.patch.object(
        navegador.shutil, "which", side_effect=lambda nome: "/opt/chromium" if nome == "chromium" else None,
    )
    assert navegador.localizar_navegador() == "/opt/chromium"


def test_localizar_navegador_sem_nenhum_instalado_levanta(mocker):
    mocker.patch.object(navegador.shutil, "which", return_value=None)
    mocker.patch.object(navegador, "caminhos_navegador", return_value=[])
    with pytest.raises(RuntimeError, match="navegador="):
        navegador.localizar_navegador()


def test_localizar_navegador_fora_do_path_usa_o_primeiro_caminho_que_existe(mocker, tmp_path):
    instalado = tmp_path / "chrome.exe"
    instalado.write_text("", encoding="utf-8")
    mocker.patch.object(navegador.shutil, "which", return_value=None)
    mocker.patch.object(navegador, "caminhos_navegador", return_value=[str(tmp_path / "ausente.exe"), str(instalado)])
    assert navegador.localizar_navegador() == str(instalado)


def test_caminhos_no_windows_seguem_as_raizes_do_ambiente():
    ambiente = {
        "LOCALAPPDATA": r"C:\Users\ana\AppData\Local",
        "PROGRAMFILES": r"D:\Program Files",
        "PROGRAMFILES(X86)": r"D:\Program Files (x86)",
        "HOMEDRIVE": "C:",
    }
    caminhos = navegador.caminhos_navegador("win32", ambiente)
    # Instalacao por usuario primeiro, e o Chrome antes do Edge em qualquer raiz.
    assert caminhos[0] == r"C:\Users\ana\AppData\Local\Google\Chrome\Application\chrome.exe"
    assert caminhos[1] == r"D:\Program Files\Google\Chrome\Application\chrome.exe"
    assert caminhos.index(r"D:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe") > max(
        i for i, caminho in enumerate(caminhos) if caminho.endswith("chrome.exe")
    )


def test_caminhos_no_windows_sem_program_files_usam_o_homedrive():
    caminhos = navegador.caminhos_navegador("win32", {"HOMEDRIVE": "E:"})
    assert caminhos[:2] == [
        r"E:\Program Files\Google\Chrome\Application\chrome.exe",
        r"E:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]


def test_caminhos_no_windows_ignoram_variavel_vazia():
    caminhos = navegador.caminhos_navegador("win32", {"LOCALAPPDATA": "", "PROGRAMFILES": r"C:\Program Files"})
    assert caminhos == [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]


def test_caminhos_leem_o_ambiente_do_processo_por_padrao(monkeypatch):
    for nome in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "HOMEDRIVE"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\ana\AppData\Local")
    chrome = r"C:\Users\ana\AppData\Local\Google\Chrome\Application\chrome.exe"
    assert navegador.caminhos_navegador("win32")[0] == chrome


def test_caminhos_no_macos_incluem_as_aplicacoes_do_usuario():
    caminhos = navegador.caminhos_navegador("darwin", {}, casa="/Users/ana")
    assert caminhos[:2] == [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Users/ana/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    assert "/Applications/Chromium.app/Contents/MacOS/Chromium" in caminhos


def test_caminhos_no_linux_ficam_so_no_path():
    assert not navegador.caminhos_navegador("linux", {})


def test_localizar_navegador_informado_inexistente_levanta(mocker):
    mocker.patch.object(navegador.shutil, "which", return_value=None)
    with pytest.raises(RuntimeError, match="nao encontrado"):
        navegador.localizar_navegador("/nao/existe/chrome")


def test_abrir_navegador_le_a_porta_e_nao_liga_automacao(mocker, tmp_path):
    processo = _Processo()
    argumentos_recebidos = []
    kwargs_recebidos = {}

    def popen(argumentos, **kwargs):
        (tmp_path / "DevToolsActivePort").write_text("41234\n/devtools/browser/x\n", encoding="utf-8")
        argumentos_recebidos.extend(argumentos)
        kwargs_recebidos.update(kwargs)
        return processo

    mocker.patch.object(navegador.subprocess, "Popen", side_effect=popen)

    aberto, porta = navegador.abrir_navegador("/usr/bin/google-chrome", tmp_path)
    assert aberto is cast(Any, processo)
    assert porta == 41234
    assert argumentos_recebidos == [
        "/usr/bin/google-chrome",
        f"--user-data-dir={tmp_path}",
        "--remote-debugging-port=0",
        "--no-first-run",
        "--no-default-browser-check",
        "--lang=pt-BR",
        "--disable-blink-features=AutomationControlled",
        "about:blank",
    ]
    # A saida do Chrome nao pode cair no terminal ou no notebook de quem chamou.
    assert kwargs_recebidos == {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}


def test_abrir_navegador_que_fecha_ao_abrir_levanta(mocker, tmp_path):
    processo = _Processo()
    processo.encerrado = True
    mocker.patch.object(navegador.subprocess, "Popen", return_value=processo)

    with pytest.raises(RuntimeError, match="fechou logo ao abrir"):
        navegador.abrir_navegador("/usr/bin/google-chrome", tmp_path)


def test_abrir_navegador_sem_porta_no_prazo_encerra_o_processo(mocker, tmp_path):
    processo = _Processo()
    mocker.patch.object(navegador.subprocess, "Popen", return_value=processo)
    mocker.patch.object(navegador, "ESPERA_PELA_PORTA", 0.3)

    with pytest.raises(RuntimeError, match="porta de depuracao"):
        navegador.abrir_navegador("/usr/bin/google-chrome", tmp_path)

    assert processo.encerrado


def test_abrir_navegador_cancelado_encerra_o_processo(mocker, tmp_path):
    processo = _Processo()
    mocker.patch.object(navegador.subprocess, "Popen", return_value=processo)
    sessao = _Sessao()
    sessao.cancelar.set()

    with pytest.raises(RuntimeError, match="cancelada"):
        navegador.abrir_navegador("/usr/bin/google-chrome", tmp_path, sessao)

    assert sessao.processo is cast(Any, processo)
    assert processo.encerrado


def test_localizar_navegador_informado_no_path_usa_o_encontrado(mocker):
    no_path = {"chromium": "/usr/bin/chromium"}
    mocker.patch.object(navegador.shutil, "which", side_effect=no_path.get)
    assert navegador.localizar_navegador("chromium") == "/usr/bin/chromium"


def test_localizar_navegador_informado_fora_do_path_usa_o_arquivo(mocker, tmp_path):
    executavel = tmp_path / "chrome"
    executavel.write_text("", encoding="utf-8")
    mocker.patch.object(navegador.shutil, "which", return_value=None)
    assert navegador.localizar_navegador(str(executavel)) == str(executavel)


def test_encerrar_processo_ja_fechado_nao_o_termina():
    class _JaFechado(_Processo):
        def terminate(self):
            raise AssertionError("processo ja fechado nao se termina")

    processo = _JaFechado()
    processo.encerrado = True

    navegador.encerrar_navegador(cast(Any, processo))


def test_encerrar_processo_que_nao_fecha_no_prazo_o_mata():
    chamadas: list[str] = []

    class _Teimoso(_Processo):
        def terminate(self):
            chamadas.append("terminate")

        def wait(self, **kwargs):
            chamadas.append(f"wait {kwargs}")
            if kwargs:
                raise subprocess.TimeoutExpired("chrome", kwargs["timeout"])
            return 0

        def kill(self):
            chamadas.append("kill")

    navegador.encerrar_navegador(cast(Any, _Teimoso()))

    assert chamadas == ["terminate", "wait {'timeout': 10}", "kill", "wait {}"]


def test_abrir_navegador_sem_janela_passa_headless(mocker, tmp_path):
    argumentos_recebidos = []

    def popen(argumentos, **_kwargs):
        (tmp_path / "DevToolsActivePort").write_text("41234\n/devtools/browser/x\n", encoding="utf-8")
        argumentos_recebidos.extend(argumentos)
        return _Processo()

    mocker.patch.object(navegador.subprocess, "Popen", side_effect=popen)

    navegador.abrir_navegador("/usr/bin/google-chrome", tmp_path, sem_janela=True)
    assert argumentos_recebidos[-2:] == ["--headless=new", "about:blank"]


def test_abrir_navegador_tolera_o_arquivo_da_porta_em_escrita(mocker, tmp_path):
    """No Windows, ler o ``DevToolsActivePort`` enquanto o Chrome o escreve levanta ``PermissionError``."""
    mocker.patch.object(navegador.subprocess, "Popen", return_value=_Processo())
    arquivo = tmp_path / "DevToolsActivePort"
    arquivo.write_text("41234\n", encoding="utf-8")
    leituras = []
    ler_original = type(arquivo).read_text

    def ler(caminho, *args, **kwargs):
        leituras.append(caminho)
        if len(leituras) == 1:
            raise PermissionError(13, "arquivo em uso")
        return ler_original(caminho, *args, **kwargs)

    mocker.patch.object(type(arquivo), "read_text", ler)
    mocker.patch.object(navegador, "_INTERVALO_LEITURA_DA_PORTA", 0)

    _, porta = navegador.abrir_navegador("/usr/bin/google-chrome", tmp_path)
    assert porta == 41234
    assert len(leituras) == 2


def test_localizar_navegador_diz_quem_precisa_dele(mocker):
    mocker.patch.object(navegador.shutil, "which", return_value=None)
    mocker.patch.object(navegador, "caminhos_navegador", return_value=[])
    with pytest.raises(RuntimeError, match=r"^O cpopg do TJMS precisa do Google Chrome.*navegador=\.\.\.\)\.$"):
        navegador.localizar_navegador(uso="O cpopg do TJMS", parametro="TJMSScraper(navegador=...)")
