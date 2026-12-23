"""Guarda contra o bloco de teste copiado entre arquivos do mesmo diretório de ``tests/``.

Dois arquivos do mesmo diretório com o mesmo bloco de :data:`LIMITE` linhas ou mais
(sem importações e sem docstrings) reprovam: o bloco vai para um módulo auxiliar
do diretório (``tests/<sigla>/_<nome>.py``) ou, se serve a mais de um diretório,
para ``tests/_helpers.py``. O arquivo que não vale extrair entra em ``EXCECOES``, com o
motivo; ``test_excecoes_ainda_valem`` tira da lista a que já não divide bloco. O teste
custa cerca de 15 s de CPU, e a raiz de ``tests/`` fica de fora porque o detector é
quadrático no número de arquivos. Para ver os blocos de 4 a 9 linhas:
``uvx --from pylint symilar -d 4 --ignore-imports --ignore-docstrings tests/<dir>/*.py``.

A detecção é a do pylint (``pylint.checkers.symilar``), a mesma de ``symilar``,
rodada por diretório: o que se repete entre diretórios diferentes não conta aqui.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

# O hook do mypy roda sem o pylint instalado; o ambiente do uv, com ele.
from pylint.checkers.symilar import Symilar  # type: ignore[import-not-found,unused-ignore]

from tests._ast_do_pacote import arvore_do_teste, nos_da_arvore

# Marcador gate: análise estática, roda no CI só na perna de cobertura (CONTRIBUTING.md, Testes e CI).
pytestmark = pytest.mark.gate

TESTES = Path(__file__).resolve().parent
LIMITE = 10


class _ArvoreParaSymilar:
    """Adaptador mínimo de ``ast.Module`` para o ``tree=`` de ``Symilar.append_stream``.

    ``Symilar`` só usa a árvore para achar as linhas de ``import``; passar a AST da biblioteca padrão já
    guardada em :func:`arvore_do_teste` dispensa o ``astroid.parse`` (com inferência de tipos) por arquivo.
    """

    def __init__(self, arvore: ast.Module) -> None:
        self._arvore = arvore

    def nodes_of_class(self, _classes: object) -> list[ast.AST]:
        return [no for no in nos_da_arvore(self._arvore) if isinstance(no, ast.Import | ast.ImportFrom)]


#: ``{"<subdiretório>": {"<arquivo>": "<motivo>"}}``: arquivos que podem dividir bloco com outro do diretório.
#: O motivo diz por que não vale extrair, ou onde a extração está planejada.
EXCECOES: dict[str, dict[str, str]] = {}


def _diretorios() -> list[Path]:
    """Os subdiretórios de ``tests/`` com dois arquivos ``.py`` ou mais.

    A raiz de ``tests/`` fica de fora: guarda gates e testes transversais, não
    código de um tribunal, e o detector compara todos os pares de arquivos (custo
    quadrático: ~14 s para os cerca de 90 arquivos da raiz).
    """
    return sorted(p for p in TESTES.iterdir() if p.is_dir() and len(list(p.glob("*.py"))) >= 2)


def _blocos(diretorio: Path, *, com_excecoes: bool = True) -> list[str]:
    """Cada bloco repetido entre os arquivos de ``diretorio``, sem os que só envolvem arquivos isentos."""
    arquivos = sorted(diretorio.glob("*.py"))
    isentos = EXCECOES.get(diretorio.name, {}) if com_excecoes else {}
    symilar = Symilar(min_lines=LIMITE, ignore_comments=True, ignore_docstrings=True, ignore_imports=True)
    em_testes = diretorio.is_relative_to(TESTES)
    for arquivo in arquivos:
        arvore = _ArvoreParaSymilar(arvore_do_teste(arquivo.relative_to(TESTES).as_posix())) if em_testes else None
        with arquivo.open(encoding="utf-8") as aberto:
            symilar.append_stream(arquivo.name, aberto, tree=arvore)
    achados = []
    for _, pontas in symilar._compute_sims():  # noqa: SLF001 - o pylint só expõe o cálculo por essa API
        locais = sorted((lineset.name, inicio) for lineset, inicio, _ in pontas)
        if all(nome in isentos for nome, _ in locais):
            continue
        achados.append(f"tests/{diretorio.name}: " + " e ".join(f"{nome}:{inicio}" for nome, inicio in locais))
    return achados


@pytest.mark.parametrize("diretorio", _diretorios(), ids=lambda d: d.name)
def test_diretorio_sem_bloco_repetido_entre_arquivos(diretorio: Path) -> None:
    assert _blocos(diretorio) == [], (
        f"bloco de {LIMITE}+ linhas repetido entre arquivos de tests/{diretorio.name}: "
        "mova para tests/<sigla>/_<nome>.py (ou tests/_helpers.py se serve a mais de um diretório)"
    )


def test_excecoes_ainda_valem() -> None:
    """Exceção cujo arquivo já não divide bloco com outro sai da lista."""
    obsoletas = []
    for chave, arquivos in EXCECOES.items():
        achados = _blocos(TESTES / chave, com_excecoes=False)
        obsoletas += [f"{chave}/{arq}" for arq in arquivos if not any(arq in achado for achado in achados)]
    assert obsoletas == []


def test_o_detector_acha_o_bloco_copiado(tmp_path: Path) -> None:
    """Prova do gate: dois arquivos com o mesmo bloco de ``LIMITE`` linhas viram um achado.

    Sem isto, uma versão do pylint que mude a API interna usada acima deixaria o gate passar sem ver nada.
    """
    bloco = "".join(f"valor_{i} = funcao({i}, {i * 2})\n" for i in range(LIMITE + 2))
    (tmp_path / "a.py").write_text(bloco, encoding="utf-8")
    (tmp_path / "b.py").write_text("x = 1\n" + bloco, encoding="utf-8")
    assert len(_blocos(tmp_path)) == 1


def test_arquivo_em_excecoes_nao_reprova(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Prova da lista de exceções: o bloco copiado só entre arquivos isentos não é achado."""
    bloco = "".join(f"valor_{i} = funcao({i}, {i * 2})\n" for i in range(LIMITE + 2))
    pasta = tmp_path / "sigla"
    pasta.mkdir()
    (pasta / "a.py").write_text(bloco, encoding="utf-8")
    (pasta / "b.py").write_text("x = 1\n" + bloco, encoding="utf-8")
    monkeypatch.setitem(EXCECOES, "sigla", {"a.py": "motivo", "b.py": "motivo"})
    assert _blocos(pasta) == []
    assert len(_blocos(pasta, com_excecoes=False)) == 1
