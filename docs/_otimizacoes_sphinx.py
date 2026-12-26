"""Otimizações de build do Sphinx aplicadas em ``docs/conf.py`` sem alterar o HTML nem o ``llms.txt`` gerado."""

from __future__ import annotations

import importlib
import posixpath
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cache
from html import escape
from pathlib import Path
from typing import Any, Protocol
from weakref import WeakKeyDictionary

from bs4 import BeautifulSoup, Tag

#: Prefixo lido para extrair o primeiro parágrafo de cada ``.html.md`` (com fallback para o arquivo todo).
_PREFIXO_DESCRICAO = 1_536
_ANCORA_VAZIA = re.compile(r"^<a\b[^>]*>\s*</a>$", re.IGNORECASE)
_META_DESCRICOES = "_juscraper_meta_descricoes"
_DOCS_ALTERADOS = "_juscraper_docs_alterados"


class _Tags(Protocol):
    def has(self, tag: str) -> bool: ...


class _Env(Protocol):
    docname: str


class _Builder(Protocol):
    env: _Env

    def get_target_uri(self, docname: str, typ: str | None = None) -> str: ...
    def render_partial(self, node: object) -> dict[str, str]: ...


class _App(Protocol):
    env: _Env
    tags: _Tags
    config: object
    builder: _Builder

    def connect(self, event: str, callback: Callable[..., object], priority: int = 500) -> int: ...


class _No(Protocol):
    tagname: str

    def get(self, key: str) -> object: ...


class _Doctree(Protocol):
    def findall(self, condition: Callable[[_No], bool]) -> Iterable[_No]: ...


class _ExtratorProsa(Protocol):
    def __call__(self, text: str, *, ignore_code_blocks: bool = False) -> str: ...


class _GeradorLLM(Protocol):
    app: _App
    outdir: Path | None
    _docname_by_output_file: dict[Path, str]

    def _summary_enabled(self) -> bool: ...
    def generate_page_summary(self, docname: str, md_file: Path) -> str: ...


# ---------------------------------------------------------------------------
# 1. sphinx_llm: cache de descrições, leitura do prefixo e pulo incremental
# ---------------------------------------------------------------------------


def _registrar_meta_descricao(app: _App, doctree: _Doctree) -> None:
    """Guarda ``<meta name="description">`` no ``env`` para evitar desserializar o doctree depois."""
    docname = app.env.docname
    descricoes: dict[str, str] = getattr(app.env, _META_DESCRICOES, None) or {}
    setattr(app.env, _META_DESCRICOES, descricoes)
    descricoes.pop(docname, None)
    for no in doctree.findall(lambda n: getattr(n, "tagname", None) == "meta"):
        conteudo = no.get("content")
        if no.get("name") == "description" and isinstance(conteudo, str) and conteudo.strip():
            descricoes[docname] = conteudo.strip()
            break


def _mesclar_meta_descricoes(_app: _App, env: _Env, _docnames: set[str], other: _Env) -> None:
    """Mescla o cache de ``<meta name="description">`` quando o Sphinx lê em paralelo (``-j``)."""
    destino: dict[str, str] = getattr(env, _META_DESCRICOES, None) or {}
    setattr(env, _META_DESCRICOES, destino)
    destino.update(getattr(other, _META_DESCRICOES, None) or {})


def _marcar_alterados(app: _App, _env: _Env, added: set[str], changed: set[str], removed: set[str]) -> list[str]:
    setattr(app, _DOCS_ALTERADOS, bool(added or changed or removed))
    return []


def _descricao_no_trecho(
    trecho: str,
    extract_prose: _ExtratorProsa,
    markdown_lines_to_plain_text: Callable[[list[str]], list[str]],
) -> str | None:
    """Primeiro parágrafo significativo de ``trecho`` (mesma regra de ``sphinx_llm.txt``), ou ``None``."""
    conteudo = extract_prose(trecho, ignore_code_blocks=True)
    linhas = conteudo.split("\n")
    for linha, texto in zip(linhas, markdown_lines_to_plain_text(linhas), strict=False):
        limpa = linha.strip()
        if (
            limpa
            and not limpa.startswith(("#", "<!--", "-->", ".."))
            and not limpa.lower().startswith("<meta ")
            and not _ANCORA_VAZIA.match(limpa)
            and len(texto) > 10
        ):
            return texto[:100] + "..." if len(texto) > 100 else texto
    return None


