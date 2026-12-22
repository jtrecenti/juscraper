"""Confere as citações de ``docs/_dev/`` e do ``CONTRIBUTING.md``: o arquivo e a seção citados existem.

O guia de desenvolvimento mora em ``docs/_dev/<tema>.md``, e o código, os testes, os scripts, os
workflows e a documentação o citam como ``docs/_dev/<arquivo>.md > **Seção**`` (ou
``CONTRIBUTING.md > **Seção**``). Entre os documentos de ``docs/_dev/``, a citação leva só o nome
do arquivo (``falhas.md > **Seção**``). O gate reprova a citação cujo arquivo ou título de seção
não existe mais, o link para um documento ou âncora que sumiu e a menção a ``docs/_dev/*.md``
inexistente: sem ele, uma reorganização dos documentos deixaria as citações apontando para o
nada sem ninguém ver.

Formatos aceitos depois do ``>``: a seção em negrito (``**Título**``, em cadeia para a subseção:
``**A** > **B**``) ou o título sem negrito, seguido de qualquer texto (``> Gate de tipos, item 3``).
A citação pode quebrar de linha no meio, com o prefixo de comentário (``#``, ``*``) no começo da
linha seguinte.
"""

import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
DEV = RAIZ / "docs" / "_dev"
CONTRIBUTING = RAIZ / "CONTRIBUTING.md"

# Onde as citações moram: pastas varridas inteiras e arquivos soltos da raiz.
PASTAS = ("src", "tests", "scripts", "docs", ".github")
SUFIXOS = {".py", ".md", ".qmd", ".yml", ".yaml", ".toml", ".lua", ".cfg", ".ini"}
SOLTOS = (".gitattributes", ".pre-commit-config.yaml", ".readthedocs.yml")
PASTAS_IGNORADAS = {"__pycache__", ".venv", "node_modules", "_site", ".quarto", "samples"}

# O próprio teste cita formatos de exemplo, e os dos testes de unidade são falsos de propósito.
ESTE = Path(__file__).resolve()

_ARQUIVO = r"(?P<arquivo>docs/_dev/[A-Za-z0-9_-]+\.md|CONTRIBUTING\.md|(?<![\w/.-])[A-Za-z0-9_-]+\.md)"
# Entre o arquivo e o ``>`` cabem crases, parêntese, espaço e uma quebra de linha com prefixo de comentário.
_ENTRE = r"[`)\]]*[ \t]*(?:\n[ \t]*(?:#+|\*(?!\*)|//)?[ \t]*)?>[ \t]*(?:\n[ \t]*(?:#+|\*(?!\*)|//)?[ \t]*)?"
CITACAO = re.compile(_ARQUIVO + _ENTRE + r"(?P<resto>[^\n]*(?:\n[ \t]*(?:#+|\*(?!\*)|//)?[ \t]*[^\n]*){0,2})")
SECAO_EM_NEGRITO = re.compile(r"\*\*(?P<titulo>(?:(?!\*\*).)+?)\*\*", re.DOTALL)
MENCAO = re.compile(r"docs/_dev/(?P<arquivo>[A-Za-z0-9_-]+\.md)")
LINK = re.compile(r"\]\((?P<alvo>[^)\s]*)\)")
CERCA = re.compile(r"^\s*(```|~~~)")
TITULO = re.compile(r"^(#{1,6})[ \t]+(?P<titulo>.+?)[ \t#]*$")
ROTULO = re.compile(r"^[ \t]*(?:(?:[-*+]|\d+\.)[ \t]+)?\*\*(?P<titulo>(?:(?!\*\*).)+?)\*\*")
LITERAIS_EMENDADOS = re.compile(r"\"[ \t]*\n[ \t]*f?\"")
PREFIXO_DE_COMENTARIO = re.compile(r"\s*\n[ \t]*(?:#+|\*(?!\*)|//)?[ \t]*")


