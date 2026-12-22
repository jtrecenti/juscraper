"""Gate da referência do quartodoc: todo raspador registrado tem página, com os métodos que oferece.

A referência só publica as classes listadas em ``quartodoc.sections`` de
``docs/_quarto.yml``, e, sem ``include_inherited: true`` (nas ``options`` da
seção, como as seções de raspadores declaram, ou na entrada), só os métodos
definidos na própria classe. O ``quartodoc build`` passa nos dois casos: a
página do TJAC saía só com a docstring da classe, sem o ``cjsg`` herdado de
``_esaj/``, e TRF1, STF e Comunica CNJ não tinham página. A regra está no
``docs/_dev/novo-raspador.md``, item 16 de "Raspador novo".

O mesmo vale para os exemplos: todo raspador registrado tem um notebook em
``docs/notebooks/<sigla>.ipynb``, listado na seção "Exemplos" da barra lateral
(em "Tribunais" ou "Agregadores", conforme o pacote), ou uma página própria
declarada em ``PAGINA_PROPRIA``, com o motivo, que basta estar na barra
lateral (o STF fica no topo, com as outras páginas do site). Tribunal e
agregador se separam como na tabela de cobertura (``scripts/tabela_cobertura.py``). A tabela de cobertura listava TRF1 e
ComunicaCNJ, e o site não tinha exemplo de nenhum dos dois.
"""


import os
import re
from functools import cache
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from juscraper import _SCRAPERS
from tests._helpers import classe_da_sigla, classes_publicadas, config_quarto
from tests._tooling import carregar_script
from tests.schemas.test_docstring_parity import filtros
from tests.test_docs_papeis_sphinx import EXIGE_QUARTO

RAIZ = Path(__file__).resolve().parents[1]
DOCS = RAIZ / "docs"
tabela_cobertura = carregar_script("tabela_cobertura", RAIZ / "scripts" / "tabela_cobertura.py")

# Raspador cujo exemplo é uma página do site, e não um notebook: sigla -> página, com o motivo.
PAGINA_PROPRIA = {
    # A página mostra a coleta com retomada, longa demais para um notebook: o código vai com `eval: false`.
    "stf": "stf.qmd",
}
# Seção dos exemplos na barra lateral e, dentro dela, a subseção de cada grupo da tabela de cobertura.
SECAO_EXEMPLOS = "Exemplos"
SECAO_DO_GRUPO = {"tribunais": "Tribunais", "agregadores": "Agregadores"}


def metodos_herdados(classe: type) -> list[str]:
    """Métodos públicos que a classe herda de outra classe do pacote, inclusive de ``juscraper.core``.

    Atributo de classe que é ele próprio uma classe, como o schema em
    ``INPUT_CJSG``, não conta como método.
    """
    herdados = []
    for nome in dir(classe):
        if nome.startswith("_") or nome in vars(classe):
            continue
        atributo = getattr(classe, nome)
        if isinstance(atributo, type) or not callable(atributo):
            continue
        dono = next(base for base in classe.__mro__ if nome in vars(base))
        if dono.__module__.startswith("juscraper."):
            herdados.append(nome)
    return sorted(herdados)


PUBLICADAS = classes_publicadas()


@pytest.mark.parametrize("sigla", sorted(_SCRAPERS))
def test_raspador_registrado_tem_pagina_com_os_metodos(sigla):
    classe = classe_da_sigla(sigla)
    caminho = f"{classe.__module__}.{classe.__qualname__}"
    assert classe in PUBLICADAS, (
        f"{caminho} (sigla {sigla!r}) não está em quartodoc.sections de docs/_quarto.yml; "
        "a referência não tem página para ele."
    )
    herdados = metodos_herdados(classe)
    assert not herdados or PUBLICADAS[classe], (
        f"{caminho} herda {herdados}, que a página omite: a seção (ou a entrada) precisa de "
        "`include_inherited: true` em docs/_quarto.yml."
    )


def test_metodos_herdados_ignora_os_da_propria_classe():
    class Base:
        INPUT_CJSG = dict

        def cjsg(self):
            """Busca."""

    Base.__module__ = "juscraper.courts._familia.base"

    class Raspador(Base):
        def cpopg(self):
            """Consulta."""

    assert metodos_herdados(Raspador) == ["cjsg"]


