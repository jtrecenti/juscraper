"""Gate das páginas geradas do site: todo raspador registrado tem página, exemplo e referência completa.

O ``docs/_gerar.py`` escreve, a cada build do Sphinx, a página de cada raspador
(``docs/tribunais/<sigla>.md``) e a referência dele (``docs/reference/<sigla>.md``),
a partir da tabela de cobertura (``scripts/tabela_cobertura.py``). O build passa
mesmo quando falta o nome do tribunal, o rótulo de um método no diagrama ou o
exemplo, e a referência sem ``:inherited-members:`` sairia sem o ``cjsg`` herdado
de ``_esaj/`` (a página do TJAC já saiu só com a docstring da classe). A tabela
de cobertura já listou TRF1 e ComunicaCNJ sem exemplo no site.

O exemplo de cada raspador é um notebook em ``docs/notebooks/<sigla>.ipynb`` ou uma
página própria declarada em ``PAGINA_PROPRIA`` de ``docs/_gerar.py``, com o motivo.
"""

import os
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from juscraper import _SCRAPERS
from tests._docs_referencia import EXIGE_SITE
from tests._helpers import classe_da_sigla, gerador_docs
from tests.schemas._filtros_docs import filtros
from tests.schemas._registro import schemas_mapeados

RAIZ = Path(__file__).resolve().parents[1]
DOCS = RAIZ / "docs"
SITE = DOCS / "_build" / "html"
gerar = gerador_docs()


def test_todo_raspador_registrado_tem_pagina():
    assert sorted(r.sigla for r in gerar.raspadores()) == sorted(_SCRAPERS), (
        "a tabela de cobertura (scripts/tabela_cobertura.py) e o registro de raspadores divergem"
    )
    assert sorted(gerar.NOMES) == sorted(_SCRAPERS), "NOMES de docs/_gerar.py tem o nome completo de cada sigla"


def test_todo_metodo_tem_rotulo_e_tipo_no_diagrama():
    sem_rotulo = sorted({m for r in gerar.raspadores() for m in r.metodos} - set(gerar.METODOS))
    assert not sem_rotulo, f"métodos sem rótulo e tipo em METODOS de docs/_gerar.py: {sem_rotulo}"
    assert {tipo for _, tipo in gerar.METODOS.values()} <= set(gerar.TIPOS)


@pytest.mark.parametrize("sigla", sorted(_SCRAPERS))
def test_raspador_registrado_tem_exemplo(sigla):
    if sigla in gerar.PAGINA_PROPRIA:
        pagina = DOCS / f"{gerar.PAGINA_PROPRIA[sigla]}.md"
        assert pagina.is_file(), f"{pagina.relative_to(RAIZ)}, a página de exemplo de {sigla!r}, não existe"
        return
    notebook = DOCS / "notebooks" / f"{sigla}.ipynb"
    assert notebook.is_file(), (
        f"{sigla!r} não tem {notebook.relative_to(RAIZ)}: escreva o notebook, ou declare a página de exemplo, "
        "com o motivo, em PAGINA_PROPRIA de docs/_gerar.py"
    )


def test_pagina_propria_e_de_raspador_registrado_e_sem_notebook():
    assert set(gerar.PAGINA_PROPRIA) <= set(_SCRAPERS), "PAGINA_PROPRIA tem raspador que saiu de _SCRAPERS"
    com_notebook = sorted(s for s in gerar.PAGINA_PROPRIA if (DOCS / "notebooks" / f"{s}.ipynb").is_file())
    assert not com_notebook, f"{com_notebook} já têm notebook: tire de PAGINA_PROPRIA"


def test_todo_notebook_e_de_um_raspador_registrado():
    # O notebook entra no site pela página do raspador; o de sigla fora do registro ficaria órfão.
    orfaos = sorted(n.stem for n in (DOCS / "notebooks").glob("*.ipynb") if n.stem not in _SCRAPERS)
    assert not orfaos, f"notebooks sem raspador registrado: {orfaos}"


def test_referencia_traz_os_metodos_herdados():
    for raspador in gerar.raspadores():
        pagina = gerar.pagina_referencia(raspador, set())
        assert f".. autoclass:: {raspador.caminho}" in pagina
        assert "   :inherited-members:" in pagina, raspador.sigla


le_o_site = pytest.mark.skipif(
    os.environ.get(EXIGE_SITE) != "1",
    reason=f"lê o site gerado (sphinx-build -b html docs docs/_build/html); {EXIGE_SITE}=1 para rodar",
)


