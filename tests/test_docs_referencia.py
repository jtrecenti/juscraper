"""Gate da referência do quartodoc: todo raspador registrado tem página, com os métodos que oferece.

A referência só publica as classes listadas em ``quartodoc.sections`` de
``docs/_quarto.yml``, e, sem ``include_inherited: true`` (nas ``options`` da
seção, como as seções de raspadores declaram, ou na entrada), só os métodos
definidos na própria classe. O ``quartodoc build`` passa nos dois casos: a
página do TJAC saía só com a docstring da classe, sem o ``cjsg`` herdado de
``_esaj/``, e TRF1, STF e Comunica CNJ não tinham página. A regra está no
CONTRIBUTING, item 16 de "Adding a new tribunal".

O mesmo vale para os exemplos: todo raspador registrado tem um notebook em
``docs/notebooks/<sigla>.ipynb``, listado na seção "Examples" da barra lateral
(em "Courts" ou "Aggregators", conforme o pacote), ou uma página própria
declarada em ``PAGINA_PROPRIA``. A tabela de cobertura listava TRF1 e
ComunicaCNJ, e o site não tinha exemplo de nenhum dos dois.
"""


from pathlib import Path

import pytest
import yaml

from juscraper import _SCRAPERS
from tests._helpers import classe_da_sigla, classes_publicadas

DOCS = Path(__file__).resolve().parents[1] / "docs"

# Raspador cujo exemplo é uma página do site, e não um notebook: sigla -> página, com o motivo.
PAGINA_PROPRIA = {
    # A página mostra a coleta com retomada, longa demais para um notebook: o código vai com `eval: false`.
    "stf": "stf.qmd",
}
# Raspador registrado sem exemplo nenhum: sigla -> motivo. Vazio: todos têm.
SEM_EXEMPLO: dict[str, str] = {}
SECAO_DO_PACOTE = {"juscraper.courts": "Courts", "juscraper.aggregators": "Aggregators"}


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


def _itens_da_barra_lateral(itens: list, secoes: tuple[str, ...] = ()) -> dict[str, tuple[str, ...]]:
    """``href`` de cada item da barra lateral -> títulos das seções em que ele está."""
    achados: dict[str, tuple[str, ...]] = {}
    for item in itens:
        if isinstance(item, str):
            achados[item] = secoes
        elif "contents" in item:
            achados |= _itens_da_barra_lateral(item["contents"], (*secoes, item.get("section", "")))
        else:
            achados[item["href"]] = secoes
    return achados


BARRA_LATERAL = _itens_da_barra_lateral(
    yaml.safe_load((DOCS / "_quarto.yml").read_text(encoding="utf-8"))["website"]["sidebar"][0]["contents"]
)


@pytest.mark.parametrize("sigla", sorted(set(_SCRAPERS) - set(SEM_EXEMPLO)))
def test_raspador_registrado_tem_exemplo_na_barra_lateral(sigla):
    if sigla in PAGINA_PROPRIA:
        pagina = PAGINA_PROPRIA[sigla]
        assert (DOCS / pagina).is_file(), f"docs/{pagina}, a página de exemplo de {sigla!r}, não existe"
        assert pagina in BARRA_LATERAL, f"docs/{pagina} não está na barra lateral de docs/_quarto.yml"
        return
    notebook = f"notebooks/{sigla}.ipynb"
    assert (DOCS / notebook).is_file(), (
        f"{sigla!r} não tem docs/{notebook}: escreva o notebook, ou declare a exceção, com o motivo, "
        "em PAGINA_PROPRIA ou SEM_EXEMPLO de tests/test_docs_referencia.py"
    )
    pacote = next(p for p in SECAO_DO_PACOTE if classe_da_sigla(sigla).__module__.startswith(p + "."))
    esperado = ("Examples", SECAO_DO_PACOTE[pacote])
    assert BARRA_LATERAL.get(notebook) == esperado, (
        f"docs/{notebook} precisa estar na barra lateral de docs/_quarto.yml, em {' > '.join(esperado)}"
    )


def test_excecoes_de_exemplo_sao_de_raspador_registrado_e_sem_notebook():
    excecoes = set(PAGINA_PROPRIA) | set(SEM_EXEMPLO)
    assert excecoes <= set(_SCRAPERS), f"exceção de raspador que saiu de _SCRAPERS: {sorted(excecoes - set(_SCRAPERS))}"
    com_notebook = sorted(s for s in excecoes if (DOCS / "notebooks" / f"{s}.ipynb").is_file())
    assert not com_notebook, f"{com_notebook} já têm notebook: tire a exceção"


def test_todo_notebook_esta_na_barra_lateral():
    fora = sorted(
        caminho.name
        for caminho in (DOCS / "notebooks").glob("*.ipynb")
        if f"notebooks/{caminho.name}" not in BARRA_LATERAL
    )
    assert not fora, f"notebooks fora da barra lateral de docs/_quarto.yml: {fora}"
