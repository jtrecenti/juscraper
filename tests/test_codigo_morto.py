"""Nome e módulo de ``src/juscraper`` têm uso no próprio pacote.

Nome definido no nível de módulo (função, classe ou constante, pública ou
privada, menos os dunder como ``__getattr__``) que nenhum código do pacote
referencia é código morto, e módulo (fora os ``__init__.py``) que nenhum outro
importa também: é como um shim de reexportação sobrevive sem chamador.

Uso de um nome é qualquer nome (``ast.Name``) ou atributo (``ast.Attribute``)
lido em ``src/juscraper``, e não o alvo de uma atribuição (``LIMITE = 1`` define,
não usa); o ``a`` de ``from x import a as b`` (o código usa só ``b``) e a classe
de ``"juscraper.x.y:Classe"``, como no registro ``_SCRAPERS`` de
``juscraper/__init__.py``, também contam. Uso de um módulo é o import absoluto
ou relativo, ``import_module("juscraper.x.y")`` ou a string
``"juscraper.x.y:Classe"``; o nome de logger (``getLogger("juscraper.x.y")``) não
conta. Import e reexportação de um nome não contam sozinhos, e uso só em testes
ou citação na documentação também não.

Limite conhecido: o teste confere a presença do nome, não de quem o chama. Um
nome homônimo em outro módulo (o atributo ``x.nome`` de outra classe) conta
como uso, e a função recursiva que só chama a si mesma também; os métodos das
classes e os nomes definidos dentro de ``if`` ou ``try`` de módulo ficam de
fora. Os modelos dos ``schemas.py`` e de ``schemas/`` ficam de fora dos nomes:
entram no registro de testes sem que o código os referencie. O nome que fica
sem uso de propósito entra em ``EXCECOES``, com o motivo.
"""

import ast
import re

import juscraper
from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nome_de, nomes_do_modulo, nos_da_arvore

# ``"juscraper.x.y:Classe"``: o módulo e a classe que se carrega dele sob demanda.
_CLASSE_EM_STRING = re.compile(r"(juscraper(?:\.\w+)+):(\w+)")

# ``"<rel>: <nome>"`` sem uso no pacote de propósito -> motivo. A exceção que deixa de valer também reprova.
EXCECOES = {
    "core/failures.py: MOTIVOS_FALHA": (
        "a lista dos valores de motivo_falha para quem usa a biblioteca; "
        "tests/test_docs_motivos_falha.py a confere com a tabela da documentação"
    ),
}


def _modulo_de(rel: str) -> str:
    """``courts/tjsp/client.py`` dá ``juscraper.courts.tjsp.client``; ``x/__init__.py``, ``juscraper.x``."""
    return ".".join(["juscraper", *(parte for parte in rel.removesuffix(".py").split("/") if parte != "__init__")])


def _base_do_import(rel: str, no: ast.ImportFrom) -> str:
    """O módulo de ``from <base> import ...``, com o import relativo resolvido a partir de ``rel``."""
    if not no.level:
        return no.module or ""
    pacote = ["juscraper", *rel.split("/")[:-1]]  # o pacote de ``x/mod.py`` e de ``x/__init__.py`` é ``x``
    return ".".join([*pacote[: len(pacote) - no.level + 1], *([no.module] if no.module else [])])


def usos_no_pacote(arvores: dict[str, ast.Module]) -> tuple[set[str], set[str]]:
    """``(nomes, modulos)`` referenciados em ``arvores``, pelas regras do docstring do módulo.

    Em ``from x import a``, contam como módulo tanto ``x`` quanto ``x.a`` (``a`` pode ser submódulo).
    """
    nomes: set[str] = set()
    modulos: set[str] = set()
    for rel, arvore in arvores.items():
        for no in nos_da_arvore(arvore):
            if isinstance(getattr(no, "ctx", None), ast.Store):
                continue
            if nome := nome_de(no):
                nomes.add(nome)
            elif isinstance(no, ast.Import):
                modulos.update(alias.name for alias in no.names)
            elif isinstance(no, ast.ImportFrom):
                base = _base_do_import(rel, no)
                modulos.add(base)
                modulos.update(f"{base}.{alias.name}" for alias in no.names)
                nomes.update(alias.name for alias in no.names if alias.asname not in (None, alias.name))
            elif (
                isinstance(no, ast.Constant)
                and isinstance(no.value, str)
                and (classe := _CLASSE_EM_STRING.fullmatch(no.value))
            ):
                modulos.add(classe[1])
                nomes.add(classe[2])
            elif isinstance(no, ast.Call) and nome_chamado(no) == "import_module":
                literais = (arg.value for arg in no.args[:1] if isinstance(arg, ast.Constant))
                modulos.update(valor for valor in literais if isinstance(valor, str))
    return nomes, modulos


