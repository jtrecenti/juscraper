"""Testa o hook ``anti_bot`` definido em ``tests/conftest.py`` (issue #292).

O hook (`pytest_runtest_makereport`) converte ``BotChallengeBlockedError``, e o
``BloqueioAntiBotWarning`` que os métodos em lote emitem quando uma linha sai com
``bloqueio_anti_bot``, em
xfail **apenas** para testes marcados ``anti_bot`` — o bloqueio Akamai dos TRFs
é falha ambiental (depende do IP), não regressão. Qualquer outra exceção, ou a
mesma exceção num teste sem o marker, continua falhando vermelho.

A cobertura exercita as **duas formas de aplicar o marker**: por decorator de
função (``@pytest.mark.anti_bot``) e por ``pytestmark`` de módulo — esta última
é a usada de verdade nos arquivos de integração dos TRFs. O hook resolve ambas
porque ``item.get_closest_marker`` percorre os nós-pai (incluindo o Module).

O teste roda uma sessão pytest isolada com a fixture ``pytester`` que **reusa o
hook real** (re-exportado no conftest gerado), em vez de duplicar a lógica:
assim o teste protege a implementação de verdade, não uma cópia.
"""
from __future__ import annotations

# Re-exporta os hooks reais para a sessão pytester. ``tests`` é importável como
# pacote (``pythonpath = ["tests"]`` + ``tests/__init__.py``).
_CONFTEST = (
    "from tests.conftest import pytest_runtest_makereport, pytest_runtest_setup  # noqa: F401\n"
)

_TEST_MODULE = '''
import pandas as pd
import pytest
from juscraper.core.exceptions import BotChallengeBlockedError, ColetaParcialError
from juscraper.core.failures import avisar_falhas


@pytest.mark.anti_bot
def test_block_becomes_xfail():
    raise BotChallengeBlockedError("TRF3", "https://pje1g.trf3.jus.br", reference="18.x", bot_manager="Akamai")


@pytest.mark.anti_bot
def test_coleta_parcial_por_bloqueio_becomes_xfail():
    # Busca de várias páginas bloqueada depois da primeira: o bloqueio é a
    # causa do ColetaParcialError.
    bloqueio = BotChallengeBlockedError("TJRO", "https://juris-back.tjro.jus.br", bot_manager="WAF")
    falhas = [("2", None, bloqueio)]
    raise ColetaParcialError("faltou a página 2", resultado=pd.DataFrame(), falhas=falhas) from bloqueio


@pytest.mark.anti_bot
def test_coleta_parcial_por_outra_falha_still_fails():
    erro = ValueError("parser")
    raise ColetaParcialError("faltou a página 2", resultado=pd.DataFrame(), falhas=[("2", None, erro)]) from erro


@pytest.mark.anti_bot
def test_coleta_parcial_com_bloqueio_e_outra_falha_still_fails():
    # Só a primeira das falhas é bloqueio.
    bloqueio = BotChallengeBlockedError("TJRO", "https://juris-back.tjro.jus.br", bot_manager="WAF")
    falhas = [("2", None, bloqueio), ("3", None, KeyError("hits"))]
    raise ColetaParcialError("faltaram as páginas 2 e 3", resultado=pd.DataFrame(), falhas=falhas)


@pytest.mark.anti_bot
def test_real_regression_still_fails():
    assert False, "parser quebrado — regressão real"


def test_block_without_marker_still_fails():
    raise BotChallengeBlockedError("TRF3", "https://pje1g.trf3.jus.br", bot_manager="Akamai")


@pytest.mark.anti_bot
def test_block_as_row_warning_becomes_xfail():
    # cpopg em lote: o bloqueio vira linha e aviso, promovido a erro. O
    # bloqueio é a 4ª falha, fora dos exemplos que a mensagem cita.
    falhas = [f"processo {i}: http_500" for i in range(3)] + ["processo 3: bloqueio_anti_bot"]
    avisar_falhas(falhas, "TRF3Scraper.cpopg", "consulta(s) de processo")


@pytest.mark.anti_bot
def test_other_row_warning_still_fails():
    avisar_falhas(["processo 1: http_500"], "TRF3Scraper.cpopg", "consulta(s) de processo")
'''

