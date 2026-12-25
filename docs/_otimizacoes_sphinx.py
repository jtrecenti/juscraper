"""Otimizações de build do Sphinx aplicadas em ``docs/conf.py`` sem alterar o HTML nem o ``llms.txt`` gerado."""

from __future__ import annotations

import importlib
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Protocol
from weakref import WeakKeyDictionary

#: Prefixo lido para extrair o primeiro parágrafo de cada ``.html.md`` (com fallback para o arquivo todo).
_PREFIXO_DESCRICAO = 1_536
_ANCORA_VAZIA = re.compile(r"^<a\b[^>]*>\s*</a>$", re.IGNORECASE)
_META_DESCRICOES = "_juscraper_meta_descricoes"
_DOCS_ALTERADOS = "_juscraper_docs_alterados"


class _Tags(Protocol):
    def has(self, tag: str) -> bool: ...


class _Env(Protocol):
    docname: str


class _App(Protocol):
    env: _Env
    tags: _Tags
    config: object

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
_LLM_OTIMIZADO = False


def _otimizar_sphinx_llm(app: _App) -> None:
    """Acelera o ``sphinx_llm``: cacheia descrições, evita reparse do arquivo inteiro e pula build sem mudança."""
    global _LLM_OTIMIZADO  # noqa: PLW0603 - guarda idempotente do patch da extensão
    llm_txt = importlib.import_module("sphinx_llm.txt")
    extract_mod = importlib.import_module("sphinx_llm.extract_prose")
    extract_prose: _ExtratorProsa = extract_mod.extract_prose
    markdown_lines_to_plain_text: Callable[[list[str]], list[str]] = extract_mod.markdown_lines_to_plain_text
    gerador_cls = llm_txt.MarkdownGenerator

    setattr(app, _DOCS_ALTERADOS, True)
    app.connect("env-get-outdated", _marcar_alterados)
    app.connect("doctree-read", _registrar_meta_descricao)
    app.connect("env-merge-info", _mesclar_meta_descricoes)

    if _LLM_OTIMIZADO:
        return
    _LLM_OTIMIZADO = True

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


def ativar(app: _App) -> None:
    """Conecta as otimizações de build ao aplicativo Sphinx."""
    if not app.tags.has("sphinx_llm_markdown"):
        _otimizar_sphinx_llm(app)
