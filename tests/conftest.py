"""Shared pytest fixtures for juscraper tests.

Test-level helpers live in ``tests/_helpers.py`` so they can be imported by
per-tribunal test files (pytest does not import ``conftest.py`` as a regular
module). Fixtures are kept here so pytest picks them up automatically.
"""
from __future__ import annotations

import asyncio
import contextlib
import functools
import gc
import importlib
import ipaddress
import itertools
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import warnings
import weakref
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import requests
from requests.adapters import BaseAdapter
from urllib3.response import HTTPResponse

import juscraper
from juscraper.core.exceptions import BloqueioAntiBotWarning, BotChallengeBlockedError, ColetaParcialError
from juscraper.core.token_no_navegador import ChromeDoCaptcha
from tests._ctrl_c import esperar_que_terminem
from tests._extra_ausente import simular_extra_ausente
from tests._saidas_guardadas import VARIAVEL_DAS_SAIDAS, VARIAVEL_DO_MUTMUT
from tests._txtcaptcha_falso import TxtcaptchaFalso

# Habilita a fixture ``pytester`` (sessões pytest isoladas) usada por
# ``tests/test_anti_bot_marker.py`` para exercitar o hook ``anti_bot`` abaixo.
pytest_plugins = ["pytester"]

#: Prazo, em segundos, de cada teste ``integration`` (ver ``pytest_collection_modifyitems``).
PRAZO_INTEGRACAO = 600

# Dentro de um hook, o git exporta GIT_DIR, GIT_INDEX_FILE e outras variáveis
# que apontam para o repositório de quem commita. Os testes que criam
# repositórios temporários (gates de lint e complexidade, passos do CI)
# gravariam nele commits, refs e core.hooksPath. Limpar ao importar o conftest
# cobre fixtures de qualquer escopo e cada worker do xdist.
if any(nome.startswith("GIT_") for nome in os.environ):
    for _variavel in subprocess.run(
        ["git", "rev-parse", "--local-env-vars"], capture_output=True, encoding="utf-8", check=True,
    ).stdout.split():
        os.environ.pop(_variavel, None)

# O commit solta um ``git maintenance`` em segundo plano, que cria e apaga arquivos em
# ``.git`` enquanto o teste copia ou apaga o repositório temporário. Vem depois da limpeza
# acima, que tira do ambiente o ``GIT_CONFIG_COUNT``.
os.environ.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="maintenance.auto", GIT_CONFIG_VALUE_0="false")

# O Python que um teste abre num subprocesso escreve em UTF-8, como o teste o lê
# (``encoding="utf-8"``); no Windows, o padrão do pipe é a página de código.
os.environ["PYTHONIOENCODING"] = "utf-8"