@cache
def barra_lateral() -> dict[str, tuple[str, ...]]:
    """``href`` de cada item da barra lateral de ``docs/_quarto.yml`` -> títulos das seções em que ele está."""

    def itens(conteudo: list, secoes: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
        achados: dict[str, tuple[str, ...]] = {}
        for item in conteudo:
            if isinstance(item, str):
                achados[item] = secoes
            elif "contents" in item:
                achados |= itens(item["contents"], (*secoes, item.get("section", "")))
            elif alvo := item.get("href") or item.get("file"):  # `file` é sinônimo de `href` no Quarto
                achados[alvo] = secoes
        return achados

    return itens(config_quarto()["website"]["sidebar"][0]["contents"], ())


@cache
def secao_de_exemplo() -> dict[str, str]:
    """Sigla -> subseção de ``SECAO_EXEMPLOS`` em que o notebook dela fica, pelo grupo da tabela de cobertura."""
    return {sigla: SECAO_DO_GRUPO[grupo] for grupo, siglas in tabela_cobertura.cobertura().items() for sigla in siglas}


@pytest.mark.parametrize("sigla", sorted(_SCRAPERS))
def test_raspador_registrado_tem_exemplo_na_barra_lateral(sigla):
    if sigla in PAGINA_PROPRIA:
        pagina = PAGINA_PROPRIA[sigla]
        assert (DOCS / pagina).is_file(), f"docs/{pagina}, a página de exemplo de {sigla!r}, não existe"
        assert pagina in barra_lateral(), f"docs/{pagina} não está na barra lateral de docs/_quarto.yml"
        return
    notebook = f"notebooks/{sigla}.ipynb"
    assert (DOCS / notebook).is_file(), (
        f"{sigla!r} não tem docs/{notebook}: escreva o notebook, ou declare a página de exemplo, com o motivo, "
        "em PAGINA_PROPRIA de tests/test_docs_referencia.py"
    )
    esperado = (SECAO_EXEMPLOS, secao_de_exemplo()[sigla])
    assert barra_lateral().get(notebook) == esperado, (
        f"docs/{notebook} precisa estar na barra lateral de docs/_quarto.yml, em {' > '.join(esperado)}"
    )


def test_pagina_propria_e_de_raspador_registrado_e_sem_notebook():
    assert set(PAGINA_PROPRIA) <= set(_SCRAPERS), "PAGINA_PROPRIA tem raspador que saiu de _SCRAPERS"
    com_notebook = sorted(s for s in PAGINA_PROPRIA if (DOCS / "notebooks" / f"{s}.ipynb").is_file())
    assert not com_notebook, f"{com_notebook} já têm notebook: tire de PAGINA_PROPRIA"


def test_todo_notebook_esta_na_barra_lateral():
    fora = sorted(
        caminho.name
        for caminho in (DOCS / "notebooks").glob("*.ipynb")
        if f"notebooks/{caminho.name}" not in barra_lateral()
    )
    assert not fora, f"notebooks fora da barra lateral de docs/_quarto.yml: {fora}"


@pytest.mark.skipif(os.environ.get(EXIGE_QUARTO) != "1", reason="o CI do Quarto gera o HTML antes deste teste")
def test_filtros_publicados():
    """Cada seção da página de filtros traz os campos do schema, e cada remissão leva a uma seção que existe."""
    site = DOCS / "_site"
    pagina = BeautifulSoup((site / "filtros.html").read_text(encoding="utf-8"), "html.parser")
    for secao in filtros.secoes():
        # Cada item começa pelos nomes (um, ou o par ``*_inicio``, ``*_fim``), antes do tipo entre parênteses.
        itens = [item.get_text().split(" (", 1)[0] for item in pagina.select(f"section#{secao.ancora} li")]
        assert [nome for item in itens for nome in re.findall(r"\w+", item)] == secao.campos(), secao.ancora
    for sigla in sorted(_SCRAPERS):
        classe = classe_da_sigla(sigla)
        caminho = f"{classe.__module__}.{classe.__qualname__}"
        remissoes = [
            (nome, ancora)
            for nome in dir(classe)
            for ancora in filtros.ancoras_citadas(getattr(getattr(classe, nome), "__doc__", None) or "")
        ]
        if not remissoes:
            continue
        html = site / "reference" / f"{caminho.removeprefix('juscraper.')}.html"
        assert html.is_file(), f"{caminho} remete à página de filtros, mas {html.name} não foi gerada"
        referencia = BeautifulSoup(html.read_text(encoding="utf-8"), "html.parser")
        for nome, ancora in remissoes:
            assert filtros.secao_do_schema(ancora), f"{caminho}.{nome} remete a #{ancora}, que a página não tem"
            metodo = referencia.find(id=f"{caminho}.{nome}")
            assert metodo is not None, f"{caminho}.{nome} sem seção na referência"
            assert metodo.find("a", href=f"../filtros.html#{ancora}"), f"{caminho}.{nome} sem link para #{ancora}"
