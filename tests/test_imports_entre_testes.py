"""Guarda contra um arquivo de teste que importa de outro ``test_*.py``.

O que dois testes dividem (constante, registro de ``responses``, raspador montado)
mora em ``tests/<sigla>/_<nome>.py`` ou, se serve a mais de um diretório, em
``tests/_helpers.py``. Quem importa de ``tests.x.test_y`` fica preso ao outro
arquivo: apagar, renomear ou dividir o ``test_y`` quebra o importador, e a
coleta passa a depender de quem foi coletado antes (no #1211, o TJRJ tinha
helpers privados que dois outros arquivos importavam, e o CI caiu). O arquivo
que não vale mover entra em ``EXCECOES``, com o motivo; a lista só encolhe, e
``test_excecoes_ainda_valem`` tira a que já não importa de um ``test_*.py``. O módulo
auxiliar leva o nome do arquivo de onde saiu (``tests/tjmt/_cjsg_contract.py`` para o
que vinha de ``test_cjsg_contract.py``). Fixture movida volta ao teste por import com
``# noqa: F401``; a de nome dado por ``pytest.fixture(..., name=...)`` entra com outro
apelido se o ``F811`` acusar o parâmetro (``tests/tjmg/test_cjsg_auto_chunk_contract.py``).

A guarda lê todo ``.py`` de ``tests/`` (inclusive ``conftest.py`` e os scripts de
``tests/fixtures/capture/``) e acusa o ``from tests... import`` cujo módulo é um
``test_*.py``, ou cujo nome importado é um ``test_*.py`` do pacote
(``from tests.stm import test_processos_contract``), e o ``import tests...test_x``.
"""

from __future__ import annotations

import ast
import functools
import re
from pathlib import Path

import pytest

from tests._ast_do_pacote import arvore_do_teste, textos_dos_testes

# Marcador gate: análise estática, roda no CI só na perna de cobertura (CONTRIBUTING.md, Testes e CI).
pytestmark = pytest.mark.gate

TESTES = Path(__file__).resolve().parent

#: ``{"<arquivo relativo a tests/>": "<motivo>"}``: arquivos que podem importar de um ``test_*.py``.
#: Só encolhe: o motivo diz por que o comum não vale um módulo auxiliar, ou onde a extração está planejada.
EXCECOES: dict[str, str] = {}


def _alvo_e_teste(raiz: Path, modulo: str) -> bool:
    """O módulo ``tests.a.b`` é um arquivo ``test_*.py`` de ``raiz``?"""
    partes = modulo.split(".")
    if partes[0] != raiz.name or not partes[-1].startswith("test_"):
        return False
    return raiz.joinpath(*partes[1:]).with_suffix(".py").is_file()


def _modulo_absoluto(raiz: Path, arquivo: Path, no: ast.ImportFrom) -> str:
    """O módulo do ``from ... import`` com os pontos do import relativo já resolvidos."""
    if not no.level:
        return no.module or ""
    pacote = [raiz.name, *arquivo.relative_to(raiz).parent.parts]
    base = pacote[: len(pacote) - (no.level - 1)]
    return ".".join([*base, *([no.module] if no.module else [])])


# Filtro barato de texto: só analisa a AST se houver um import citando ``test_`` ou
# ``from tests... / from . ... import (`` em várias linhas (evita ``ast.parse`` nos demais ~520 arquivos).
_PODE_IMPORTAR_TESTE = re.compile(
    r"\b(?:from|import)\s+(?:[^\n\\]|\\\r?\n)*\btest_"
    r"|\bfrom(?:\s|\\\r?\n)+(?:\.+|tests\b)[\w.]*(?:\s|\\\r?\n)+import(?:\s|\\\r?\n)*\("
)


def _imports_da_arvore(raiz: Path, arquivo: Path, relativo: str, arvore: ast.Module) -> list[str]:
    achados = []
    for no in ast.walk(arvore):
        if isinstance(no, ast.ImportFrom):
            modulo = _modulo_absoluto(raiz, arquivo, no)
            importados = [modulo, *(f"{modulo}.{alias.name}" for alias in no.names)]
        elif isinstance(no, ast.Import):
            importados = [alias.name for alias in no.names]
        else:
            continue
        achados += [f"{relativo}:{no.lineno} importa {m}" for m in importados if _alvo_e_teste(raiz, m)]
    return achados


