"""Trava o texto escrito à mão do README e das páginas do site.

A tabela de cobertura, gerada, tem a guarda de ``tests/test_tabela_cobertura.py``;
o texto em volta dela é conferido aqui: os avisos ⚠️ de portal bloqueado são os
mesmos no README e em ``docs/tribunais.md``, cada um com o relato completo em
``docs/setup.md``; os extras da página contra o ``pyproject.toml``; e os links,
com as âncoras, apontam para o que existe.
O portal que bloqueia o raspador ganha aviso no README e em ``docs/tribunais.md``
e relato em ``docs/setup.md`` > **Portais bloqueados**; o extra novo entra em
**Extras opcionais**.

O Sphinx (``-W``, na perna ``site`` do CI) já reprova link quebrado entre as
páginas do site; este teste cobre o README, que aponta para o site publicado, e
roda sem gerar o site.
"""
import re
import tomllib
from functools import cache
from pathlib import Path

import pytest

from tests._docs_readme_index import EXTRAS_INTERNOS
from tests._helpers import gerador_docs
from tests._tooling import carregar_script, exigir_sem_sobra

RAIZ = Path(__file__).resolve().parents[1]
DOCS = RAIZ / "docs"
README = RAIZ / "README.md"
TRIBUNAIS = DOCS / "tribunais.md"
SETUP = DOCS / "setup.md"
SITE = "https://jtrecenti.github.io/juscraper/"
# Pastas que o docs/_gerar.py escreve a cada build: o link para elas é conferido pelo Sphinx.
GERADAS = ("reference", "tribunais", "_gerado")
tabela_cobertura = carregar_script("tabela_cobertura", RAIZ / "scripts" / "tabela_cobertura.py")

_TITULO = re.compile(r"^#{1,3} (.+)$", re.MULTILINE)
_ROTULO = re.compile(r"^\(([^)\s]+)\)=$", re.MULTILINE)
_AVISO = re.compile(r"^> ⚠️ \*\*(\w+) \(", re.MULTILINE)
_LINK = re.compile(r"\]\(([^)\s]+)\)")
_BLOCO_GERADO = re.compile(f"{re.escape(tabela_cobertura.INICIO)}.*?{re.escape(tabela_cobertura.FIM)}", re.DOTALL)
# O bloco de status, gerado por ``scripts/gerar_status.py``, tem a guarda de ``tests/test_status_documentacao.py``.
_BLOCO_STATUS = re.compile(r"<!-- status:inicio -->.*?<!-- status:fim -->", re.DOTALL)
# A lista de contribuidores, só no README e gerada por ``scripts/gerar_contribuidores.py``,
# tem a guarda de ``tests/test_contribuidores.py``.
_BLOCO_CONTRIBUIDORES = re.compile(r"<!-- contribuidores:inicio -->.*?<!-- contribuidores:fim -->", re.DOTALL)


def paginas_escritas() -> list[Path]:
    """O README e as páginas Markdown do site escritas à mão (fora das pastas geradas e de ``_dev``)."""
    return [
        README,
        *sorted(
            caminho
            for caminho in DOCS.rglob("*.md")
            if not {"_build", "_dev", "status", *GERADAS} & set(caminho.relative_to(DOCS).parts[:-1])
            and caminho.name != "README.md"
        ),
    ]


@cache
def _texto(caminho: Path) -> str:
    """Conteúdo do arquivo sem os blocos gerados (cobertura, status e contribuidores) e sem blocos de código."""
    texto = _BLOCO_GERADO.sub("", caminho.read_text(encoding="utf-8"))
    texto = _BLOCO_CONTRIBUIDORES.sub("", _BLOCO_STATUS.sub("", texto))
    return re.sub(r"^([`:]{3,}).*?^\1", "", texto, flags=re.MULTILINE | re.DOTALL)


def _secoes(caminho: Path) -> dict[str, str]:
    """Corpo de cada seção ``##``, pelo título, na ordem da página."""
    partes = re.split(r"^## (.+)$", _texto(caminho), flags=re.MULTILINE)
    return dict(zip(partes[1::2], partes[2::2], strict=True))