def _normalizar(texto: str) -> str:
    """Junta as quebras de linha com prefixo de comentário e colapsa os espaços."""
    emendado = LITERAIS_EMENDADOS.sub("", texto)  # ``"...> "\n "Seção"`` de literais seguidos em Python
    return re.sub(r"\s+", " ", PREFIXO_DE_COMENTARIO.sub(" ", emendado)).strip()


def titulos_de(markdown: str) -> set[str]:
    """Títulos de um Markdown, fora dos blocos de código, no texto normalizado.

    Valem os títulos (``#``) e o rótulo em negrito que abre um item de lista ou um parágrafo
    (``- **Peças baixadas com a consulta.** ...``, sem o ponto final), que os documentos citam
    como subseção.
    """
    titulos: set[str] = set()
    em_cerca = False
    for linha in markdown.splitlines():
        if CERCA.match(linha):
            em_cerca = not em_cerca
        elif not em_cerca and (m := TITULO.match(linha)):
            titulos.add(_normalizar(m["titulo"]))
        elif not em_cerca and (m := ROTULO.match(linha)):
            titulos.add(_normalizar(m["titulo"]).rstrip(".:"))
    return titulos


def ancora_do_github(titulo: str) -> str:
    """A âncora que o GitHub gera para um título: minúsculas, sem pontuação, espaço vira hífen."""
    sem_marcas = re.sub(r"[`*_]", "", titulo).lower()
    return re.sub(r"[^\w\- ]", "", sem_marcas).replace(" ", "-")


def secoes_citadas(resto: str) -> tuple[list[str], str]:
    """As seções em negrito encadeadas no começo de ``resto`` e o texto que sobra depois delas.

    Sem negrito no começo, devolve lista vazia e o texto inteiro (citação com o título solto).
    """
    secoes: list[str] = []
    sobra = resto
    while m := re.match(r"\s*\*\*(?P<titulo>(?:(?!\*\*).)+?)\*\*", sobra, re.DOTALL):
        secoes.append(_normalizar(m["titulo"]))
        sobra = sobra[m.end() :]
        encadeada = re.match(r"\s*>\s*(?=\*\*)", sobra)
        if not encadeada:
            break
        sobra = sobra[encadeada.end() :]
    return secoes, sobra


def titulo_solto_existe(sobra: str, titulos: set[str]) -> bool:
    """Algum título abre o texto de ``sobra`` e termina numa borda de palavra."""
    texto = _normalizar(sobra).lstrip('" ').replace("`", "")
    return any(
        texto.startswith(titulo) and not re.match(r"\w", texto[len(titulo) :][:1])
        for titulo in (t.replace("`", "") for t in titulos)
    )


class Documentos:
    """Cache dos arquivos de ``docs/_dev/`` e do ``CONTRIBUTING.md`` e dos títulos de cada um."""

    def __init__(self, dev: Path = DEV, contributing: Path = CONTRIBUTING) -> None:
        self.dev = dev
        self.contributing = contributing
        self._titulos: dict[Path, set[str]] = {}

    def caminho(self, arquivo: str, *, de_dentro_de_dev: bool) -> Path | None:
        """O arquivo citado, ou ``None`` se não existe."""
        if arquivo == "CONTRIBUTING.md":
            alvo = self.contributing
        elif arquivo.startswith("docs/_dev/"):
            alvo = self.dev / arquivo.removeprefix("docs/_dev/")
        elif de_dentro_de_dev:
            alvo = self.dev / arquivo
        else:
            return None
        return alvo if alvo.is_file() else None

    def titulos(self, caminho: Path) -> set[str]:
        if caminho not in self._titulos:
            self._titulos[caminho] = titulos_de(caminho.read_text(encoding="utf-8"))
        return self._titulos[caminho]