def _importar_a_fatia(raiz: Path, posicao: int, total: int) -> None:
    """Importa a fatia ``posicao`` de ``total`` dos ``test_*.py`` de ``raiz``.

    Sem os ``.pyc`` do pytest (o CI, a worktree nova), os workers do xdist coletavam os mesmos arquivos na mesma
    ordem, e cada um reescrevia os ``assert`` de todos. Com a fatia, cada um acha prontos os ``.pyc`` das outras. A
    coleta segue igual: o módulo que falha ou avisa aqui sai do ``sys.modules``, e ela o importa de novo e relata.
    """
    arquivos = sorted(raiz.rglob("test_*.py"))
    fatia = arquivos[len(arquivos) * posicao // total : len(arquivos) * (posicao + 1) // total]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for arquivo in fatia:
            with contextlib.suppress(Exception, SystemExit, pytest.skip.Exception, pytest.fail.Exception):
                importlib.import_module(".".join(arquivo.relative_to(raiz.parent).with_suffix("").parts))


@pytest.hookimpl(wrapper=True)
def pytest_collection(session: pytest.Session) -> Iterator[None]:
    """Coleta sem o coletor de lixo: os 17 mil testes e os módulos ficam vivos, e cada passada os percorria de novo."""
    gc.disable()
    try:
        # Só na suíte inteira: quem pede alguns arquivos não espera a importação dos outros.
        worker = getattr(session.config, "workerinput", None)
        if worker and session.config.args_source is pytest.Config.ArgsSource.TESTPATHS:
            _importar_a_fatia(Path(__file__).parent, int(worker["workerid"].removeprefix("gw")), worker["workercount"])
        return (yield)
    finally:
        gc.enable()


def pytest_collection_modifyitems(config, items):
    """Dá a cada teste ``integration`` sem prazo próprio o prazo ``PRAZO_INTEGRACAO`` (pytest-timeout).

    Uma conexão lenta prendia a integração por horas (#441); com o prazo, só o
    teste que estoura reprova. Os offline ficam com o ``timeout`` do
    ``pyproject.toml``. ``--timeout=N`` na linha de comando vale no lugar
    destes prazos (``0`` desliga); ``@pytest.mark.timeout(N)`` ajusta um teste.
    """
    if config.getoption("timeout") is not None:
        return
    for item in items:
        if item.get_closest_marker("integration") and not item.get_closest_marker("timeout"):
            item.add_marker(pytest.mark.timeout(PRAZO_INTEGRACAO))


def _bytes_binarios(valor: object) -> bool:
    """Diz se o valor são bytes que não são texto: fora do UTF-8 ou com caractere de controle além de tab e quebra."""
    if not isinstance(valor, bytes):
        return False
    try:
        texto = valor.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return any((ord(c) < 32 and c not in "\t\n\r") or ord(c) == 127 for c in texto)


def pytest_make_parametrize_id(val, argname):
    """Reprova a coleta do módulo que tiraria o id de parametrização de bytes binários.

    Cada worker do xdist coleta a suíte por conta própria, e um id que muda de uma coleta para outra derruba
    a rodada ("Different tests were collected between gw0 and gw1"): o cabeçalho de ``gzip.compress`` grava a
    hora da coleta (até o Python 3.13), como no #1163. A guarda não vê id de texto ou número tirado da hora ou
    do acaso (``str(date.today())``, ``random.randint``); se o xdist acusar a divergência, coletar a suíte duas
    vezes (``--collect-only -p no:randomly``, com intervalo e ``PYTHONHASHSEED`` diferentes, num ambiente à
    parte) e comparar.

    Os bytes de texto saem escapados como o pytest os escaparia. Feito aqui, o escape vale também com
    ``disable_test_id_escaping_and_forfeit_all_rights_to_community_support``, que o ``scripts/mutacao.py`` liga e
    com o qual o pytest devolveria o próprio ``bytes`` como id e quebraria a coleta.
    """
    if _bytes_binarios(val):
        raise ValueError(
            f"O parâmetro {argname!r} tiraria o id do teste de bytes binários ({val[:16]!r}...), que mudam entre "
            "coletas quando gerados nela e derrubam o xdist: dê um id legível com ids= ou pytest.param(id=...)."
        )
    if isinstance(val, bytes):
        return val.decode("ascii", "backslashreplace")
    return None


_BLOQUEIOS = (BotChallengeBlockedError, BloqueioAntiBotWarning)
_ESCOPOS_BLOQUEADOS = pytest.StashKey[set[str]]()


def _escopo_anti_bot(item: pytest.Item) -> str | None:
    """Identificador do nó mais externo (módulo, classe ou função) que aplica ``anti_bot`` a ``item``."""
    if item.get_closest_marker("anti_bot") is None:
        return None
    nos = [no for no, _ in item.iter_markers_with_node("anti_bot")]
    return nos[-1].nodeid if nos else None


def _so_bloqueio(erro: BaseException) -> bool:
    """Se ``erro`` é bloqueio anti-bot, ou ``ColetaParcialError`` em que toda entrada de ``falhas`` é bloqueio."""
    if isinstance(erro, ColetaParcialError):
        return bool(erro.falhas) and all(isinstance(excecao, _BLOQUEIOS) for _, _, excecao in erro.falhas)
    return isinstance(erro, _BLOQUEIOS)


def _laco_que_abre_subprocessos(item: pytest.Item) -> None:
    """No Windows, devolve ao asyncio do teste o laço padrão, o que abre o driver do Playwright.

    O plugin ``nbmake``, ao se registrar, troca para o processo inteiro o laço
    do Windows pelo ``WindowsSelectorEventLoop``, que não abre subprocessos:
    todo teste que abre o Playwright levantava ``NotImplementedError``. Fora do
    pytest, o padrão é o ``ProactorEventLoop``, que abre. A cada teste, e não
    uma vez na sessão: a sessão ``pytester`` roda no processo e registra o
    ``nbmake`` de novo. O notebook do ``--nbmake`` não é ``pytest.Function`` e
    fica com a troca do plugin, feita para o kernel dele.
    """
    # ``if`` aninhado: com ``and``, o mypy acusaria o operando da direita como inalcançável fora do Windows.
    if sys.platform == "win32":
        if isinstance(item, pytest.Function):
            with warnings.catch_warnings():
                # A troca de política do asyncio é obsoleta no Python 3.14, mas é a do nbmake.
                warnings.simplefilter("ignore", DeprecationWarning)
                asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """Monta o laço do asyncio, decide se o TLS de navegador monta (ver ``tls_real``) e pula o ``anti_bot`` bloqueado.

    Com xfail, o resto da classe ou do módulo ``anti_bot`` depois do primeiro bloqueio.

    Roda antes do setup das fixtures (``tryfirst=True``) para que os testes
    seguintes do mesmo backend bloqueado não façam novos pedidos HTTP que
    estendam o bloqueio do WAF.
    """
    # Aqui, e não num fixture do teste: os fixtures de módulo e de classe também montam a sessão do raspador
    # e abrem o Playwright.
    _laco_que_abre_subprocessos(item)
    _GUARDAS.tls_permitido = item.get_closest_marker("integration") is not None or "tls_real" in item.fixturenames
    escopo = _escopo_anti_bot(item)
    if escopo is not None and escopo in item.config.stash.get(_ESCOPOS_BLOQUEADOS, set()):
        pytest.xfail("bloqueio anti-bot em teste anterior do mesmo escopo — pulado sem nova requisição")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """Converte um bloqueio anti-bot em xfail para testes marcados ``anti_bot``.

    Portais protegidos por Akamai (TRF1/TRF3/TRF5 ``cpopg``) devolvem HTTP 403
    ``Access Denied`` a partir de IPs de datacenter/CI; o código levanta
    ``BotChallengeBlockedError`` de propósito (bloqueio session-wide); o
    ``cpopg`` em lote registra o bloqueio na linha (``bloqueio_anti_bot``) e
    emite um :class:`BloqueioAntiBotWarning`, que o ``filterwarnings = error``
    da suíte transforma em exceção, e o hook reconhece pela categoria, não pelo
    texto, que cita só as primeiras falhas. Isso é
    falha *ambiental* — depende do IP do cliente, não é regressão —, então vira
    xfail em vez de vermelho. Vale também no ``setup``, onde chega o bloqueio
    de uma busca compartilhada por fixture, e no ``ColetaParcialError`` em que
    toda entrada de ``falhas`` é bloqueio: a busca de várias páginas
    bloqueada depois da primeira, como no TJRO. O primeiro bloqueio marca o
    escopo que carrega ``anti_bot`` (classe ou módulo), para que
    :func:`pytest_runtest_setup` dê xfail nos testes seguintes sem novos
    pedidos HTTP. Qualquer outra exceção continua falhando
    normalmente, preservando o sinal de regressão real (parser quebrado, schema
    rejeitando input antes válido, coluna renomeada). De IP residencial, sem
    bloqueio, o teste passa de forma limpa. Ver issue #292.
    """
    report = yield
    if (
        call.excinfo is not None
        and report.when in ("setup", "call")
        and (escopo := _escopo_anti_bot(item)) is not None
        and _so_bloqueio(call.excinfo.value)
    ):
        item.config.stash.setdefault(_ESCOPOS_BLOQUEADOS, set()).add(escopo)
        report.outcome = "skipped"
        report.wasxfail = "bloqueio anti-bot (Akamai, Cloudflare, WAF) — falha ambiental, não regressão"
    return report


# O TMP durante a suíte. Raspador sem ``download_path`` grava as páginas num
# ``tempfile.mkdtemp()`` (o eSAJ, o Falcão), e muitos construtores nem aceitam
# ``download_path``: cada rodada deixava uma dúzia de pastas no TMP do sistema.
# Agora o TMP (o ``tempfile`` e o ``TMPDIR``, ``TEMP`` e ``TMP`` dos
# subprocessos) é, dentro de um teste, a ``raiz_temporaria`` dele; fora de um
# teste, nos fixtures de módulo, de classe e de sessão, a ``_tmp_da_sessao`` do
# worker; e, no resto (coleta, hooks, o controlador do xdist), a pasta
# ``tmp_do_sistema`` da base do pytest. A suíte reprova se esta não acabar vazia.
_TMP_DO_SISTEMA = pytest.StashKey[Path]()
_TMP_ORIGINAL = pytest.StashKey[pytest.MonkeyPatch]()
_SOBRAS_NO_TMP = pytest.StashKey[list[str]]()


def _apontar_tmp(tmp: pytest.MonkeyPatch, pasta: Path | str) -> None:
    """Faz de ``pasta`` o TMP do processo e dos subprocessos que ele abrir."""
    for variavel in ("TMPDIR", "TEMP", "TMP"):  # o Python lê TMPDIR primeiro, também no Windows
        tmp.setenv(variavel, str(pasta))
    tmp.setattr(tempfile, "tempdir", str(pasta))


@pytest.hookimpl(trylast=True)  # depois do plugin tmpdir, que cria a ``_tmp_path_factory``
def pytest_configure(config: pytest.Config) -> None:
    if hasattr(config, "workerinput"):
        return  # o worker do xdist herda o TMP do controlador
    base = config._tmp_path_factory.getbasetemp()  # type: ignore[attr-defined]  # noqa: SLF001 - como o xdist a lê
    pasta = base / "tmp_do_sistema"
    pasta.mkdir()
    tmp = pytest.MonkeyPatch()
    _apontar_tmp(tmp, pasta)
    config.stash[_TMP_DO_SISTEMA] = pasta
    if VARIAVEL_DO_MUTMUT not in os.environ:
        saidas = base / "saidas_dos_samples"
        saidas.mkdir()
        tmp.setenv(VARIAVEL_DAS_SAIDAS, str(saidas))  # os workers a herdam do controlador
    config.stash[_TMP_ORIGINAL] = tmp


@pytest.hookimpl(trylast=True)  # depois do runner, que desmonta os fixtures de sessão
def pytest_sessionfinish(session: pytest.Session) -> None:
    pasta = session.config.stash.get(_TMP_DO_SISTEMA, None)
    if pasta is None:
        return
    sobras = sorted(item.name for item in pasta.iterdir())
    if sobras:
        session.config.stash[_SOBRAS_NO_TMP] = sobras
        if session.exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter, config: pytest.Config) -> None:
    sobras = config.stash.get(_SOBRAS_NO_TMP, None)
    if not sobras:
        return
    terminalreporter.section("sobras no TMP do sistema", red=True)
    terminalreporter.line(
        f"Sobrou em {config.stash[_TMP_DO_SISTEMA]}, que faz as vezes do TMP do sistema. O teste grava na "
        "raiz_temporaria e o fixture de escopo maior na _tmp_da_sessao; o que cai aqui rodou fora dos dois, como o "
        "código no nível do módulo de teste, que roda na coleta:"
    )
    for sobra in sobras:
        terminalreporter.line(f"  {sobra}")


