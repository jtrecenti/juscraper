"""Guarda do estado-alvo da integração: cada endpoint público tem teste ao vivo.

Endpoint público é o que a tabela de cobertura lista para o raspador
(``scripts/tabela_cobertura.py``): método de consulta de um raspador
registrado em ``jus.scraper()``, sem os auxiliares (``auth``, ``listar_classes``
e afins), sem as etapas ``*_download``/``*_parse`` e sem stub. Cada um precisa
ser chamado por algum teste ``integration`` de ``tests/<nome>/`` ou estar em
:data:`SEM_INTEGRACAO`, com o motivo. A regra está em ``CONTRIBUTING.md`` >
**Estado-alvo da integração e definição de pronto**.

A leitura é pela árvore sintática, como em ``tests/test_codigo_morto.py``: conta
o acesso ao método por atributo (``scraper.cjsg(...)``) dentro de um teste
marcado ``integration`` (no próprio teste, na classe ou no ``pytestmark`` do
módulo), dentro das fixtures e funções auxiliares do diretório que esse teste
usa pelo nome, e dentro das classes-base que ele herda dos módulos auxiliares
da raiz de ``tests/`` (``tests/_cjsg_integracao.py``). O nome numa docstring ou
num teste offline não conta.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests._tooling import carregar_script

RAIZ = Path(__file__).resolve().parents[1]
TESTES = RAIZ / "tests"
tabela_cobertura = carregar_script("tabela_cobertura", RAIZ / "scripts" / "tabela_cobertura.py")

SEM_INTEGRACAO: dict[str, str] = {
    "jusbr": (
        "o token sai do login no gov.br, que pede uma pessoa (senha e segundo fator); "
        "não há credencial de serviço para o teste ao vivo usar"
    ),
    "tjto.cjsg_ementa": (
        "o AWS WAF do TJTO bloqueia a 5ª requisição do mesmo IP, e a integração do TJTO "
        "já faz as 4 que cabem (ver o docstring de tests/tjto/test_cjsg.py); "
        "a ementa fica coberta offline"
    ),
}
"""Endpoints sem teste ao vivo, com o motivo: ``"<nome>"`` vale para o raspador inteiro, ``"<nome>.<método>"``
para um método."""


def _tem_integration(no: ast.AST) -> bool:
    return any(isinstance(filho, ast.Attribute) and filho.attr == "integration" for filho in ast.walk(no))


def _modulo_marcado(arvore: ast.Module) -> bool:
    return any(
        isinstance(no, ast.Assign)
        and any(isinstance(alvo, ast.Name) and alvo.id == "pytestmark" for alvo in no.targets)
        and _tem_integration(no.value)
        for no in arvore.body
    )


def _marcado(no: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> bool:
    return any(_tem_integration(decorador) for decorador in no.decorator_list)


def _classes_auxiliares(raiz_testes: Path) -> dict[str, ast.ClassDef]:
    """Classes dos módulos auxiliares da raiz de ``tests/`` (``_*.py``), pelo nome."""
    classes: dict[str, ast.ClassDef] = {}
    for arquivo in sorted(raiz_testes.glob("_*.py")):
        for no in ast.parse(arquivo.read_text(encoding="utf-8")).body:
            if isinstance(no, ast.ClassDef):
                classes[no.name] = no
    return classes


def _com_bases(classe: ast.ClassDef, auxiliares: dict[str, ast.ClassDef]) -> Iterator[ast.ClassDef]:
    yield classe
    for base in classe.bases:
        if isinstance(base, ast.Name) and base.id in auxiliares:
            yield from _com_bases(auxiliares[base.id], auxiliares)


def metodos_chamados_ao_vivo(pasta: Path, raiz_testes: Path = TESTES) -> set[str]:
    """Nomes acessados por atributo no código que os testes ``integration`` de ``pasta`` executam."""
    auxiliares = _classes_auxiliares(raiz_testes)
    ao_vivo: list[ast.AST] = []
    por_nome: dict[str, list[ast.AST]] = {}
    for arquivo in sorted(pasta.rglob("*.py")):
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
        modulo_marcado = _modulo_marcado(arvore)
        for no in arvore.body:
            if isinstance(no, ast.ClassDef):
                if modulo_marcado or _marcado(no):
                    ao_vivo += _com_bases(no, auxiliares)
                else:
                    ao_vivo += [
                        metodo
                        for metodo in no.body
                        if isinstance(metodo, (ast.FunctionDef, ast.AsyncFunctionDef)) and _marcado(metodo)
                    ]
            elif isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if no.name.startswith("test"):
                    if modulo_marcado or _marcado(no):
                        ao_vivo.append(no)
                else:
                    por_nome.setdefault(no.name, []).append(no)
    # Fixtures e funções auxiliares entram quando o código ao vivo as usa pelo nome
    # (parâmetro do teste ou chamada), e assim por diante.
    vistos: set[str] = set()
    pendentes = list(ao_vivo)
    while pendentes:
        for filho in ast.walk(pendentes.pop()):
            nome = filho.id if isinstance(filho, ast.Name) else filho.arg if isinstance(filho, ast.arg) else None
            if nome in por_nome and nome not in vistos:
                vistos.add(nome)
                novos = por_nome[nome]
                ao_vivo += novos
                pendentes += novos
    return {filho.attr for no in ao_vivo for filho in ast.walk(no) if isinstance(filho, ast.Attribute)}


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
    chamados: dict[str, set[str]] = {}
    faltando = []
    for nome, metodo in _endpoints():
        if _isento(nome, metodo):
            continue
        if nome not in chamados:
            chamados[nome] = metodos_chamados_ao_vivo(TESTES / nome)
        if metodo not in chamados[nome]:
            faltando.append(f"{nome}.{metodo}")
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
        chamados = metodos_chamados_ao_vivo(TESTES / nome) if (TESTES / nome).is_dir() else set()
        cobertos = [m for _, m in alvo if m in chamados]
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


@pytest.mark.parametrize(
    "fonte",
    [
        "import pytest\npytestmark = [pytest.mark.integration]\ndef test_a(s):\n    s.alvo()\n",
        "import pytest\n@pytest.mark.integration\ndef test_a(s):\n    s.alvo()\n",
        "import pytest\n@pytest.mark.integration\nclass TestA:\n    def test_a(self, s):\n        s.alvo()\n",
        "import pytest\nclass TestA:\n    @pytest.mark.integration\n    def test_a(self, s):\n        s.alvo()\n",
        "import pytest\ndef dados(s):\n    return s.alvo()\n"
        "@pytest.mark.integration\ndef test_a(dados):\n    assert dados\n",
    ],
    ids=["pytestmark", "funcao_marcada", "classe_marcada", "metodo_marcado", "fixture_usada"],
)
def test_detector_conta_o_codigo_ao_vivo(tmp_path, fonte):
    assert "alvo" in _detectar(tmp_path, test_a=fonte)


@pytest.mark.parametrize(
    "fonte",
    [
        'def test_a(s):\n    """Chama s.alvo()."""\n    s.outro()\n',
        "import pytest\ndef test_a(s):\n    s.alvo()\n@pytest.mark.integration\ndef test_b(s):\n    s.outro()\n",
        "import pytest\ndef dados(s):\n    return s.alvo()\ndef test_a(dados):\n    assert dados\n"
        "@pytest.mark.integration\ndef test_b(s):\n    s.outro()\n",
        "import pytest\nclass TestA:\n    def test_a(self, s):\n        s.alvo()\n"
        "    @pytest.mark.integration\n    def test_b(self, s):\n        s.outro()\n",
    ],
    ids=["docstring", "teste_offline", "fixture_so_do_offline", "metodo_offline_em_classe_mista"],
)
def test_detector_ignora_o_codigo_offline(tmp_path, fonte):
    assert "alvo" not in _detectar(tmp_path, test_a=fonte)


def test_detector_segue_a_classe_base_auxiliar_e_a_fixture_de_outro_arquivo(tmp_path):
    chamados = _detectar(
        tmp_path,
        conftest="def scraper(s):\n    return s.metodo_da_fixture()\n",
        test_a=(
            "import pytest\nfrom tests._auxiliar import ComumAoVivo\n"
            "@pytest.mark.integration\nclass TestA(ComumAoVivo):\n    pass\n"
        ),
    )
    assert {"metodo_herdado", "metodo_da_fixture"} <= chamados
