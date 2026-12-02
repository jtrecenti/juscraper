"""Guarda do estado-alvo da integração: cada endpoint público tem teste ao vivo.

Endpoint público é o que a tabela de cobertura lista para o raspador
(``scripts/tabela_cobertura.py``): método de consulta de um raspador
registrado em ``jus.scraper()``, sem os auxiliares (``auth``, ``listar_classes``
e afins), sem as etapas ``*_download``/``*_parse`` e sem stub. Cada um precisa
ser chamado por algum teste ``integration`` de ``tests/<nome>/`` ou estar em
:data:`SEM_INTEGRACAO`, com o motivo. A regra está em ``CONTRIBUTING.md`` >
**Estado-alvo da integração e definição de pronto**.

A leitura é pela árvore sintática, como em ``tests/test_codigo_morto.py``: conta
a chamada do método por atributo (``scraper.cjsg(...)``) dentro de um teste
marcado ``integration`` (no próprio teste, na classe ou no ``pytestmark`` do
módulo), dentro das fixtures e funções auxiliares que esse teste usa pelo nome
(do mesmo módulo, da mesma classe ou de um ``conftest.py`` do diretório) e
dentro das classes-base que ele herda dos módulos auxiliares da raiz de
``tests/`` (``tests/_cjsg_integracao.py``). Não contam o nome numa docstring, a
referência sem chamada, o teste offline e o teste desligado por ``xfail`` ou
``skip`` (na marca direta ou num apelido do módulo, como o ``TURNSTILE`` do
TJGO), que roda sem dar sinal de regressão.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest

from tests._ast_do_pacote import Funcao
from tests._tooling import carregar_script

RAIZ = Path(__file__).resolve().parents[1]
TESTES = RAIZ / "tests"
tabela_cobertura = carregar_script("tabela_cobertura", RAIZ / "scripts" / "tabela_cobertura.py")

SEM_INTEGRACAO: dict[str, str] = {
    "jusbr": (
        "o token sai do login no gov.br, que pede uma pessoa (senha e segundo fator); "
        "não há credencial de serviço para o teste ao vivo usar"
    ),
    "tjap.cjsg": (
        "o portal exige o Cloudflare Turnstile (#279); o teste ao vivo segue como xfail não estrito, "
        "e o XPASS avisa quando a coleta voltar"
    ),
    "tjgo.cjsg": (
        "o portal valida o token Cloudflare Turnstile desde 12/11/2026 (Projudi 3.194.1); "
        "os testes ao vivo seguem como xfail estrito, que reprova quando a coleta voltar"
    ),
    "tjto.cjsg_ementa": (
        "o AWS WAF do TJTO bloqueia a 5ª requisição do mesmo IP, e a integração do TJTO "
        "já faz as 4 que cabem (ver o docstring de tests/tjto/test_cjsg.py); "
        "a ementa fica coberta offline"
    ),
}
"""Endpoints sem teste ao vivo, com o motivo: ``"<nome>"`` vale para o raspador inteiro, ``"<nome>.<método>"``
para um método."""

_DESLIGAM = frozenset({"xfail", "skip"})
_Escopo = dict[str, list[Funcao]]


def _atributos(no: ast.AST) -> set[str]:
    return {filho.attr for filho in ast.walk(no) if isinstance(filho, ast.Attribute)}


def _nomes_usados(no: ast.AST) -> Iterator[str]:
    for filho in ast.walk(no):
        if isinstance(filho, ast.Name):
            yield filho.id
        elif isinstance(filho, ast.arg):
            yield filho.arg


def _indexar(escopo: _Escopo, corpo: list[ast.stmt]) -> None:
    """Fixtures e funções auxiliares de ``corpo`` (as que não são teste), pelo nome."""
    for no in corpo:
        if isinstance(no, Funcao) and not no.name.startswith("test"):
            escopo.setdefault(no.name, []).append(no)


class _Modulo:
    """Um arquivo de teste: marcas do módulo, apelidos de marca e funções que não são teste."""

    def __init__(self, arquivo: Path) -> None:
        self.arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
        self.apelidos: dict[str, set[str]] = {}
        self.marcas: set[str] = set()
        for no in self.arvore.body:
            alvos: list[ast.expr]
            if isinstance(no, ast.Assign):
                alvos, valor = no.targets, no.value
            elif isinstance(no, (ast.AnnAssign, ast.AugAssign)) and no.value is not None:
                alvos, valor = [no.target], no.value
            else:
                continue
            for alvo in alvos:
                if isinstance(alvo, ast.Name) and alvo.id == "pytestmark":
                    self.marcas |= _atributos(valor)
                elif isinstance(alvo, ast.Name):
                    self.apelidos[alvo.id] = _atributos(valor)
        self.funcoes: _Escopo = {}
        _indexar(self.funcoes, self.arvore.body)
        for no in self.arvore.body:
            if isinstance(no, ast.ClassDef):
                _indexar(self.funcoes, no.body)

    def marcas_de(self, decoradores: list[ast.expr]) -> set[str]:
        marcas: set[str] = set()
        for decorador in decoradores:
            marcas |= _atributos(decorador)
            if isinstance(decorador, ast.Name):
                marcas |= self.apelidos.get(decorador.id, set())
        return marcas


def _testes_ao_vivo(corpo: list[ast.stmt], marcas: set[str], modulo: _Modulo) -> Iterator[Funcao]:
    """Testes de ``corpo`` marcados ``integration`` (com as marcas herdadas) e não desligados."""
    for no in corpo:
        if isinstance(no, Funcao) and no.name.startswith("test"):
            todas = marcas | modulo.marcas_de(no.decorator_list)
            if "integration" in todas and not todas & _DESLIGAM:
                yield no


def _testes_da_classe(
    classe: ast.ClassDef, marcas: set[str], modulo: _Modulo, auxiliares: dict[str, ast.ClassDef]
) -> Iterator[tuple[Funcao, _Escopo]]:
    """Testes ao vivo da classe e das bases auxiliares, cada um com o escopo de nomes que enxerga."""
    cadeia = [classe]
    for elo in cadeia:  # cresce enquanto anda: as bases auxiliares da base também entram
        cadeia += [auxiliares[b.id] for b in elo.bases if isinstance(b, ast.Name) and b.id in auxiliares]
    escopo: _Escopo = {nome: list(funcoes) for nome, funcoes in modulo.funcoes.items()}
    for elo in cadeia:
        _indexar(escopo, elo.body)
    marcas = marcas | modulo.marcas_de(classe.decorator_list)
    for elo in cadeia:
        for no in _testes_ao_vivo(elo.body, marcas, modulo):
            yield no, escopo


@cache
def _classes_auxiliares(raiz_testes: Path) -> dict[str, ast.ClassDef]:
    return {
        no.name: no
        for arquivo in sorted(raiz_testes.glob("_*.py"))
        for no in ast.parse(arquivo.read_text(encoding="utf-8")).body
        if isinstance(no, ast.ClassDef)
    }


def metodos_chamados_ao_vivo(pasta: Path, raiz_testes: Path = TESTES) -> set[str]:
    """Métodos chamados por atributo no código que os testes ``integration`` de ``pasta`` executam."""
    auxiliares = _classes_auxiliares(raiz_testes)
    modulos = {arquivo: _Modulo(arquivo) for arquivo in sorted(pasta.rglob("*.py"))}
    pendentes: list[tuple[ast.AST, _Escopo]] = []
    for arquivo, modulo in modulos.items():
        # O módulo enxerga as próprias funções e as dos ``conftest.py`` do diretório dele para cima, até ``pasta``.
        diretorios = [d for d in [arquivo.parent, *arquivo.parent.parents] if d.is_relative_to(pasta)]
        for conftest in (modulos.get(d / "conftest.py") for d in diretorios):
            if conftest is not None and conftest is not modulo:
                for nome, funcoes in conftest.funcoes.items():
                    modulo.funcoes.setdefault(nome, []).extend(funcoes)
        for no in modulo.arvore.body:
            if isinstance(no, ast.ClassDef):
                pendentes += _testes_da_classe(no, modulo.marcas, modulo, auxiliares)
        pendentes += [(teste, modulo.funcoes) for teste in _testes_ao_vivo(modulo.arvore.body, modulo.marcas, modulo)]
    chamados: set[str] = set()
    vistos: set[ast.AST] = set()
    while pendentes:
        atual, escopo = pendentes.pop()
        if atual in vistos:
            continue
        vistos.add(atual)
        for filho in ast.walk(atual):
            if isinstance(filho, ast.Call) and isinstance(filho.func, ast.Attribute):
                chamados.add(filho.func.attr)
        pendentes += [(funcao, escopo) for nome in _nomes_usados(atual) for funcao in escopo.get(nome, [])]
    return chamados


@cache
def _chamados(nome: str) -> set[str]:
    return metodos_chamados_ao_vivo(TESTES / nome)


@cache
def _endpoints() -> list[tuple[str, str]]:
    return [
        (nome, metodo)
        for grupo in tabela_cobertura.cobertura().values()
        for nome, metodos in grupo.items()
        for metodo in metodos
    ]


def _isento(nome: str, metodo: str) -> bool:
    return nome in SEM_INTEGRACAO or f"{nome}.{metodo}" in SEM_INTEGRACAO


def test_todo_endpoint_publico_tem_integracao_ou_esta_nas_excecoes():
    faltando = [
        f"{nome}.{metodo}"
        for nome, metodo in _endpoints()
        if not _isento(nome, metodo) and metodo not in _chamados(nome)
    ]
    assert not faltando, (
        f"endpoints sem teste `integration` em tests/<nome>/: {faltando}. Escreva o teste ao vivo "
        "(uma página, filtro estreito, `paginas` explícito) ou ponha o endpoint em SEM_INTEGRACAO, com o motivo; "
        "ver CONTRIBUTING.md > Estado-alvo da integração e definição de pronto."
    )


def test_excecoes_existem_e_continuam_sem_integracao():
    """Exceção de endpoint que saiu ou que ganhou teste ao vivo sai da lista."""
    endpoints = _endpoints()
    for chave in SEM_INTEGRACAO:
        nome, _, metodo = chave.partition(".")
        alvo = [(n, m) for n, m in endpoints if n == nome and metodo in ("", m)]
        assert alvo, f"SEM_INTEGRACAO[{chave!r}] não é endpoint público de `jus.scraper()`"
        cobertos = [m for _, m in alvo if m in _chamados(nome)]
        assert not cobertos, f"SEM_INTEGRACAO[{chave!r}]: {cobertos} já têm teste ao vivo; tire a exceção"


# Prova do detector, em diretórios montados no tmp_path.

_AUXILIAR = '''
class ComumAoVivo:
    def test_herdado(self, scraper):
        scraper.metodo_herdado()
'''


def _detectar(tmp_path: Path, **arquivos: str) -> set[str]:
    (tmp_path / "_auxiliar.py").write_text(_AUXILIAR, encoding="utf-8")
    pasta = tmp_path / "sigla"
    pasta.mkdir()
    for nome, fonte in arquivos.items():
        (pasta / f"{nome}.py").write_text(fonte, encoding="utf-8")
    return metodos_chamados_ao_vivo(pasta, raiz_testes=tmp_path)


_MARCA = "@pytest.mark.integration\n"
_MARCADO = "import pytest\n" + _MARCA


@pytest.mark.parametrize(
    "fonte",
    [
        "import pytest\npytestmark = [pytest.mark.integration]\ndef test_a(s):\n    s.alvo()\n",
        "import pytest\npytestmark: list = [pytest.mark.integration]\ndef test_a(s):\n    s.alvo()\n",
        _MARCADO + "def test_a(s):\n    s.alvo()\n",
        _MARCADO + "class TestA:\n    def test_a(self, s):\n        s.alvo()\n",
        "import pytest\nclass TestA:\n    @pytest.mark.integration\n    def test_a(self, s):\n        s.alvo()\n",
        "import pytest\ndef dados(s):\n    return s.alvo()\n" + _MARCA
        + "def test_a(dados):\n    assert dados\n",
        "import pytest\nclass TestA:\n    def dados(self, s):\n        return s.alvo()\n"
        "    @pytest.mark.integration\n    def test_a(self, dados):\n        assert dados\n",
    ],
    ids=[
        "pytestmark", "pytestmark_anotado", "funcao_marcada", "classe_marcada", "metodo_marcado",
        "fixture_usada", "fixture_da_classe_sem_marca",
    ],
)
def test_detector_conta_o_codigo_ao_vivo(tmp_path, fonte):
    assert "alvo" in _detectar(tmp_path, test_a=fonte)


@pytest.mark.parametrize(
    "fonte",
    [
        'def test_a(s):\n    """Chama s.alvo()."""\n    s.outro()\n',
        _MARCADO + "def test_a(s):\n    metodo = s.alvo\n    s.outro()\n",
        "import pytest\ndef test_a(s):\n    s.alvo()\n@pytest.mark.integration\ndef test_b(s):\n    s.outro()\n",
        "import pytest\ndef dados(s):\n    return s.alvo()\ndef test_a(dados):\n    assert dados\n"
        "@pytest.mark.integration\ndef test_b(s):\n    s.outro()\n",
        "import pytest\nclass TestA:\n    def test_a(self, s):\n        s.alvo()\n"
        "    @pytest.mark.integration\n    def test_b(self, s):\n        s.outro()\n",
        _MARCADO + "@pytest.mark.xfail(reason='bloqueio permanente')\ndef test_a(s):\n    s.alvo()\n",
        "import pytest\nBLOQUEIO = pytest.mark.xfail(strict=True)\n"
        "@pytest.mark.integration\n@BLOQUEIO\ndef test_a(s):\n    s.alvo()\n",
        _MARCADO + "@pytest.mark.skip\nclass TestA:\n    def test_a(self, s):\n        s.alvo()\n",
        "import pytest\npytestmark = [pytest.mark.integration, pytest.mark.xfail]\ndef test_a(s):\n    s.alvo()\n",
    ],
    ids=[
        "docstring", "referencia_sem_chamada", "teste_offline", "fixture_so_do_offline",
        "metodo_offline_em_classe_mista", "xfail", "xfail_por_apelido", "classe_com_skip", "pytestmark_com_xfail",
    ],
)
def test_detector_ignora_o_codigo_que_nao_roda_ao_vivo(tmp_path, fonte):
    assert "alvo" not in _detectar(tmp_path, test_a=fonte)


def test_detector_nao_mistura_fixtures_de_mesmo_nome_entre_arquivos(tmp_path):
    """A fixture offline ``scraper`` de outro arquivo não é a que o teste ao vivo usa."""
    chamados = _detectar(
        tmp_path,
        test_a="import pytest\ndef scraper(s):\n    return s.outro()\n" + _MARCA
        + "def test_a(scraper):\n    assert scraper\n",
        test_b="def scraper(s):\n    return s.alvo()\ndef test_b(scraper):\n    assert scraper\n",
    )
    assert "alvo" not in chamados


def test_detector_segue_a_classe_base_auxiliar_e_a_fixture_do_conftest(tmp_path):
    chamados = _detectar(
        tmp_path,
        conftest="def scraper(s):\n    return s.metodo_da_fixture()\n",
        test_a=(
            "import pytest\nfrom tests._auxiliar import ComumAoVivo\n"
            "@pytest.mark.integration\nclass TestA(ComumAoVivo):\n    pass\n"
        ),
    )
    assert {"metodo_herdado", "metodo_da_fixture"} <= chamados