@le_o_site
def test_schemas_publicados_com_todos_os_campos_e_so_eles():
    """Cada schema sai na referência com os campos próprios e os herdados, e o tipo como está no código.

    Sem os ajustes do ``docs/_gerar.py`` e do ``docs/conf.py``, o herdado só sai conforme a ordem das páginas.
    """
    esperados: dict[str, dict[str, list[str]]] = {}
    for par in schemas_mapeados():
        esperados.setdefault(par.sigla, {})[par.schema.__name__] = sorted(par.schema.model_fields)
    for sigla, schemas in esperados.items():
        pagina = BeautifulSoup((SITE / "reference" / f"{sigla}.html").read_text(encoding="utf-8"), "html.parser")
        publicados = {}
        for schema in pagina.select("dl.pydantic_model"):
            membros = schema.select("dd > dl.py > dt")
            publicados[schema.select("dt > .descname")[0].get_text()] = sorted(
                membro.select(".descname")[0].get_text() for membro in membros
            )
            resolvidos = [membro.get_text() for membro in membros if "_ValidadorComum(" in membro.get_text()]
            assert not resolvidos, f"{sigla}: tipo com o validador interno, e não o nome do código: {resolvidos}"
        assert publicados == schemas, sigla


@le_o_site
def test_restricoes_publicadas_sao_os_limites_do_campo():
    """A lista "Constraints" traz os limites de cada campo, e nada dos validadores internos (``func``, ``recusa``)."""
    limites = ("ge", "gt", "le", "lt", "multiple_of", "min_length", "max_length")
    esperadas: dict[str, dict[tuple[str, str], list[str]]] = {}
    for par in schemas_mapeados():
        da_sigla = esperadas.setdefault(par.sigla, {})
        for nome, campo in par.schema.model_fields.items():
            pares = [(k, getattr(m, k, None)) for m in campo.metadata for k in limites]
            if restricoes := sorted(f"{k} = {valor}" for k, valor in pares if valor is not None):
                da_sigla[par.schema.__name__, nome] = restricoes
    assert any(esperadas.values()), "nenhum schema com limite: o teste não confere nada"
    for sigla, da_sigla in esperadas.items():
        pagina = BeautifulSoup((SITE / "reference" / f"{sigla}.html").read_text(encoding="utf-8"), "html.parser")
        publicadas = {}
        for entrada in pagina.select("dl.pydantic_field"):
            if itens := entrada.select('dl.field-list > dt:-soup-contains("Constraints") + dd li'):
                _, schema, nome = str(entrada.select("dt")[0]["id"]).rsplit(".", 2)
                publicadas[schema, nome] = sorted(item.get_text().strip() for item in itens)
        assert publicadas == da_sigla, sigla


@le_o_site
def test_site_sem_endereco_de_memoria():
    """O endereço de um objeto do Python (``<function f at 0x72e4f67711c0>``) muda a cada build e não diz nada."""
    assert (SITE / "searchindex.js").is_file(), f"site não gerado em {SITE}"
    endereco = re.compile(rb".{0,60}0x[0-9a-f]{6,}")
    achados = {
        str(arquivo.relative_to(SITE)): trecho.group().decode("utf-8", "replace")
        for arquivo in sorted(SITE.rglob("*"))
        if arquivo.is_file() and (trecho := endereco.search(arquivo.read_bytes()))
    }
    assert not achados, f"endereço de memória no site (o primeiro de cada arquivo): {achados}"


@le_o_site
def test_filtros_publicados():
    """Cada seção da página de filtros traz os campos do schema, e cada remissão leva a uma seção que existe."""
    pagina = BeautifulSoup((SITE / "filtros.html").read_text(encoding="utf-8"), "html.parser")
    for secao in filtros.secoes():
        # Cada item começa pelos nomes (um, ou o par ``*_inicio``, ``*_fim``), antes do tipo entre parênteses.
        itens = [item.get_text().split(" (", 1)[0] for item in pagina.select(f"section#{secao.ancora.lower()} li")]
        assert [nome for item in itens for nome in re.findall(r"\w+", item)] == secao.campos(), secao.ancora
    for raspador in gerar.raspadores():
        classe = classe_da_sigla(raspador.sigla)
        remissoes = [
            (nome, ancora)
            for nome in dir(classe)
            for ancora in filtros.ancoras_citadas(getattr(getattr(classe, nome), "__doc__", None) or "")
        ]
        if not remissoes:
            continue
        html = SITE / "reference" / f"{raspador.sigla}.html"
        assert html.is_file(), f"{raspador.caminho} remete à página de filtros, mas {html.name} não foi gerada"
        referencia = BeautifulSoup(html.read_text(encoding="utf-8"), "html.parser")
        for nome, ancora in remissoes:
            assert filtros.secao_do_schema(ancora), f"{raspador.caminho}.{nome} remete a #{ancora}, que não existe"
            metodo = referencia.find(id=f"{raspador.caminho}.{nome}")
            assert metodo is not None, f"{raspador.caminho}.{nome} sem entrada na referência"
            corpo = metodo.find_parent("dl")
            assert corpo is not None, f"{raspador.caminho}.{nome} fora de uma entrada <dl> da referência"
            assert corpo.find("a", href=f"../filtros.html#{ancora.lower()}"), (
                f"{raspador.caminho}.{nome} sem link para #{ancora.lower()}"
            )
