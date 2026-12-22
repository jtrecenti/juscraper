"""Trava o README (pt) e a página inicial do site (``docs/index.qmd``, en) um contra o outro.

O README é a porta de entrada no GitHub e no PyPI, e ``docs/index.qmd`` é a
mesma página em inglês. A tabela de cobertura, gerada, tem a guarda de
``tests/test_tabela_cobertura.py``; o texto escrito à mão em volta dela é
conferido aqui: as seções em par, com os mesmos links; os avisos ⚠️ com o
relato completo em ``docs/setup.qmd``; os extras da página contra o
``pyproject.toml``; e links e âncoras que existem, também em
``docs/condutas-dos-sistemas.qmd``, que liga ao relato técnico dos bloqueios.
O portal que bloqueia o raspador ganha aviso no README e no ``docs/index.qmd`` e relato em
``docs/setup.qmd`` > **Blocked portals**; o extra novo entra em **Optional extras**.
"""
import re
import tomllib
from functools import cache
from pathlib import Path

import pytest

from tests._tooling import carregar_script

RAIZ = Path(__file__).resolve().parents[1]
DOCS = RAIZ / "docs"
README = RAIZ / "README.md"
INDEX = DOCS / "index.qmd"
SETUP = DOCS / "setup.qmd"
CONDUTAS = DOCS / "condutas-dos-sistemas.qmd"
USO_RESPONSAVEL = DOCS / "uso-responsavel.qmd"
SITE = "https://jtrecenti.github.io/juscraper/"
tabela_cobertura = carregar_script("tabela_cobertura", RAIZ / "scripts" / "tabela_cobertura.py")

# Título ``##`` do README -> título ``##`` do index. Seção nova no README entra
# aqui e no index, na mesma ordem.
SECOES = {
    "Instalação": "Installation",
    "Exemplo rápido": "Quick example",
    "Cobertura": "Coverage",
    "Documentação": "Documentation",
    "Uso responsável": "Responsible use",
    "Contribuição": "Contributing",
    "Licença": "License",
}
# Seções que só o site tem: história e créditos, que não ajudam a escolher a biblioteca.
SO_NO_INDEX = ["About"]
# Extras do pyproject.toml que não são para quem usa a biblioteca.
EXTRAS_INTERNOS = {"dev", "docs"}

_TITULO = re.compile(r"^#{1,6} (.+)$", re.MULTILINE)
_AVISO = re.compile(r"^> ⚠️ \*\*(\w+) —", re.MULTILINE)
_LINK = re.compile(r"\]\(([^)\s]+)\)")
_BLOCO_GERADO = re.compile(f"{re.escape(tabela_cobertura.INICIO)}.*?{re.escape(tabela_cobertura.FIM)}", re.DOTALL)
# O bloco de status, gerado por ``scripts/gerar_status.py``, tem a guarda de ``tests/test_status_documentacao.py``.
_BLOCO_STATUS = re.compile(r"<!-- status:inicio -->.*?<!-- status:fim -->", re.DOTALL)
# A lista de contribuidores, só no README e gerada por ``scripts/gerar_contribuidores.py``,
# tem a guarda de ``tests/test_contribuidores.py``.
_BLOCO_CONTRIBUIDORES = re.compile(r"<!-- contribuidores:inicio -->.*?<!-- contribuidores:fim -->", re.DOTALL)


@cache
def _texto(caminho: Path) -> str:
    """Conteúdo do arquivo sem os blocos gerados (cobertura, status e contribuidores) e sem blocos de código."""
    texto = _BLOCO_GERADO.sub("", caminho.read_text(encoding="utf-8"))
    texto = _BLOCO_CONTRIBUIDORES.sub("", _BLOCO_STATUS.sub("", texto))
    return re.sub(r"^(`{3,}).*?^\1", "", texto, flags=re.MULTILINE | re.DOTALL)


def _secoes(caminho: Path) -> dict[str, str]:
    """Corpo de cada seção ``##``, pelo título, na ordem da página."""
    partes = re.split(r"^## (.+)$", _texto(caminho), flags=re.MULTILINE)
    return dict(zip(partes[1::2], partes[2::2], strict=True))