def pytest_unconfigure(config: pytest.Config) -> None:
    if (tmp := config.stash.get(_TMP_ORIGINAL, None)) is not None:
        tmp.undo()  # a sessão do ``pytester`` roda no processo do teste que a abriu


_RAIZ_POR_SESSAO: dict[Path, Path] = {}
_CONTADOR_XDG = itertools.count(1)


@pytest.fixture(scope="session", autouse=True)
def _tmp_da_sessao(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """TMP de quem roda fora de um teste, como os fixtures de classe da integração que baixam as páginas."""
    pasta = tmp_path_factory.mktemp("tmp_da_sessao")
    _RAIZ_POR_SESSAO[pasta] = Path(tempfile.mkdtemp(dir=pasta))
    with pytest.MonkeyPatch.context() as tmp:
        _apontar_tmp(tmp, pasta)
        try:
            yield pasta
        finally:
            _RAIZ_POR_SESSAO.pop(pasta, None)


@contextlib.contextmanager
def _ambiente(**variaveis: str | None) -> Iterator[None]:
    """Põe as variáveis de ambiente (``None`` tira a variável) e devolve as de antes na saída.

    Roda em todo teste: poupa um ``MonkeyPatch`` por fixture, que pesa em milhares de testes rápidos.
    """
    def aplicar(valores: dict[str, str | None]) -> None:
        for nome, valor in valores.items():
            if valor is None:
                os.environ.pop(nome, None)
            else:
                os.environ[nome] = valor

    anteriores = {nome: os.environ.get(nome) for nome in variaveis}
    aplicar(variaveis)
    try:
        yield
    finally:
        aplicar(anteriores)


@pytest.fixture(autouse=True)
def raiz_temporaria(_tmp_da_sessao: Path) -> Iterator[Path]:
    """Faz do TMP do teste e dos subprocessos dele uma pasta vazia (o eSAJ e o Falcão gravam ali as páginas).

    Vale para todo teste; quem confere o que o raspador deixou no TMP pede a
    pasta pelo nome. Reusa a mesma pasta vazia enquanto nenhum teste grava
    nela e só cria outra com ``tempfile.mkdtemp`` quando o teste a suja,
    evitando dezenas de milhares de ``mkdir`` e a limpeza delas no ``basetemp``.
    """
    raiz = _RAIZ_POR_SESSAO[_tmp_da_sessao]
    pasta, pasta_anterior = str(raiz), tempfile.tempdir
    with _ambiente(TMPDIR=pasta, TEMP=pasta, TMP=pasta):
        tempfile.tempdir = pasta
        try:
            yield raiz
        finally:
            tempfile.tempdir = pasta_anterior
    with os.scandir(raiz) as entradas:
        if next(entradas, None) is not None:
            _RAIZ_POR_SESSAO[_tmp_da_sessao] = Path(tempfile.mkdtemp(dir=_tmp_da_sessao))


@pytest.fixture
def pausas(mocker) -> list[float]:
    """As pausas do intervalo entre pedidos, sem dormir, com o relógio parado (``relogio_do_intervalo``).

    O módulo que quer o relógio parado em todo teste declara
    ``pytestmark = pytest.mark.usefixtures("pausas")``.
    """
    from tests._helpers import relogio_do_intervalo  # noqa: PLC0415 - evita puxar pandas ao importar o conftest

    return relogio_do_intervalo(mocker)


@pytest.fixture
def sem_brotli(monkeypatch):
    """O urllib3 como sem o brotli e sem o zstd, também onde eles estão instalados: o ``br`` chega cru.

    Para o gancho ``conferir_compressao`` (``core/sessao.py``), que compara o
    ``Content-Encoding`` com ``HTTPResponse.CONTENT_DECODERS``.
    """
    monkeypatch.setattr(HTTPResponse, "CONTENT_DECODERS", ["gzip", "x-gzip", "deflate"])


@pytest.fixture
def copia_da_trava(monkeypatch):
    """Cada ``flock`` exclusivo do teste deixa uma cópia do arquivo travado, aberta até o fim do teste.

    É a cópia que um filho de ``fork`` (``os.fork``, ``multiprocessing`` no modo ``fork``)
    herda: com ela aberta, fechar o arquivo da trava não solta o ``flock``.
    """
    fcntl = pytest.importorskip("fcntl", reason="o flock e a cópia herdada pelo fork são do Unix")
    copias: list[int] = []
    flock = fcntl.flock

    def flock_e_copiar(arquivo, operacao):
        flock(arquivo, operacao)
        if operacao & fcntl.LOCK_EX:
            copias.append(os.dup(arquivo.fileno()))

    monkeypatch.setattr(fcntl, "flock", flock_e_copiar)
    yield
    for copia in copias:
        os.close(copia)


@pytest.fixture
def ctrl_c_ativo():
    """Garante o tratamento padrão do Ctrl-C durante o teste, e o restaura depois.

    O pytest rodado em segundo plano (job com ``&`` num shell não interativo)
    herda o SIGINT ignorado, e o Python não instala o ``default_int_handler``
    nesse caso: o SIGINT que o teste manda se perderia, e ele falharia sem
    relação com o código testado.
    """
    anterior = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, anterior)


