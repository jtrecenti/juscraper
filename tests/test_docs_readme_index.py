"""Trava o README (pt) e a página inicial do site (``docs/index.qmd``, en) um contra o outro.

O README é a porta de entrada no GitHub e no PyPI; ``docs/index.qmd`` é a
mesma página em inglês, no site. A tabela de cobertura, gerada, já tem a guarda
de ``tests/test_tabela_cobertura.py``; o texto escrito à mão em volta dela não
tinha nenhuma, e as duas páginas divergiam (o index tinha a frase do Falcão, o
README não). Os testes daqui exigem:

- as mesmas seções ``##`` nas duas, pelo par de títulos de ``SECOES``
  (o index pode ter seções a mais, as de ``SO_NO_INDEX``);
- os mesmos avisos ⚠️ de portal bloqueado nas duas, e o relato completo de
  cada um em ``docs/setup.qmd`` > **Blocked portals** (o README e o index
  trazem só o resumo);
- links do README e do index que apontam para arquivo ou página que existe, e
  para âncora que existe nela.
"""
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
DOCS = RAIZ / "docs"
README = RAIZ / "README.md"
INDEX = DOCS / "index.qmd"
SETUP = DOCS / "setup.qmd"
SITE = "https://jtrecenti.github.io/juscraper/"

# Título ``##`` do README -> título ``##`` do index. Seção nova no README entra
# aqui e no index, na mesma ordem.
SECOES = {
    "Instalação": "Installation",
    "Exemplo rápido": "Quick example",
    "Cobertura": "Coverage",
    "Diferenciais": "What sets juscraper apart",
    "Restrições": "Limitations",
    "Documentação": "Documentation",
    "Contribuição": "Contributing",
    "Licença": "License",
}
# Seções que só o site tem: história e créditos, que não ajudam a escolher a biblioteca.
SO_NO_INDEX = ["About"]

_TITULO_2 = re.compile(r"^## (.+)$", re.MULTILINE)
_TITULO = re.compile(r"^#{1,6} (.+)$", re.MULTILINE)
_AVISO = re.compile(r"^> ⚠️ \*\*(\w+) —", re.MULTILINE)
_LINK = re.compile(r"\]\(([^)\s]+)\)")
_BLOCO_GERADO = re.compile(r"<!-- tabela-cobertura:inicio.*?<!-- tabela-cobertura:fim -->", re.DOTALL)


def _texto(caminho: Path) -> str:
    """Conteúdo do arquivo sem o bloco gerado da tabela de cobertura, sem blocos de código e sem callouts.

    O título do callout do Quarto (``## Notebook runtime...`` dentro de
    ``::: {.callout-warning}``) não é seção da página.
    """
    texto = _BLOCO_GERADO.sub("", caminho.read_text(encoding="utf-8"))
    return re.sub(r"^(```|:::).*?^\1", "", texto, flags=re.MULTILINE | re.DOTALL)


def _secao(texto: str, titulo: str) -> str:
    """Corpo da seção ``## titulo``, até a próxima seção ``##``."""
    marca = f"\n## {titulo}\n"
    assert marca in texto, f"seção '## {titulo}' ausente"
    return texto.split(marca, 1)[1].split("\n## ", 1)[0]


def ancora(titulo: str) -> str:
    """Identificador que o Pandoc (e o Quarto) dá ao título: o mesmo algoritmo de ``auto_identifiers``."""
    texto = re.sub(r"[`*_]", "", titulo).lower()
    texto = "".join(c for c in texto if c.isalnum() or c.isspace() or c in "_-.")
    texto = re.sub(r"\s+", "-", texto.strip())
    return re.sub(r"^[^a-z]+", "", texto)


def test_ancora_segue_o_pandoc():
    assert ancora("Resumable collection (`retomada`)") == "resumable-collection-retomada"
    assert ancora("JusBR and PDPJ authentication") == "jusbr-and-pdpj-authentication"
    assert ancora("1. Cada sistema fala uma língua") == "cada-sistema-fala-uma-língua"


def test_readme_e_index_tem_as_mesmas_secoes():
    readme = _TITULO_2.findall(_texto(README))
    index = _TITULO_2.findall(_texto(INDEX))
    assert readme == list(SECOES), "seção do README fora de SECOES: acrescente o par e a seção em docs/index.qmd"
    esperado = [*SECOES.values(), *SO_NO_INDEX]
    assert index == esperado, "as seções de docs/index.qmd devem seguir as do README, na mesma ordem"


def test_avisos_de_bloqueio_iguais_e_detalhados():
    readme = _AVISO.findall(_texto(README))
    index = _AVISO.findall(_texto(INDEX))
    assert readme == index, "os avisos ⚠️ do README e de docs/index.qmd devem ser os mesmos, na mesma ordem"
    detalhados = re.findall(r"^### (\w+)$", _secao(_texto(SETUP), "Blocked portals"), re.MULTILINE)
    assert readme == detalhados, (
        "cada aviso ⚠️ do README tem o relato completo em docs/setup.qmd > Blocked portals (### <SIGLA>), na mesma ordem"
    )


def _ancoras(caminho: Path) -> set[str]:
    return {ancora(t) for t in _TITULO.findall(_texto(caminho))}


def _destino(origem: Path, alvo: str) -> Path | None:
    """Arquivo local que o link aponta, ou ``None`` para link externo que não é do site."""
    if alvo.startswith(SITE):
        pagina = alvo.removeprefix(SITE) or "index.html"
        if pagina.endswith("/"):
            pagina += "index.html"
        if pagina.startswith("reference/"):
            # Gerada pelo quartodoc; a guarda dela é tests/test_docs_referencia.py.
            return None
        return DOCS / Path(pagina).with_suffix(".qmd")
    if re.match(r"[a-z]+:", alvo):
        return None
    caminho = origem.parent / alvo
    return None if caminho.parts[-2:] == ("reference", "index.qmd") else caminho


@pytest.mark.parametrize("origem", [README, INDEX, SETUP], ids=lambda p: p.name)
def test_links_apontam_para_o_que_existe(origem):
    quebrados = []
    for link in _LINK.findall(_texto(origem)):
        alvo, _, fragmento = link.partition("#")
        destino = origem if not alvo else _destino(origem, alvo)
        if destino is None:
            continue
        if not destino.is_file():
            quebrados.append(f"{link}: {destino.relative_to(RAIZ)} não existe")
        elif fragmento and destino.suffix in {".md", ".qmd"} and fragmento not in _ancoras(destino):
            quebrados.append(f"{link}: sem o título de âncora #{fragmento} em {destino.relative_to(RAIZ)}")
    assert not quebrados, "\n".join(quebrados)