def _extrair_descricao_rapida(
    md_file: Path,
    extract_prose: _ExtratorProsa,
    markdown_lines_to_plain_text: Callable[[list[str]], list[str]],
) -> str:
    """Extrai a descrição lendo só o começo do Markdown; cai para o arquivo inteiro se não achar."""
    try:
        with md_file.open(encoding="utf-8") as arquivo:
            trecho = arquivo.read(_PREFIXO_DESCRICAO)
            resto = arquivo.read(1)
        if resto:
            corte = trecho.rfind("\n")
            if corte > 0:
                trecho = trecho[:corte]
        achado = _descricao_no_trecho(trecho, extract_prose, markdown_lines_to_plain_text)
        if achado is not None:
            return achado
        if resto:
            completo = md_file.read_text(encoding="utf-8")
            achado = _descricao_no_trecho(completo, extract_prose, markdown_lines_to_plain_text)
            if achado is not None:
                return achado
    except OSError:
        pass
    nome = md_file.stem.replace(".html", "")
    if nome == "index":
        return "Main documentation page"
    if nome == "test":
        return "Testing and example page"
    return "Page content"


def _ja_atualizado(gerador: _GeradorLLM) -> bool:
    if getattr(gerador.app, _DOCS_ALTERADOS, True) or gerador.outdir is None:
        return False
    if not (gerador.outdir / "llms.txt").is_file():
        return False
    return not getattr(gerador.app.config, "llms_txt_full_build", False) or (gerador.outdir / "llms-full.txt").is_file()


_GERADORES_PULADOS: WeakKeyDictionary[object, bool] = WeakKeyDictionary()
_CACHE_DESCRICOES: WeakKeyDictionary[object, dict[Path, str]] = WeakKeyDictionary()


def _otimizar_sphinx_llm(app: _App) -> None:
    """Acelera o ``sphinx_llm``: cacheia descrições, evita reparse do arquivo inteiro e pula build sem mudança."""
    setattr(app, _DOCS_ALTERADOS, True)
    app.connect("env-get-outdated", _marcar_alterados)
    app.connect("doctree-read", _registrar_meta_descricao)
    app.connect("env-merge-info", _mesclar_meta_descricoes)
    _trocar_gerador_llm()


@cache  # troca uma vez por processo
def _trocar_gerador_llm() -> None:
    llm_txt = importlib.import_module("sphinx_llm.txt")
    extract_mod = importlib.import_module("sphinx_llm.extract_prose")
    extract_prose: _ExtratorProsa = extract_mod.extract_prose
    markdown_lines_to_plain_text: Callable[[list[str]], list[str]] = extract_mod.markdown_lines_to_plain_text
    gerador_cls = llm_txt.MarkdownGenerator

    orig_build = gerador_cls.build_markdown_files
    orig_combine = gerador_cls.combine_builds

    def build_markdown_files_rapido(self: _GeradorLLM, *args: Any, **kwargs: Any) -> object:
        if _ja_atualizado(self):
            _GERADORES_PULADOS[self] = True
            return None
        _GERADORES_PULADOS[self] = False
        return orig_build(self, *args, **kwargs)

    def combine_builds_rapido(self: _GeradorLLM, *args: Any, **kwargs: Any) -> object:
        if _GERADORES_PULADOS.get(self, False):
            return None
        return orig_combine(self, *args, **kwargs)

    def get_page_description_rapido(self: _GeradorLLM, md_file: Path) -> str:
        cache = _CACHE_DESCRICOES.setdefault(self, {})
        if md_file in cache:
            return cache[md_file]

        docname = self._docname_by_output_file.get(md_file, "")
        meta_descricoes: dict[str, str] = getattr(self.app.env, _META_DESCRICOES, {})
        if docname and docname in meta_descricoes:
            resultado = meta_descricoes[docname]
        elif docname and self._summary_enabled():
            resultado = str(self.generate_page_summary(docname, md_file))
        else:
            resultado = _extrair_descricao_rapida(md_file, extract_prose, markdown_lines_to_plain_text)
        cache[md_file] = resultado
        return resultado

    gerador_cls.build_markdown_files = build_markdown_files_rapido
    gerador_cls.combine_builds = combine_builds_rapido
    gerador_cls.get_page_description = get_page_description_rapido