def nomes_sem_uso(arvores: dict[str, ast.Module]) -> list[str]:
    """``"<rel>: <nome>"`` de cada nome de módulo, fora os dunder, sem uso em ``arvores``."""
    usados, _ = usos_no_pacote(arvores)
    return sorted(
        f"{rel}: {nome}"
        for rel, arvore in arvores.items()
        if not (rel.startswith("schemas/") or rel.endswith("schemas.py"))  # modelos que só o registro de testes usa
        for nome in nomes_do_modulo(arvore) - usados
        if not (nome.startswith("__") and nome.endswith("__"))
    )


def modulos_sem_import(arvores: dict[str, ast.Module]) -> list[str]:
    """Cada módulo de ``arvores``, fora os ``__init__.py``, que nenhum outro importa nem cita em string."""
    _, importados = usos_no_pacote(arvores)
    return sorted(
        rel for rel in arvores if not rel.endswith("__init__.py") and _modulo_de(rel) not in importados
    )


def test_nome_de_modulo_tem_uso_no_pacote():
    # A fachada (``juscraper.__all__``: ``jus.scraper``, ``jus.cjsg``...) é para quem usa a biblioteca.
    fachada = {f"__init__.py: {nome}" for nome in juscraper.__all__}
    mortos = set(nomes_sem_uso(arvores_do_pacote())) - fachada
    assert not mortos - EXCECOES.keys(), (
        "Nome sem uso em src/juscraper: remova-o. Se for API pública, registre a remoção no CHANGELOG.md "
        f"e no guia de migração de docs/api-conventions.md: {sorted(mortos - EXCECOES.keys())}"
    )
    assert not EXCECOES.keys() - mortos, f"Exceção que não vale mais; tire-a de EXCECOES: {EXCECOES.keys() - mortos}"


def test_modulo_e_importado_no_pacote():
    orfaos = modulos_sem_import(arvores_do_pacote())
    assert not orfaos, (
        "Módulo que nenhum outro de src/juscraper importa (um shim de reexportação, por exemplo): remova-o. "
        "Se for API pública, registre a remoção no CHANGELOG.md, no guia de migração de "
        f"docs/api-conventions.md e em tests/test_caminhos_removidos.py: {orfaos}"
    )


def test_gate_pega_nome_e_modulo_sem_uso():
    """Prova do vermelho: o gate acusa cada caso, e cada forma de uso o absolve."""
    ficticias = {
        "__init__.py": ast.parse(
            '_SCRAPERS = {"tjsp": "juscraper.courts.tjsp.client:TJSPScraper"}\n'
            "def __getattr__(nome):\n    return _SCRAPERS[nome]\n"
        ),
        "courts/tjsp/__init__.py": ast.parse(""),
        "courts/tjsp/client.py": ast.parse(
            "from .parse import ler as ler_pagina\n"
            "from juscraper.courts.tjsp import download\n"
            "from .schemas import InputCJSGTJSP\n"
            "class TJSPScraper:\n    def cjsg(self):\n        return ler_pagina(download.baixar())\n"
        ),
        "courts/tjsp/parse.py": ast.parse("def ler(html):\n    return html\ndef _morta():\n    pass\n"),
        "courts/tjsp/download.py": ast.parse("def baixar():\n    return ''\nLIMITE = 1\n"),
        "courts/tjsp/schemas.py": ast.parse("class InputCJSGTJSP:\n    pass\n"),
        "courts/tjsp/shim.py": ast.parse(
            'import logging\nfrom .parse import ler\nlogging.getLogger("juscraper.courts.tjsp.shim").debug(ler)\n'
        ),
        "courts/tjpa/__init__.py": ast.parse(
            "import importlib\n"
            'def __getattr__(nome):\n    return importlib.import_module("juscraper.courts.tjpa.client")\n'
        ),
        "courts/tjpa/client.py": ast.parse(""),
    }

    assert nomes_sem_uso(ficticias) == ["courts/tjsp/download.py: LIMITE", "courts/tjsp/parse.py: _morta"]
    assert modulos_sem_import(ficticias) == ["courts/tjsp/shim.py"]