def ancora(titulo: str) -> str:
    """Identificador que o Pandoc (e o Quarto) dá ao título, pelo algoritmo de ``auto_identifiers``.

    Tira a formatação (crases e asteriscos; o ``_`` de dentro do código fica),
    a pontuação fora de ``_-.``, troca espaços por hífen, põe em minúsculas e
    descarta o que vem antes da primeira letra (acentuada também).
    """
    texto = re.sub(r"[`*]", "", titulo).lower()
    texto = "".join(c for c in texto if c.isalnum() or c.isspace() or c in "_-.")
    texto = re.sub(r"\s+", "-", texto.strip())
    inicio = next((i for i, c in enumerate(texto) if c.isalpha()), len(texto))
    return texto[inicio:] or "section"


def test_ancora_segue_o_pandoc():
    assert ancora("Resumable collection (`retomada`)") == "resumable-collection-retomada"
    assert ancora("Pre-scraping count (`count_only`)") == "pre-scraping-count-count_only"
    assert ancora("1. Cada sistema fala uma língua") == "cada-sistema-fala-uma-língua"


@cache
def _ancoras(caminho: Path) -> frozenset[str]:
    return frozenset(ancora(t) for t in _TITULO.findall(_texto(caminho)))


def _alvo(origem: Path, link: str) -> tuple[Path | str, str]:
    """Arquivo que o link aponta (a fonte da página, no link do site) e a âncora; link externo fica como texto."""
    alvo, _, fragmento = link.partition("#")
    if alvo.startswith(SITE):
        pagina = Path(alvo.removeprefix(SITE) or "index.html")
        return (DOCS / pagina.with_suffix(".qmd") if pagina.suffix else DOCS / pagina / "index.qmd"), fragmento
    if re.match(r"[a-z]+:", alvo):
        return alvo, fragmento
    return (origem.parent / alvo if alvo else origem).resolve(), fragmento


def _links(origem: Path, texto: str) -> set[tuple[Path | str, str]]:
    return {_alvo(origem, link) for link in _LINK.findall(texto)}


def test_readme_e_index_tem_as_mesmas_secoes_com_os_mesmos_links():
    readme, index = _secoes(README), _secoes(INDEX)
    assert list(readme) == list(SECOES), "seção do README fora de SECOES: acrescente o par e a seção em docs/index.qmd"
    assert list(index) == [*SECOES.values(), *SO_NO_INDEX], "docs/index.qmd segue as seções do README, na mesma ordem"
    for pt, en in SECOES.items():
        assert _links(README, readme[pt]) == _links(INDEX, index[en]), f"links diferentes em '{pt}' / '{en}'"


def test_avisos_de_bloqueio_iguais_e_detalhados():
    readme = _AVISO.findall(_texto(README))
    assert readme == _AVISO.findall(_texto(INDEX)), "os avisos ⚠️ do README e de docs/index.qmd são os mesmos"
    detalhados = re.findall(r"^### (\w+)$", _secoes(SETUP)["Blocked portals"], re.MULTILINE)
    assert readme == detalhados, "cada aviso ⚠️ tem o relato completo em docs/setup.qmd > Blocked portals"


def test_extras_documentados():
    pyproject = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    extras = set(pyproject["project"]["optional-dependencies"]) - EXTRAS_INTERNOS
    secao = _secoes(SETUP)["Optional extras"]
    na_pagina = set(re.findall(r"^\| `(\w+)` \|", secao, re.MULTILINE)) | set(re.findall(r"`(\w+)` is an alias", secao))
    assert na_pagina == extras, "docs/setup.qmd > Optional extras lista cada extra do pyproject.toml"


@pytest.mark.parametrize("origem", [README, INDEX, SETUP, CONDUTAS, USO_RESPONSAVEL], ids=lambda p: p.name)
def test_links_apontam_para_o_que_existe(origem):
    quebrados = []
    for destino, fragmento in _links(origem, _texto(origem)):
        # Externo, ou a referência, gerada pelo quartodoc (guarda em tests/test_docs_referencia.py).
        if isinstance(destino, str) or DOCS / "reference" in destino.parents:
            continue
        if not destino.is_file():
            quebrados.append(f"{destino.relative_to(RAIZ)} não existe")
        elif fragmento and destino.suffix in {".md", ".qmd"} and fragmento not in _ancoras(destino):
            quebrados.append(f"sem o título de âncora #{fragmento} em {destino.relative_to(RAIZ)}")
    assert not quebrados, "\n".join(sorted(quebrados))