# ---------------------------------------------------------------------------
# 2. sphinx.pycode: cachear PycodeError para não reanalisar o mesmo módulo
# ---------------------------------------------------------------------------

_ERROS_PYCODE: WeakKeyDictionary[object, Exception] = WeakKeyDictionary()


@cache  # troca uma vez por processo
def _otimizar_module_analyzer() -> None:
    """Memoriza ``PycodeError`` em ``ModuleAnalyzer.analyze`` para evitar reparses repetidos do mesmo arquivo."""
    pycode_mod = importlib.import_module("sphinx.pycode")
    erros_mod = importlib.import_module("sphinx.errors")
    analyzer_cls = pycode_mod.ModuleAnalyzer
    pycode_error: type[Exception] = erros_mod.PycodeError
    orig_analyze = analyzer_cls.analyze

    def analyze_com_cache(self: object) -> None:
        erro_anterior = _ERROS_PYCODE.get(self)
        if erro_anterior is not None:
            raise erro_anterior.with_traceback(None)
        try:
            orig_analyze(self)
        except pycode_error as erro:
            _ERROS_PYCODE[self] = erro
            raise

    analyzer_cls.analyze = analyze_com_cache


# ---------------------------------------------------------------------------
# 3. busca: cachear os radicais entre páginas
# ---------------------------------------------------------------------------


@cache  # troca uma vez por processo
def _otimizar_radicais() -> None:
    """Guarda o radical de cada palavra entre páginas; o Sphinx refaz o cache a cada página."""
    busca_cls = importlib.import_module("sphinx.search.pt").SearchPortuguese
    orig_stem: Callable[[object, str], str] = busca_cls.stem
    radicais: dict[str, str] = {}

    def stem_com_cache(self: object, word: str) -> str:
        radical = radicais.get(word)
        if radical is None:
            radical = radicais[word] = orig_stem(self, word)
        return radical

    busca_cls.stem = stem_com_cache


# ---------------------------------------------------------------------------
# 4. furo: construir a árvore lateral uma única vez e derivar cada página
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _NoNav:
    """Bloco da árvore lateral do Furo pré-decomposto para renderizar cada página em O(nós)."""

    tipo: str  # "raw", "ul", "li", "a", "input"
    texto: str = ""
    href: str = ""
    classes: tuple[str, ...] = ()
    attrs_antes: str = ""
    attrs_depois: str = ""
    filhos: tuple[_NoNav, ...] = ()
    no_id: int = -1


def _extrair_classes(tag: Tag) -> tuple[str, ...]:
    valor = tag.get("class")
    if isinstance(valor, list):
        return tuple(str(c) for c in valor)
    return (str(valor),) if valor else ()


def _partes_input(tag: Tag) -> tuple[str, str]:
    """Separa os atributos ordenados de ``<input>`` no ponto onde ``checked=""`` entra alfabeticamente."""
    antes: list[str] = []
    depois: list[str] = []
    for chave in sorted(tag.attrs):
        if chave == "checked":
            continue
        valor = tag.attrs[chave]
        texto = " ".join(valor) if isinstance(valor, list) else str(valor)
        par = f' {chave}="{escape(texto, quote=True)}"'
        (antes if chave < "checked" else depois).append(par)
    return "".join(antes), "".join(depois)


@dataclass(frozen=True)
class _EstadoNav:
    """Estado ativo de uma página ao renderizar a árvore lateral."""

    diretorio: str
    links_ativos: set[int]
    ancestrais: set[int]
    ultimo_li: int


