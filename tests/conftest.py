"""Shared pytest fixtures for juscraper tests.

Test-level helpers live in ``tests/_helpers.py`` so they can be imported by
per-tribunal test files (pytest does not import ``conftest.py`` as a regular
module). Fixtures are kept here so pytest picks them up automatically.
"""
from __future__ import annotations

import functools
import ipaddress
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
from urllib3.response import HTTPResponse

from juscraper.core.exceptions import BloqueioAntiBotWarning, BotChallengeBlockedError, ColetaParcialError
from tests._ctrl_c import esperar_que_terminem
from tests._extra_ausente import simular_extra_ausente
from tests._helpers import relogio_do_intervalo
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
    """Pula com xfail o resto da classe ou do módulo ``anti_bot`` depois do primeiro bloqueio.

    Roda antes do setup das fixtures (``tryfirst=True``) para que os testes
    seguintes do mesmo backend bloqueado não façam novos pedidos HTTP que
    estendam o bloqueio do WAF.
    """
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


@pytest.fixture(autouse=True)
def _isolar_credencial_pdpj(monkeypatch, _tmp_da_sessao):
    """Isola os testes do token do PDPJ que exista na maquina de quem roda.

    JusBR e PDPJ carregam sozinhos ``PDPJ_JWT``/``JUSBR_JWT`` e o cache em
    ``$XDG_CONFIG_HOME/juscraper/``. Sem este isolamento, um token real no
    ambiente mudaria o resultado dos contratos que esperam instancia sem auth.

    Cada teste recebe uma pasta vazia própria, criada com ``tempfile.mkdtemp``.
    O ``tmp_path_factory.mktemp`` por teste listava a pasta-base inteira para
    numerar a pasta nova; com uma pasta a mais por teste, o custo crescia com o
    quadrado do número de testes e tomava boa parte da suíte offline.
    """
    monkeypatch.delenv("PDPJ_JWT", raising=False)
    monkeypatch.delenv("JUSBR_JWT", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", tempfile.mkdtemp(dir=_tmp_da_sessao))


@pytest.fixture(scope="session", autouse=True)
def _tmp_da_sessao(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """TMP de quem roda fora de um teste, como os fixtures de classe da integração que baixam as páginas."""
    pasta = tmp_path_factory.mktemp("tmp_da_sessao")
    with pytest.MonkeyPatch.context() as tmp:
        _apontar_tmp(tmp, pasta)
        yield pasta


@pytest.fixture(autouse=True)
def raiz_temporaria(monkeypatch: pytest.MonkeyPatch, _tmp_da_sessao: Path) -> Path:
    """Faz do TMP do teste e dos subprocessos dele uma pasta vazia (o eSAJ e o Falcão gravam ali as páginas).

    Vale para todo teste; quem confere o que o raspador deixou no TMP pede a
    pasta pelo nome. É um ``tempfile.mkdtemp``, e não o ``tmp_path``, pelo
    mesmo motivo de ``_isolar_credencial_pdpj``.
    """
    raiz = tempfile.mkdtemp(dir=_tmp_da_sessao)
    _apontar_tmp(monkeypatch, raiz)
    return Path(raiz)


@pytest.fixture
def pausas(mocker) -> list[float]:
    """As pausas do intervalo entre pedidos, sem dormir, com o relógio parado (``relogio_do_intervalo``).

    O módulo que quer o relógio parado em todo teste declara
    ``pytestmark = pytest.mark.usefixtures("pausas")``.
    """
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


@pytest.fixture(autouse=True)
def _sem_worker_vivo():
    """Reprova o teste que deixa vivo um worker de ``rodar_em_thread_interrompivel``.

    So detecta: sai depois do ``mocker``. Quem espera o worker antes dos patches
    serem desfeitos e o bloco ``ctrl_c_na_espera``.
    """
    antes = set(threading.enumerate())
    yield
    vivas = esperar_que_terminem(antes)
    assert not vivas, f"worker vivo depois do teste: {vivas}"


@pytest.fixture
def tls_real():
    """Pedida pelo teste que precisa do adapter de TLS de navegador montado no raspador."""


@pytest.fixture(autouse=True)
def _sem_tls_navegador(monkeypatch, request):
    """Nos testes offline, quem monta o adapter de TLS não o monta e o ``responses`` intercepta.

    O adapter (:mod:`juscraper.core.tls_navegador`) sobrescreve
    ``HTTPAdapter.send``, que é onde o ``responses`` faz o mock. Testes
    ``integration`` e os que pedem ``tls_real`` usam o adapter real. São dois
    caminhos: a família ``_pje_api`` e o ``cjsg`` do TRF3. Os dois ficam aqui,
    e não na pasta do tribunal, porque há teste do ``cjsg`` do TRF3 fora de
    ``tests/trf3/``: em 23/12/2026, ``test_sleep_time_configuravel.py`` foi ao
    portal de verdade pelo ``curl_cffi``, que só existe na perna dos pisos e
    passa por fora de ``_sem_rede_externa``.
    """
    if request.node.get_closest_marker("integration") is not None or "tls_real" in request.fixturenames:
        return
    monkeypatch.setattr("juscraper.courts._pje_api.base.montar_tls_navegador", lambda *_: None)
    monkeypatch.setattr("juscraper.courts.trf3.cjsg_download.montar_tls_navegador", lambda *_: None)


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


@pytest.fixture(autouse=True)
def _sem_espera_real(monkeypatch, request):
    """Nos testes offline, reprova o ``time.sleep`` de verdade que passa de ``ESPERA_MAXIMA_OFFLINE`` no teste.

    A pausa entre pedidos (``sleep_time``, de 0,5 a 1 s por padrão), o backoff
    de nova tentativa e as pausas do ``cjpg`` (de 10 a 90 s) passariam no
    ``timeout`` de 300 s e deixariam a suíte lenta sem erro: em 18/12/2026, um
    teste novo dormiu 190 s, e em 22/12/2026 treze testes somavam 10 s de
    espera. O teste troca a espera pelo fixture ``pausas`` (ou
    :func:`~tests._helpers.relogio_do_intervalo`), por ``mocker.patch("time.sleep")``
    ou por um prazo menor no código. O ``sleep`` curto de um servidor local
    ou de uma thread que o teste coordena cabe no limite; a espera dos
    helpers pelas threads do teste (``tests/_ctrl_c.py``) é ``Event.wait`` e fica fora.

    A espera que passaria do limite levanta na hora, sem dormir, e o teste
    reprova na saída mesmo que o código engula o erro.
    """
    if request.node.get_closest_marker("integration") is not None:
        yield
        return
    dormir = time.sleep
    dormido = 0.0
    recusada: str | None = None
    trava = threading.Lock()  # o servidor local e o cliente dormem em threads diferentes

    def dormir_pouco(segundos: float) -> None:
        nonlocal dormido, recusada
        with trava:
            if dormido + segundos > ESPERA_MAXIMA_OFFLINE:
                recusada = recusada or (
                    f"teste offline pediu time.sleep({segundos}) de verdade depois de dormir {dormido:.2f} s, "
                    f"acima de {ESPERA_MAXIMA_OFFLINE} s; troque a espera pelo fixture pausas, "
                    'relogio_do_intervalo(mocker) ou mocker.patch("time.sleep")'
                )
                raise RuntimeError(recusada)
            dormido += max(segundos, 0)
        dormir(segundos)

    monkeypatch.setattr(time, "sleep", dormir_pouco)
    yield
    assert recusada is None, recusada


@pytest.fixture(autouse=True)
def _sem_rede_externa(monkeypatch, request):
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
        yield
        return
    tentativas: list[str] = []
    getaddrinfo = socket.getaddrinfo

    def barrar(alvo: object) -> None:
        tentativas.append(repr(alvo))
        raise OSError(f"teste offline tentou acessar a rede: {alvo!r}")

    def getaddrinfo_local(host, *args, **kwargs):
        if host is not None and not _loopback(host):
            barrar(host)
        return getaddrinfo(host, *args, **kwargs)

    def so_loopback(original):
        def conectar(sock, endereco):
            if isinstance(endereco, tuple) and not _loopback(endereco[0]):
                barrar(endereco)
            return original(sock, endereco)
        return conectar

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo_local)
    monkeypatch.setattr(socket.socket, "connect", so_loopback(socket.socket.connect))
    monkeypatch.setattr(socket.socket, "connect_ex", so_loopback(socket.socket.connect_ex))
    yield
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