@pytest.fixture
def tls_real():
    """Pedida pelo teste que monta o adapter de TLS de navegador (``TLSNavegadorAdapter``) de verdade.

    Nos testes offline sem ela, ``requests.Session.mount`` não monta o adapter, em qualquer
    raspador: ele faz o pedido pelo ``curl_cffi``, que passa por fora do ``responses`` e da
    guarda de socket (a libcurl abre a conexão em C), e com o extra ``[tls]`` instalado
    (perna dos pisos do CI) o teste iria ao portal de verdade: em dez/2026, o ``cjsg``
    do TRF3 chamado em ``tests/test_sleep_time_configuravel.py`` falou com o portal.
    """


def _loopback(host: object) -> bool:
    """``localhost`` ou IP de loopback (``127.0.0.1``, ``::1``, ``::ffff:127.0.0.1``)."""
    if host == "localhost":
        return True
    try:
        endereco = ipaddress.ip_address(str(host))
    except ValueError:
        return False
    return (getattr(endereco, "ipv4_mapped", None) or endereco).is_loopback


ESPERA_MAXIMA_OFFLINE = 0.3
"""Segundos de ``time.sleep`` de verdade que um teste offline pode somar, em todas as threads."""


class _EstadoEspera:
    __slots__ = ("dormido", "recusada")

    def __init__(self) -> None:
        self.dormido = 0.0
        self.recusada: str | None = None