def arquivos_varridos(raiz: Path = RAIZ) -> list[Path]:
    """Os arquivos de texto que podem citar a documentação, menos o próprio teste."""
    achados = [raiz / nome for nome in SOLTOS if (raiz / nome).is_file()]
    achados += [p for p in raiz.glob("*") if p.is_file() and p.suffix in SUFIXOS]
    for pasta in PASTAS:
        for caminho in (raiz / pasta).rglob("*"):
            if (
                caminho.is_file()
                and caminho.suffix in SUFIXOS
                and not PASTAS_IGNORADAS.intersection(caminho.relative_to(raiz).parts)
            ):
                achados.append(caminho)
    return sorted(p for p in set(achados) if p.resolve() != ESTE)


def _linha(texto: str, posicao: int) -> int:
    return texto.count("\n", 0, posicao) + 1


def _problemas_das_citacoes(texto: str, origem: Path, docs: Documentos) -> list[str]:
    de_dentro_de_dev = docs.dev in origem.parents
    problemas: list[str] = []
    for m in CITACAO.finditer(texto):
        arquivo = m["arquivo"]
        if "/" not in arquivo and arquivo != "CONTRIBUTING.md" and not de_dentro_de_dev:
            continue  # ``X.md >`` fora de docs/_dev/ sem o diretório não é citação do guia
        onde = f"{origem}:{_linha(texto, m.start())}"
        caminho = docs.caminho(arquivo, de_dentro_de_dev=de_dentro_de_dev)
        if caminho is None:
            problemas.append(f"{onde}: o arquivo {arquivo} não existe")
            continue
        titulos = docs.titulos(caminho)
        secoes, sobra = secoes_citadas(m["resto"])
        if secoes:
            problemas += [f"{onde}: {arquivo} não tem a seção **{secao}**" for secao in secoes if secao not in titulos]
        elif not titulo_solto_existe(sobra, titulos):
            problemas.append(f"{onde}: {arquivo} não tem a seção que começa com {_normalizar(sobra)[:60]!r}")
    return problemas


def _problemas_das_mencoes(texto: str, origem: Path, docs: Documentos) -> list[str]:
    return [
        f"{origem}:{_linha(texto, m.start())}: docs/_dev/{m['arquivo']} não existe"
        for m in MENCAO.finditer(texto)
        if not (docs.dev / m["arquivo"]).is_file()
    ]


def _problemas_dos_links(texto: str, origem: Path, docs: Documentos) -> list[str]:
    problemas: list[str] = []
    for m in LINK.finditer(texto):
        alvo, _, ancora = m["alvo"].partition("#")
        if m["alvo"].startswith(("http:", "https:", "mailto:")) or not m["alvo"].strip("#"):
            continue
        destino = (origem.parent / alvo).resolve() if alvo else origem
        if docs.dev not in destino.parents and destino != docs.contributing:
            continue  # só os links para o guia (a âncora local das páginas do site segue a regra do Sphinx)
        onde = f"{origem}:{_linha(texto, m.start())}"
        if not destino.is_file():
            problemas.append(f"{onde}: o link {m['alvo']} não aponta para um arquivo")
        elif ancora and ancora not in {ancora_do_github(t) for t in docs.titulos(destino)}:
            problemas.append(f"{onde}: o link {m['alvo']} aponta para uma âncora que não existe")
    return problemas


def problemas_do_texto(texto: str, origem: Path, docs: Documentos) -> list[str]:
    """Citações, menções e links de ``texto`` cujo arquivo, seção ou âncora não existe."""
    problemas = _problemas_das_citacoes(texto, origem, docs) + _problemas_das_mencoes(texto, origem, docs)
    if origem.suffix in {".md", ".qmd"}:
        problemas += _problemas_dos_links(texto, origem, docs)
    return problemas


def test_citacoes_do_guia_apontam_para_arquivo_e_secao_que_existem() -> None:
    docs = Documentos()
    problemas: list[str] = []
    for arquivo in arquivos_varridos():
        texto = arquivo.read_text(encoding="utf-8", errors="ignore")
        problemas += problemas_do_texto(texto, arquivo, docs)
    assert not problemas, "citações quebradas:\n" + "\n".join(p.replace(str(RAIZ) + "/", "") for p in problemas)


