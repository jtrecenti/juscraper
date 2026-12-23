"""Shared pytest fixtures for juscraper tests.

Test-level helpers live in ``tests/_helpers.py`` so they can be imported by
per-tribunal test files (pytest does not import ``conftest.py`` as a regular
module). Fixtures are kept here so pytest picks them up automatically.
"""
from __future__ import annotations

import functools
import ipaddress
import itertools
import os
import signal
import socket
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import requests
from requests.adapters import BaseAdapter
from urllib3.response import HTTPResponse

from juscraper.core.exceptions import BloqueioAntiBotWarning, BotChallengeBlockedError, ColetaParcialError
from tests._ctrl_c import esperar_que_terminem
from tests._extra_ausente import simular_extra_ausente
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

# O Python que um teste abre num subprocesso escreve em UTF-8, como o teste o lê
# (``encoding="utf-8"``); no Windows, o padrão do pipe é a página de código.
os.environ["PYTHONIOENCODING"] = "utf-8"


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
    nos = [no for no, _ in item.iter_markers_with_node("anti_bot")]
    return nos[-1].nodeid if nos else None


def _so_bloqueio(erro: BaseException) -> bool:
    """Se ``erro`` é bloqueio anti-bot, ou ``ColetaParcialError`` em que toda entrada de ``falhas`` é bloqueio."""
    if isinstance(erro, ColetaParcialError):
        return bool(erro.falhas) and all(isinstance(excecao, _BLOQUEIOS) for _, _, excecao in erro.falhas)
    return isinstance(erro, _BLOQUEIOS)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """Decide se o TLS de navegador monta (ver ``tls_real``) e pula o resto do escopo ``anti_bot`` bloqueado.

    Com xfail, o resto da classe ou do módulo ``anti_bot`` depois do primeiro bloqueio.

    Roda antes do setup das fixtures (``tryfirst=True``) para que os testes
    seguintes do mesmo backend bloqueado não façam novos pedidos HTTP que
    estendam o bloqueio do WAF.
    """
    # Aqui, e não num fixture do teste: os fixtures de módulo e de classe também montam a sessão do raspador.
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
    escopo = _escopo_anti_bot(item)
    if (
        report.when in ("setup", "call")
        and call.excinfo is not None
        and escopo is not None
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


_RAIZ_POR_SESSAO: dict[Path, list[Path]] = {}
_CONTADOR_XDG = itertools.count(1)


def _salvar_env(chaves: tuple[str, ...]) -> tuple[tuple[str, str | None], ...]:
    return tuple((chave, os.environ.get(chave)) for chave in chaves)


def _restaurar_env(anterior: tuple[tuple[str, str | None], ...]) -> None:
    for chave, valor in anterior:
        if valor is None:
            os.environ.pop(chave, None)
        else:
            os.environ[chave] = valor


def _definir_tmp(pasta: str) -> tuple[tuple[tuple[str, str | None], ...], str | None]:
    anterior = _salvar_env(("TMPDIR", "TEMP", "TMP"))
    tempdir_anterior = tempfile.tempdir
    os.environ["TMPDIR"] = pasta
    os.environ["TEMP"] = pasta
    os.environ["TMP"] = pasta
    tempfile.tempdir = pasta
    return anterior, tempdir_anterior


@pytest.fixture(scope="session", autouse=True)
def _tmp_da_sessao(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """TMP de quem roda fora de um teste, como os fixtures de classe da integração que baixam as páginas."""
    pasta = tmp_path_factory.mktemp("tmp_da_sessao")
    _RAIZ_POR_SESSAO[pasta] = [Path(tempfile.mkdtemp(dir=pasta))]
    with pytest.MonkeyPatch.context() as tmp:
        _apontar_tmp(tmp, pasta)
        try:
            yield pasta
        finally:
            _RAIZ_POR_SESSAO.pop(pasta, None)


@pytest.fixture(autouse=True)
def raiz_temporaria(_tmp_da_sessao: Path) -> Iterator[Path]:
    """Faz do TMP do teste e dos subprocessos dele uma pasta vazia (o eSAJ e o Falcão gravam ali as páginas).

    Vale para todo teste; quem confere o que o raspador deixou no TMP pede a
    pasta pelo nome. Reusa a mesma pasta vazia enquanto nenhum teste grava
    nela e só cria outra com ``tempfile.mkdtemp`` quando o teste a suja,
    evitando dezenas de milhares de ``mkdir`` e a limpeza delas no ``basetemp``.
    """
    estado = _RAIZ_POR_SESSAO[_tmp_da_sessao]
    raiz = estado[0]
    anterior, tempdir_anterior = _definir_tmp(str(raiz))
    try:
        yield raiz
    finally:
        _restaurar_env(anterior)
        tempfile.tempdir = tempdir_anterior
        with os.scandir(raiz) as entradas:
            if next(entradas, None) is not None:
                estado[0] = Path(tempfile.mkdtemp(dir=_tmp_da_sessao))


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

    Para o gancho ``conferir_compressao`` (``core/http.py``), que compara o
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
    (perna dos pisos do CI) o teste iria ao portal de verdade.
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
    __slots__ = ("ativa", "dormido", "recusada")

    def __init__(self, *, ativa: bool) -> None:
        self.ativa = ativa
        self.dormido = 0.0
        self.recusada: str | None = None


# Guardas instaladas uma vez por sessão em vez de ``monkeypatch`` por teste (13,5 mil testes).
# As pilhas mantêm reentrância quando um teste abre uma sessão ``pytester`` dentro do mesmo processo.
class _GuardasEstado:
    __slots__ = ("rede_instalada", "tls_permitido")

    def __init__(self) -> None:
        self.tls_permitido = False
        self.rede_instalada = False


_GUARDAS = _GuardasEstado()
_ESPERA_TRAVA = threading.Lock()
_ESPERA_PILHA: list[_EstadoEspera] = []
_REDE_PILHA: list[list[str] | None] = []


def _instalar_guarda_de_rede(mp: pytest.MonkeyPatch) -> None:
    """Instala uma vez o bloqueio de socket fora do loopback; consulta o topo de ``_REDE_PILHA``."""
    getaddrinfo = socket.getaddrinfo

    def barrar(alvo: object) -> None:
        if (tentativas := _REDE_PILHA[-1] if _REDE_PILHA else None) is not None:
            tentativas.append(repr(alvo))
            raise OSError(f"teste offline tentou acessar a rede: {alvo!r}")

    def getaddrinfo_local(host, *args, **kwargs):
        if _REDE_PILHA and _REDE_PILHA[-1] is not None and host is not None and not _loopback(host):
            barrar(host)
        return getaddrinfo(host, *args, **kwargs)

    def so_loopback(original):
        def conectar(sock, endereco):
            ativa = _REDE_PILHA and _REDE_PILHA[-1] is not None
            if ativa and isinstance(endereco, tuple) and not _loopback(endereco[0]):
                barrar(endereco)
            return original(sock, endereco)
        return conectar

    mp.setattr(socket, "getaddrinfo", getaddrinfo_local)
    mp.setattr(socket.socket, "connect", so_loopback(socket.socket.connect))
    mp.setattr(socket.socket, "connect_ex", so_loopback(socket.socket.connect_ex))


@pytest.fixture(scope="session", autouse=True)
def _guardas_da_sessao(_tmp_da_sessao: Path) -> Iterator[Path]:
    """Instala uma vez por worker os wrappers de TLS, ``time.sleep`` e ``socket``, trocando só estado por teste."""
    from juscraper.core.tls_navegador import TLSNavegadorAdapter  # noqa: PLC0415 - após o início do pytest-cov

    xdg_base = _tmp_da_sessao / "xdg"
    dormir_real = time.sleep
    montar_real = requests.Session.mount

    def montar_controlado(sessao: requests.Session, prefixo: str, adapter: BaseAdapter) -> None:
        if isinstance(adapter, TLSNavegadorAdapter) and not _GUARDAS.tls_permitido:
            return  # ver ``tls_real``
        montar_real(sessao, prefixo, adapter)

    def dormir_controlado(segundos: float) -> None:
        estado = _ESPERA_PILHA[-1] if _ESPERA_PILHA else None
        if estado is not None and estado.ativa:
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

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(requests.Session, "mount", montar_controlado)
        mp.setattr(time, "sleep", dormir_controlado)
        ja_instalada = _GUARDAS.rede_instalada
        if not ja_instalada:
            _instalar_guarda_de_rede(mp)
            _GUARDAS.rede_instalada = True
        try:
            yield xdg_base
        finally:
            if not ja_instalada:
                _GUARDAS.rede_instalada = False


@pytest.fixture(autouse=True)
def _isolamento_do_teste(request, _guardas_da_sessao: Path, _sem_rede_externa):
    """Por teste: isola credencial PDPJ, barra ``time.sleep`` > 0,3 s e cobra workers.

    Concentrar as guardas num fixture sem ``monkeypatch`` evita um ``FixtureDef`` por guarda e
    dois ``mkdtemp`` em cada um dos 13,5 mil testes. O worker que o teste deixou vivo é esperado
    com as guardas ainda postas (por isso pede ``_sem_rede_externa``, que sai depois): ele pode
    estar no meio de um pedido ou de uma pausa.
    """
    e_integracao = request.node.get_closest_marker("integration") is not None
    env_anterior = _salvar_env(("PDPJ_JWT", "JUSBR_JWT", "XDG_CONFIG_HOME"))
    os.environ.pop("PDPJ_JWT", None)
    os.environ.pop("JUSBR_JWT", None)
    # Caminho único sem mkdir: ``cache.py`` cria os pais ao gravar e trata OSError ao ler.
    os.environ["XDG_CONFIG_HOME"] = str(_guardas_da_sessao / str(next(_CONTADOR_XDG)))

    espera = _EstadoEspera(ativa=not e_integracao)
    _ESPERA_PILHA.append(espera)
    threads_antes = set(threading.enumerate())
    try:
        yield
        vivas = esperar_que_terminem(threads_antes)
    finally:
        _ESPERA_PILHA.pop()
        _restaurar_env(env_anterior)
    assert not vivas, f"worker vivo depois do teste: {vivas}"
    assert espera.recusada is None, espera.recusada


@pytest.fixture(autouse=True)
def _sem_rede_externa(request):
    """Nos testes offline, barra a conexão com host fora do loopback e dá erro no teste que a tentou.

    O erro sai no teardown porque o raspador registra a falha de rede na linha
    e o teste passaria. Cobre o ``socket`` do Python (``requests``, ``urllib3``);
    o ``curl_cffi`` conecta em C e só existe na perna dos pisos, onde os testes
    com ele de verdade falam só com ``127.0.0.1``. Teste que precisa de servidor
    usa ``servidor_local`` de ``tests/_helpers.py``. Em dez/2026 um teste de
    schema chamou o ``cjsg_parse`` público do TJPR, que busca a ementa no portal:
    de IP residencial respondia, e no runner a conexão ficava presa até o limite
    do job.
    """
    if request.node.get_closest_marker("integration") is not None:
        _REDE_PILHA.append(None)
        try:
            yield
        finally:
            _REDE_PILHA.pop()
        return
    tentativas: list[str] = []
    _REDE_PILHA.append(tentativas)
    mp_local: pytest.MonkeyPatch | None = None
    if not _GUARDAS.rede_instalada:
        mp_local = pytest.MonkeyPatch()
        _instalar_guarda_de_rede(mp_local)
        _GUARDAS.rede_instalada = True
    try:
        yield
    finally:
        _REDE_PILHA.pop()
        if mp_local is not None:
            mp_local.undo()
            _GUARDAS.rede_instalada = False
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