@functools.cache
def _imports_do_repositorio() -> tuple[str, ...]:
    achados: list[str] = []
    for relativo, texto in textos_dos_testes().items():
        if not _PODE_IMPORTAR_TESTE.search(texto):
            continue
        achados.extend(_imports_da_arvore(TESTES, TESTES / relativo, relativo, arvore_do_teste(relativo)))
    return tuple(achados)


def imports_entre_testes(raiz: Path = TESTES) -> list[str]:
    """Cada ``arquivo:linha`` de ``raiz`` que importa de um ``test_*.py``, com o módulo importado."""
    if raiz == TESTES:
        return list(_imports_do_repositorio())
    achados = []
    for arquivo in sorted(raiz.rglob("*.py")):
        relativo = arquivo.relative_to(raiz).as_posix()
        arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
        achados.extend(_imports_da_arvore(raiz, arquivo, relativo, arvore))
    return achados


def _isento(achado: str) -> bool:
    return achado.split(":", 1)[0] in EXCECOES


def test_teste_nao_importa_de_outro_teste() -> None:
    reprovados = [achado for achado in imports_entre_testes() if not _isento(achado)]
    assert reprovados == [], (
        "arquivo de teste importa de outro test_*.py; mova o que é comum para tests/<sigla>/_<nome>.py "
        "(ou tests/_helpers.py se serve a mais de um diretório):\n" + "\n".join(reprovados)
    )


def test_excecoes_ainda_valem() -> None:
    """Exceção cujo arquivo já não importa de um ``test_*.py`` sai da lista."""
    com_import = {achado.split(":", 1)[0] for achado in imports_entre_testes()}
    assert sorted(set(EXCECOES) - com_import) == []


def _escrever(raiz: Path, arquivos: dict[str, str]) -> None:
    for nome, texto in arquivos.items():
        caminho = raiz / nome
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(texto, encoding="utf-8")


def test_o_detector_acha_cada_forma_de_import(tmp_path: Path) -> None:
    """Prova do gate: as quatro formas de importar um ``test_*.py`` viram achado, e o auxiliar não."""
    raiz = tmp_path / "tests"
    _escrever(
        raiz,
        {
            "__init__.py": "",
            "sigla/__init__.py": "",
            "sigla/_aux.py": "CNJ = 1\n",
            "sigla/test_a.py": "CNJ = 1\n",
            "sigla/test_nome.py": (
                "from tests.sigla._aux import CNJ\n"  # auxiliar: livre
                "from tests.sigla.test_a import CNJ as A\n"  # nome do módulo
                "from tests.sigla import test_a\n"  # módulo importado pelo nome
                "from .test_a import CNJ as B\n"  # relativo
                "import tests.sigla.test_a\n"  # import simples
            ),
        },
    )
    achados = imports_entre_testes(raiz)
    assert [a.split(":")[1].split()[0] for a in achados] == ["2", "3", "4", "5"]
    assert all(a.startswith("sigla/test_nome.py:") for a in achados)


def test_nome_que_nao_e_arquivo_nao_conta(tmp_path: Path) -> None:
    """Função ``test_*`` importada de um auxiliar não é import de arquivo de teste."""
    raiz = tmp_path / "tests"
    _escrever(
        raiz,
        {
            "__init__.py": "",
            "_aux.py": "def test_falso():\n    pass\n",
            "test_a.py": "from tests._aux import test_falso\n",
        },
    )
    assert imports_entre_testes(raiz) == []


def test_arquivo_em_excecoes_nao_reprova(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prova da lista de exceções: o arquivo isento não reprova, e a exceção sem import é acusada."""
    monkeypatch.setitem(EXCECOES, "sigla/test_nome.py", "motivo")
    assert _isento("sigla/test_nome.py:2 importa tests.sigla.test_a")
    assert not _isento("sigla/test_outro.py:2 importa tests.sigla.test_a")
    with pytest.raises(AssertionError):
        test_excecoes_ainda_valem()