# Espelha o uso real nos TRFs: o marker aplicado a nível de módulo via
# ``pytestmark`` (em vez de decorator por função). ``get_closest_marker``
# enxerga o marker pelo nó Module, então o bloqueio também vira xfail aqui.
_TEST_MODULE_PYTESTMARK = '''
import pytest
from juscraper.core.exceptions import BotChallengeBlockedError

pytestmark = pytest.mark.anti_bot


def test_module_level_block_becomes_xfail():
    raise BotChallengeBlockedError("TRF1", "https://pje1g.trf1.jus.br", reference="9.x", bot_manager="Akamai")
'''

# A busca compartilhada numa fixture de módulo roda no ``setup`` de cada teste
# que a usa: o bloqueio também vira xfail ali, e outro erro (num módulo sem
# bloqueio prévio) continua erro.
_TEST_MODULE_FIXTURE = '''
import pytest
from juscraper.core.exceptions import BotChallengeBlockedError

pytestmark = pytest.mark.anti_bot


@pytest.fixture(scope="module")
def busca_bloqueada():
    raise BotChallengeBlockedError("Falcão", "https://jurisprudencia.tst.jus.br", bot_manager="CloudFront")


def test_primeiro_uso_da_busca_bloqueada(busca_bloqueada):
    pass


def test_segundo_uso_da_busca_bloqueada(busca_bloqueada):
    pass
'''

_TEST_MODULE_FIXTURE_ERRO = '''
import pytest

pytestmark = pytest.mark.anti_bot


@pytest.fixture(scope="module")
def busca_quebrada():
    raise ValueError("parser quebrado")


def test_busca_quebrada_continua_erro(busca_quebrada):
    pass
'''

_TEST_CLASSES_E_MODULO_BLOQUEADOS = '''
from pathlib import Path
import pytest
from juscraper.core.exceptions import BotChallengeBlockedError

REGISTRO = Path("chamadas.log")


def _registrar(nome: str) -> None:
    with REGISTRO.open("a", encoding="utf-8") as arq:
        arq.write(f"{nome}\\n")


@pytest.fixture
def fixture_que_nao_deve_rodar():
    _registrar("fixture_bloqueada")


@pytest.mark.anti_bot
class TestBloqueioNoCall:
    def test_1_bloqueia(self):
        _registrar("call_1")
        raise BotChallengeBlockedError("TJRO", "https://juris-back.tjro.jus.br", bot_manager="WAF")

    def test_2_nao_faz_pedido(self, fixture_que_nao_deve_rodar):
        _registrar("call_2")


@pytest.mark.anti_bot
class TestOutraClasseSegueNormal:
    def test_passa(self):
        _registrar("outra_classe")


@pytest.mark.anti_bot
class TestBloqueioNoSetup:
    @pytest.fixture(scope="class")
    @classmethod
    def busca_bloqueada(cls):
        _registrar("setup_1")
        raise BotChallengeBlockedError("TJRO", "https://juris-back.tjro.jus.br", bot_manager="WAF")

    def test_1_bloqueia_no_setup(self, busca_bloqueada):
        _registrar("setup_body_1")

    def test_2_sem_a_fixture_tambem_para(self, fixture_que_nao_deve_rodar):
        _registrar("setup_2")


@pytest.mark.anti_bot
class TestRegressaoNaoBloqueiaResto:
    def test_1_falha_real(self):
        _registrar("regressao_1")
        assert False, "regressão real"

    def test_2_ainda_roda(self):
        _registrar("regressao_2")
'''