class _ArvoreNavFuro:
    """Modelo compilado da árvore lateral do Furo para um build, reutilizado em todas as páginas HTML."""

    def __init__(self, base_html: str) -> None:
        self.base_html = base_html
        self._proximo_id = 0
        self._pais: dict[int, int | None] = {}
        self._links_por_href: dict[str, list[int]] = {}
        self._cache_href_por_dir: dict[str, dict[str, str]] = {"": {}}
        soup = BeautifulSoup(base_html, "html.parser")
        self._raizes = tuple(self._compilar(filho, None) for filho in soup.contents)

    def _novo_id(self, pai: int | None) -> int:
        no_id = self._proximo_id
        self._proximo_id += 1
        self._pais[no_id] = pai
        return no_id

    def _compilar(self, elemento: object, pai: int | None) -> _NoNav:
        if not isinstance(elemento, Tag):
            return _NoNav("raw", texto=str(elemento))
        nome = elemento.name
        if nome == "ul":
            no_id = self._novo_id(pai)
            filhos = tuple(self._compilar(c, no_id) for c in elemento.contents)
            return _NoNav("ul", classes=_extrair_classes(elemento), filhos=filhos, no_id=no_id)
        if nome == "li":
            no_id = self._novo_id(pai)
            filhos = tuple(self._compilar(c, no_id) for c in elemento.contents)
            return _NoNav("li", classes=_extrair_classes(elemento), filhos=filhos, no_id=no_id)
        if nome == "a":
            no_id = self._novo_id(pai)
            href = str(elemento.get("href") or "")
            self._links_por_href.setdefault(href, []).append(no_id)
            miolo = "".join(str(c) for c in elemento.contents)
            return _NoNav("a", texto=miolo, href=href, classes=_extrair_classes(elemento), no_id=no_id)
        if nome == "input":
            antes, depois = _partes_input(elemento)
            return _NoNav("input", attrs_antes=antes, attrs_depois=depois, no_id=pai if pai is not None else -1)
        return _NoNav("raw", texto=str(elemento))

    def _href_relativo(self, diretorio: str, destino: str) -> str:
        if not destino or destino.startswith("#") or "://" in destino:
            return destino
        if not diretorio:
            return destino
        tabela = self._cache_href_por_dir.setdefault(diretorio, {})
        relativo = tabela.get(destino)
        if relativo is None:
            relativo = posixpath.relpath(destino, start=diretorio)
            tabela[destino] = relativo
        return relativo

    def _ativos(self, uri_pagina: str) -> tuple[set[int], set[int], int]:
        links = self._links_por_href.get(uri_pagina, ())
        if not links:
            return set(), set(), -1
        links_ativos = set(links)
        ancestrais: set[int] = set()
        ultimo_li = -1
        for link_id in links:
            atual = self._pais.get(link_id)
            if atual is not None:
                ultimo_li = atual
            while atual is not None:
                ancestrais.add(atual)
                atual = self._pais.get(atual)
        return links_ativos, ancestrais, ultimo_li

    def renderizar(self, uri_pagina: str) -> str:
        """Devolve o HTML exato do Furo para a página ``uri_pagina``."""
        diretorio = posixpath.dirname(uri_pagina)
        links_ativos, ancestrais, ultimo_li = self._ativos(uri_pagina)
        if not diretorio and not links_ativos:
            return self.base_html

        estado = _EstadoNav(diretorio, links_ativos, ancestrais, ultimo_li)
        saida: list[str] = []
        self._emitir_lista(self._raizes, estado, saida)
        return "".join(saida)

    def _emitir_lista(self, nos: tuple[_NoNav, ...], estado: _EstadoNav, saida: list[str]) -> None:
        for no in nos:
            self._emitir(no, estado, saida)

    def _emitir_li(self, no: _NoNav, estado: _EstadoNav, saida: list[str]) -> None:
        li_classes = list(no.classes)
        if no.no_id in estado.ancestrais and "current" not in li_classes:
            li_classes.insert(1 if li_classes else 0, "current")
        if no.no_id == estado.ultimo_li and "current-page" not in li_classes:
            li_classes.append("current-page")
        saida.append(f'<li class="{" ".join(li_classes)}">' if li_classes else "<li>")
        self._emitir_lista(no.filhos, estado, saida)
        saida.append("</li>")

    def _emitir_a(self, no: _NoNav, estado: _EstadoNav, saida: list[str]) -> None:
        ativo = no.no_id in estado.links_ativos
        a_classes = ("current", *no.classes) if ativo and "current" not in no.classes else no.classes
        href = "#" if ativo else self._href_relativo(estado.diretorio, no.href)
        classe_attr = f' class="{" ".join(a_classes)}"' if a_classes else ""
        saida.append(f'<a{classe_attr} href="{escape(href, quote=True)}">{no.texto}</a>')

    def _emitir(self, no: _NoNav, estado: _EstadoNav, saida: list[str]) -> None:
        if no.tipo == "raw":
            saida.append(no.texto)
        elif no.tipo == "ul":
            marcar = no.no_id in estado.ancestrais and "current" not in no.classes
            ul_classes = (*no.classes, "current") if marcar else no.classes
            saida.append(f'<ul class="{" ".join(ul_classes)}">' if ul_classes else "<ul>")
            self._emitir_lista(no.filhos, estado, saida)
            saida.append("</ul>")
        elif no.tipo == "li":
            self._emitir_li(no, estado, saida)
        elif no.tipo == "a":
            self._emitir_a(no, estado, saida)
        elif no.tipo == "input":
            marcado = ' checked=""' if no.no_id in estado.ancestrais else ""
            saida.append(f"<input{no.attrs_antes}{marcado}{no.attrs_depois}/>")