class _Guardas:
    """O que os wrappers instalados uma vez por sessão consultam a cada chamada; ``None`` desliga a guarda.

    Instalar uma vez, e não com ``monkeypatch`` em cada um dos 13,5 mil testes, poupa um
    ``FixtureDef`` por guarda e teste. Cada fixture devolve na saída o valor que achou: a
    sessão ``pytester`` aberta dentro de um teste põe o seu por cima.
    """

    __slots__ = ("chromes", "espera", "rede", "tls_permitido")

    def __init__(self) -> None:
        self.tls_permitido = False
        self.espera: _EstadoEspera | None = None
        self.rede: list[str] | None = None
        self.chromes: weakref.WeakSet[ChromeDoCaptcha] = weakref.WeakSet()  # sem prender o Chrome


_GUARDAS = _Guardas()
_ESPERA_TRAVA = threading.Lock()


def _instalar_guarda_de_rede(mp: pytest.MonkeyPatch) -> None:
    """Barra o socket fora do loopback enquanto ``_GUARDAS.rede`` guarda as tentativas do teste."""
    getaddrinfo = socket.getaddrinfo

    def barrar(tentativas: list[str], alvo: object) -> None:
        tentativas.append(repr(alvo))
        raise OSError(f"teste offline tentou acessar a rede: {alvo!r}")

    def getaddrinfo_local(host, *args, **kwargs):
        if (tentativas := _GUARDAS.rede) is not None and host is not None and not _loopback(host):
            barrar(tentativas, host)
        return getaddrinfo(host, *args, **kwargs)

    def so_loopback(original):
        def conectar(sock, endereco):
            tentativas = _GUARDAS.rede
            if tentativas is not None and isinstance(endereco, tuple) and not _loopback(endereco[0]):
                barrar(tentativas, endereco)
            return original(sock, endereco)
        return conectar

    mp.setattr(socket, "getaddrinfo", getaddrinfo_local)
    mp.setattr(socket.socket, "connect", so_loopback(socket.socket.connect))
    mp.setattr(socket.socket, "connect_ex", so_loopback(socket.socket.connect_ex))