@cache
def _ancoras(caminho: Path) -> frozenset[str]:
    """As âncoras da página: a dos títulos até ``###`` (``myst_heading_anchors``) e os rótulos ``(nome)=``."""
    ancora = gerador_docs().ancora
    texto = caminho.read_text(encoding="utf-8")
    return frozenset({ancora(t) for t in _TITULO.findall(_texto(caminho))} | set(_ROTULO.findall(texto)))


def _alvo(origem: Path, link: str) -> tuple[Path | str, str]:
    """Arquivo que o link aponta (a fonte da página, no link do site) e a âncora; link externo fica como texto."""
    alvo, _, fragmento = link.partition("#")
    if alvo.startswith(SITE):
        pagina = Path(alvo.removeprefix(SITE) or "index.html")
        if not pagina.suffix:
            return DOCS / pagina / "index.md", fragmento
        # Fora as páginas, o build gera os arquivos para IAs (llms.txt, llms-full.txt), sem fonte em docs/.
        return (DOCS / pagina.with_suffix(".md") if pagina.suffix == ".html" else alvo), fragmento
    if re.match(r"[a-z]+:", alvo):
        return alvo, fragmento
    return (origem.parent / alvo if alvo else origem).resolve(), fragmento


def _links(origem: Path, texto: str) -> set[tuple[Path | str, str]]:
    return {_alvo(origem, link) for link in _LINK.findall(texto)}


def test_ancoras_leem_titulos_e_rotulos(tmp_path):
    pagina = tmp_path / "p.md"
    pagina.write_text("# Instalação e acesso\n\n(meu-rotulo)=\n## Login no JusBR e no PDPJ\n\n#### Fundo\n",
                      encoding="utf-8")
    assert _ancoras(pagina) == {"instalacao-e-acesso", "login-no-jusbr-e-no-pdpj", "meu-rotulo"}


def test_avisos_de_bloqueio_iguais_e_detalhados():
    readme = _AVISO.findall(_texto(README))
    assert readme, "o README não tem avisos ⚠️ no formato `> ⚠️ **SIGLA (motivo):**`"
    assert readme == _AVISO.findall(_texto(TRIBUNAIS)), "os avisos ⚠️ do README e de docs/tribunais.md são os mesmos"
    detalhados = re.findall(r"^### (\w+)$", _secoes(SETUP)["Portais bloqueados"], re.MULTILINE)
    assert readme == detalhados, "cada aviso ⚠️ tem o relato completo em docs/setup.md > Portais bloqueados"


def test_extras_documentados():
    pyproject = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    exigir_sem_sobra("EXTRAS_INTERNOS", EXTRAS_INTERNOS, pyproject["project"]["optional-dependencies"])
    extras = set(pyproject["project"]["optional-dependencies"]) - set(EXTRAS_INTERNOS)
    na_pagina = set(re.findall(r"^\| `(\w+)` \|", _secoes(SETUP)["Extras opcionais"], re.MULTILINE))
    assert na_pagina == extras, "docs/setup.md > Extras opcionais lista cada extra do pyproject.toml"


@pytest.mark.parametrize("origem", paginas_escritas(), ids=lambda p: p.relative_to(RAIZ).as_posix())
def test_links_apontam_para_o_que_existe(origem):
    quebrados = []
    for destino, fragmento in _links(origem, _texto(origem)):
        if isinstance(destino, str) or any(DOCS / pasta in destino.parents for pasta in GERADAS):
            continue
        if not destino.is_file():
            quebrados.append(f"{destino.relative_to(RAIZ)} não existe")
        elif fragmento and destino.suffix == ".md" and fragmento not in _ancoras(destino):
            quebrados.append(f"sem o título de âncora #{fragmento} em {destino.relative_to(RAIZ)}")
    assert not quebrados, "\n".join(sorted(quebrados))