_ARVORES_FURO: WeakKeyDictionary[object, _ArvoreNavFuro] = WeakKeyDictionary()
_APP_ATUAL: list[_App | None] = [None]
_HOOK_NAV_FURO = "_compute_navigation_tree"


def _construir_arvore_base(app: _App, get_navigation_tree: Callable[[str], str]) -> _ArvoreNavFuro:
    toctree_mod = importlib.import_module("sphinx.environment.adapters.toctree")
    arvore_bruta = toctree_mod.TocTree(app.env).get_toctree_for(
        "__juscraper_nav_base__",
        app.builder,
        collapse=False,
        titles_only=True,
        maxdepth=-1,
        includehidden=True,
    )
    fragmento = app.builder.render_partial(arvore_bruta)["fragment"] if arvore_bruta is not None else ""
    return _ArvoreNavFuro(get_navigation_tree(fragmento))


def _otimizar_furo_nav(app: _App) -> None:
    """Troca a cópia O(N²) do ``toctree`` do Furo por um modelo único derivado por página."""
    _APP_ATUAL[0] = app
    _trocar_nav_furo()


@cache  # troca uma vez por processo
def _trocar_nav_furo() -> None:
    furo_mod = importlib.import_module("furo")
    orig_compute: Callable[[dict[str, object]], str] = getattr(furo_mod, _HOOK_NAV_FURO)
    get_navigation_tree: Callable[[str], str] = furo_mod.get_navigation_tree

    def _compute_nav_rapido(context: dict[str, object]) -> str:
        if "toctree" not in context:
            return ""
        app_atual = _APP_ATUAL[0]
        pagename = context.get("pagename")
        if app_atual is None or not isinstance(pagename, str):
            return orig_compute(context)
        arvore = _ARVORES_FURO.get(app_atual.builder)
        if arvore is None:
            arvore = _construir_arvore_base(app_atual, get_navigation_tree)
            _ARVORES_FURO[app_atual.builder] = arvore
        return arvore.renderizar(app_atual.builder.get_target_uri(pagename))

    setattr(furo_mod, _HOOK_NAV_FURO, _compute_nav_rapido)


def ativar(app: _App) -> None:
    """Conecta as otimizações de build ao aplicativo Sphinx."""
    _otimizar_module_analyzer()
    if not app.tags.has("sphinx_llm_markdown"):
        _otimizar_sphinx_llm(app)
        _otimizar_radicais()
        _otimizar_furo_nav(app)