@pytest.fixture(scope="session", autouse=True)
def _guardas_da_sessao() -> Iterator[None]:
    """Instala uma vez por worker os wrappers de TLS, ``time.sleep``, ``socket`` e ``ChromeDoCaptcha``."""
    from juscraper.core.tls import TLSNavegadorAdapter  # noqa: PLC0415 - após o início do pytest-cov
    from juscraper.courts.stf import _tls as stf_tls  # noqa: PLC0415 - após o início do pytest-cov

    dormir_real = time.sleep
    montar_real = requests.Session.mount
    criar_chrome = ChromeDoCaptcha.__init__

    def montar_controlado(sessao: requests.Session, prefixo: str, adapter: BaseAdapter) -> None:
        if isinstance(adapter, TLSNavegadorAdapter) and not _GUARDAS.tls_permitido:
            return  # ver ``tls_real``
        montar_real(sessao, prefixo, adapter)

    def dormir_controlado(segundos: float) -> None:
        if (estado := _GUARDAS.espera) is not None:
            with _ESPERA_TRAVA:
                if estado.dormido + segundos > ESPERA_MAXIMA_OFFLINE:
                    estado.recusada = estado.recusada or (
                        f"teste offline pediu time.sleep({segundos}) de verdade depois de dormir "
                        f"{estado.dormido:.2f} s, acima de {ESPERA_MAXIMA_OFFLINE} s; troque a espera pelo "
                        'fixture pausas, relogio_do_intervalo(mocker) ou mocker.patch("time.sleep")'
                    )
                    raise RuntimeError(estado.recusada)
                estado.dormido += max(segundos, 0)
        dormir_real(segundos)

    def anotar_chrome(self: ChromeDoCaptcha, *args: Any, **kwargs: Any) -> None:
        criar_chrome(self, *args, **kwargs)
        _GUARDAS.chromes.add(self)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(requests.Session, "mount", montar_controlado)
        mp.setattr(time, "sleep", dormir_controlado)
        mp.setattr(ChromeDoCaptcha, "__init__", anotar_chrome)
        # Reaproveita o contexto TLS do STF na sessão (evita reler o bundle certifi do disco ~500 vezes).
        mp.setattr(stf_tls, "_contexto_ssl", functools.cache(stf_tls._contexto_ssl))  # noqa: SLF001 - cache do teste
        _instalar_guarda_de_rede(mp)
        yield