_TEST_MODULO_COM_PYTESTMARK_PARA_TUDO = '''
from pathlib import Path
import pytest
from juscraper.core.exceptions import BotChallengeBlockedError

pytestmark = pytest.mark.anti_bot
REGISTRO = Path("modulo.log")


def _registrar(nome: str) -> None:
    with REGISTRO.open("a", encoding="utf-8") as arq:
        arq.write(f"{nome}\\n")


@pytest.fixture
def fixture_do_segundo():
    _registrar("fixture_2")


def test_1_bloqueia_o_modulo():
    _registrar("mod_1")
    raise BotChallengeBlockedError("TJTO", "https://jurisprudencia.tjto.jus.br", bot_manager="AWS WAF")


def test_2_funcao_nao_roda(fixture_do_segundo):
    _registrar("mod_2")


class TestClasseDoModulo:
    def test_3_metodo_nao_roda(self, fixture_do_segundo):
        _registrar("mod_3")
'''

_INI = """
[pytest]
filterwarnings = error
markers =
    anti_bot: anti-bot block becomes xfail
"""


def test_anti_bot_hook_distinguishes_block_from_regression(pytester):
    """Bloqueio+marker vira xfail; regressão real e bloqueio sem marker falham.

    Cobre o marker por decorator de função e por ``pytestmark`` de módulo (a
    forma usada nos TRFs): ambos os bloqueios viram xfail. Cobre também o
    bloqueio numa fixture de módulo, que chega no ``setup`` de cada teste.
    """
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(
        test_func_marker=_TEST_MODULE,
        test_module_marker=_TEST_MODULE_PYTESTMARK,
        test_fixture_de_modulo=_TEST_MODULE_FIXTURE,
        test_fixture_erro=_TEST_MODULE_FIXTURE_ERRO,
    )
    pytester.makeini(_INI)

    # ``-p no:asyncio``: a sessão aninhada reconfigura todos os plugins do
    # processo; o pytest-asyncio emite um DeprecationWarning no ``configure``
    # que o ``filterwarnings = error`` da sessão externa transformaria em erro
    # fatal. O hook ``anti_bot`` não tem relação com asyncio — desligá-lo isola
    # o teste desse ruído de terceiros.
    result = pytester.runpytest("-p", "no:asyncio")

    # xfailed: bloqueio+marker-de-função, a coleta parcial causada pelo
    # bloqueio, bloqueio+pytestmark-de-módulo, o aviso de linha com
    # bloqueio_anti_bot e os dois testes da fixture de módulo bloqueada.
    # failed: regressão real (AssertionError), as coletas parciais por outra
    # falha (só ela, e junto de um bloqueio), bloqueio sem marker e aviso de
    # linha com outro motivo. errors: a fixture de módulo com outro erro.
    result.assert_outcomes(xfailed=6, failed=5, errors=1)


def test_anti_bot_interrompe_o_resto_do_escopo_sem_novas_requisicoes(pytester):
    """Depois do primeiro bloqueio, o resto da classe ou do módulo vira xfail antes das fixtures.

    Outra classe do mesmo arquivo (quando o marker está na classe) e o resto de
    uma classe cujo primeiro teste falhou por regressão real continuam rodando.
    """
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(
        test_classes=_TEST_CLASSES_E_MODULO_BLOQUEADOS,
        test_modulo=_TEST_MODULO_COM_PYTESTMARK_PARA_TUDO,
    )
    pytester.makeini(_INI)

    result = pytester.runpytest("-p", "no:asyncio")

    # xfailed: 2 de TestBloqueioNoCall, 2 de TestBloqueioNoSetup, 3 de test_modulo.
    # passed: 1 de TestOutraClasseSegueNormal, 1 de TestRegressaoNaoBloqueiaResto.
    # failed: 1 de TestRegressaoNaoBloqueiaResto.
    result.assert_outcomes(xfailed=7, passed=2, failed=1)
    assert (pytester.path / "chamadas.log").read_text(encoding="utf-8").splitlines() == [
        "call_1",
        "outra_classe",
        "setup_1",
        "regressao_1",
        "regressao_2",
    ]
    assert (pytester.path / "modulo.log").read_text(encoding="utf-8").splitlines() == ["mod_1"]