def test_o_gate_varre_o_codigo_e_os_documentos() -> None:
    varridos = {p.relative_to(RAIZ).parts[0] for p in arquivos_varridos()}
    assert {"src", "tests", "scripts", "docs", ".github"} <= varridos
    if DEV.is_dir():  # a pasta some quando o último documento é apagado
        assert any(p.parent == DEV for p in arquivos_varridos())
    assert CONTRIBUTING.is_file()
    assert titulos_de(CONTRIBUTING.read_text(encoding="utf-8"))


@pytest.fixture
def guia(tmp_path: Path) -> Documentos:
    dev = tmp_path / "docs" / "_dev"
    dev.mkdir(parents=True)
    (dev / "falhas.md").write_text(
        "# Falhas\n\n## Matriz de falhas\n\n### Falha por linha\n\n```\n# fora\n```\n", encoding="utf-8"
    )
    contributing = tmp_path / "CONTRIBUTING.md"
    contributing.write_text(
        "# Como contribuir\n\n## Política de deprecação\n\n## Regras de todo PR\n", encoding="utf-8"
    )
    return Documentos(dev, contributing)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Ver docs/_dev/falhas.md > **Matriz de falhas**.", 0),
        ("Ver ``docs/_dev/falhas.md`` > **Falha por linha** > **Matriz de falhas**.", 0),
        ("Ver `CONTRIBUTING.md` > **Regras de todo PR** (5).", 0),
        ("# Ver docs/_dev/falhas.md >\n# **Matriz de\n# falhas**.", 0),
        ("Ver docs/_dev/falhas.md > Matriz de falhas, item 3.", 0),
        ("Ver docs/_dev/falhas.md > **Matriz de falha**.", 1),
        ("Ver docs/_dev/falhas.md > **Matriz de falhas** > **Inexistente**.", 1),
        ("Ver docs/_dev/falhas.md > Matriz de falhasX.", 1),
        ("Ver docs/_dev/falhas.md > fora.", 1),
        ("Ver docs/_dev/sumiu.md > **Matriz de falhas**.", 2),
        ("Ver `CONTRIBUTING.md` > **Antes de mexer em**.", 1),
        ("Ver docs/_dev/sumiu.md sem seção.", 1),
        ("README.md > **qualquer**, fora de docs/_dev/, não é citação do guia.", 0),
    ],
)
def test_o_gate_reprova_so_a_citacao_quebrada(guia: Documentos, texto: str, esperado: int) -> None:
    assert len(problemas_do_texto(texto, guia.dev.parent.parent / "src" / "x.py", guia)) == esperado


def test_citacao_entre_documentos_leva_so_o_nome_do_arquivo(guia: Documentos) -> None:
    origem = guia.dev / "falhas.md"
    assert not problemas_do_texto("Ver `falhas.md` > **Matriz de falhas**.", origem, guia)
    assert problemas_do_texto("Ver `falhas.md` > **Outra**.", origem, guia)
    assert problemas_do_texto("Ver `sumiu.md` > **Matriz de falhas**.", origem, guia)


def test_links_do_guia_conferem_arquivo_e_ancora(guia: Documentos) -> None:
    origem = guia.contributing
    links_certos = "[a](#política-de-deprecação) [b](docs/_dev/falhas.md#matriz-de-falhas)"
    assert not problemas_do_texto(links_certos, origem, guia)
    assert problemas_do_texto("[a](#politica)", origem, guia)
    assert problemas_do_texto("[b](docs/_dev/falhas.md#nao-existe)", origem, guia)
    assert problemas_do_texto("[b](docs/_dev/sumiu.md)", origem, guia)
    assert not problemas_do_texto("[externo](https://exemplo.org/x.md#y) [outro](CONDUCT.md)", origem, guia)