@pytest.fixture(autouse=True)
def _isolamento_do_teste(request, _tmp_da_sessao: Path, _sem_rede_externa):
    """Por teste: isola a credencial do PDPJ, barra ``time.sleep`` acima de 0,3 s e cobra os workers.

    O worker que o teste deixou vivo é esperado com as guardas ainda postas (por isso pede
    ``_sem_rede_externa``, que sai depois): ele pode estar no meio de um pedido ou de uma pausa.
    Também limpa o intervalo entre tokens (eSAJ, TJGO), que é do processo.
    """
    espera = None if request.node.get_closest_marker("integration") is not None else _EstadoEspera()
    espera_anterior, _GUARDAS.espera = _GUARDAS.espera, espera
    chromes_anterior, _GUARDAS.chromes = _GUARDAS.chromes, weakref.WeakSet()
    ChromeDoCaptcha._intervalos_entre_tokens.clear()  # noqa: SLF001 - estado do processo, sem acesso público
    threads_antes = set(threading.enumerate())
    # Caminho único sem mkdir: ``cache.py`` cria os pais ao gravar e trata OSError ao ler.
    config = str(_tmp_da_sessao / "xdg" / str(next(_CONTADOR_XDG)))
    with _ambiente(PDPJ_JWT=None, JUSBR_JWT=None, XDG_CONFIG_HOME=config):
        try:
            yield
            # O raspador guarda o Chrome dos tokens até ``close()``, e o que o teste largou pode seguir vivo
            # (no traceback que o ``caplog`` guarda): o fim do teste o fecha, como o fim do processo.
            for chrome in list(_GUARDAS.chromes):
                chrome.fechar()
            vivas = esperar_que_terminem(threads_antes)
        finally:
            _GUARDAS.espera = espera_anterior
            _GUARDAS.chromes = chromes_anterior
    assert not vivas, f"worker vivo depois do teste: {vivas}"
    if espera is not None:
        assert espera.recusada is None, espera.recusada


@pytest.fixture(autouse=True)
def _sem_rede_externa(request):
    """Nos testes offline, barra a conexão com host fora do loopback e dá erro no teste que a tentou.

    O erro sai no teardown porque o raspador registra a falha de rede na linha
    e o teste passaria. Cobre o ``socket`` do Python (``requests``, ``urllib3``);
    o ``curl_cffi`` conecta em C, e por isso o adapter dele nem monta (ver
    ``tls_real``). Teste que precisa de servidor usa ``servidor_local`` de
    ``tests/_helpers.py``. Em dez/2026 um teste de schema chamou o
    ``cjsg_parse`` público do TJPR, que busca a ementa no portal: de IP
    residencial respondia, e no runner a conexão ficava presa até o limite do job.
    """
    tentativas: list[str] | None = None if request.node.get_closest_marker("integration") is not None else []
    anterior, _GUARDAS.rede = _GUARDAS.rede, tentativas
    try:
        yield
    finally:
        _GUARDAS.rede = anterior
    if tentativas:
        pytest.fail(
            f"teste offline tentou acessar a rede ({', '.join(sorted(set(tentativas)))}); "
            "simule a resposta com ``responses`` ou marque o teste ``integration``.",
            pytrace=False,
        )


@pytest.fixture
def txtcaptcha_falso(monkeypatch: pytest.MonkeyPatch) -> TxtcaptchaFalso:
    """``txtcaptcha`` falso em ``sys.modules``, com o registro das leituras; ``.ausente()`` simula o pacote ausente."""
    return TxtcaptchaFalso(monkeypatch)


@pytest.fixture
def extra_ausente(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """``extra_ausente("playwright.sync_api")`` faz o import do módulo falhar até o fim do teste."""
    return functools.partial(simular_extra_ausente, monkeypatch)


#: Tamanho de página dos samples, por constante do ``download``. As páginas reais guardadas são menores que as que o
#: raspador pede: no TJRO, a página de 100 decisões pesa 4,5 MB.
_TAMANHO_DOS_SAMPLES = {
    "juscraper.courts._eproc.trf_download.RESULTS_PER_PAGE": 10,
    "juscraper.courts.stm.download.RESULTS_PER_PAGE": 100,
    "juscraper.courts.stm.sessoes_download.RESULTADOS_POR_PAGINA": 100,
    "juscraper.courts.tjro.download.RESULTS_PER_PAGE": 10,
    "juscraper.courts.tjsc.download.RESULTS_PER_PAGE": 10,
    "juscraper.courts.tjto.download.RESULTS_PER_PAGE": 20,
}


@functools.cache
def _constantes_de_pagina() -> tuple[tuple[Any, str, int, int], ...]:
    """Resolve uma vez os módulos das constantes de página para evitar ``MonkeyPatch.context`` por teste."""
    itens: list[tuple[Any, str, int, int]] = []
    for constante, tamanho in _TAMANHO_DOS_SAMPLES.items():
        caminho, nome = constante.rsplit(".", 1)
        modulo = importlib.import_module(caminho)
        itens.append((modulo, nome, getattr(modulo, nome), tamanho))
        # A classe guarda para o resto do processo o ``_opcoes_da_pasta`` da primeira leitura. Lido aqui, antes da
        # troca, ele fica com o tamanho de verdade, em qualquer ordem dos testes.
        sigla = caminho.split(".")[2]
        if not sigla.startswith("_"):
            _ = juscraper.scraper(sigla)._opcoes_da_pasta  # noqa: SLF001 - o valor guardado não tem acesso público
    return tuple(itens)


@pytest.fixture(autouse=True)
def paginas_dos_samples(request) -> Iterator[None]:
    """Nos testes offline, o raspador pede páginas do tamanho dos samples.

    O tamanho de verdade se confere em ``tests/test_tamanho_da_pagina_contract.py``, que troca este fixture por um
    vazio, e nos testes ``integration``, em que ele não vale.
    """
    if request.node.get_closest_marker("integration") is not None:
        yield
        return
    constantes = _constantes_de_pagina()
    for modulo, nome, _, tamanho in constantes:
        setattr(modulo, nome, tamanho)
    try:
        yield
    finally:
        for modulo, nome, original, _ in constantes:
            setattr(modulo, nome, original)
