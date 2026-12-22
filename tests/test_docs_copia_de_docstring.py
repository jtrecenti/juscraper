"""Gate da docstring copiada entre a classe da família e a do tribunal.

``TJSPScraper.cpopg`` e ``cpopg_download`` sobrescrevem os de ``EsajCpopgScraper`` só para receber o
parâmetro público ``method``, e a referência do TJSP precisa da docstring inteira (a página da família
não está na referência, então uma remissão deixaria o leitor sem a descrição dos parâmetros e do
retorno). Copiar é a saída; o que este gate impede é a cópia divergir sem ninguém ver: quando a família
muda uma entrada de ``Args:``, o retorno ou a descrição, o teste reprova até a cópia acompanhar.

Toda sobrescrita de método publicado cuja docstring seja quase a da base (``LIMIAR`` de semelhança, linha
a linha) precisa estar em ``COPIAS``, com o que ela acrescenta. Cópia nova, ou entrada que deixou de ser
cópia, reprova.
"""

import difflib
import inspect
import logging

import griffe
import pytest

from tests._api_publicada import pacote
from tests._helpers import classes_publicadas, modulos

#: Semelhança, de 0 a 1, a partir da qual a docstring da sobrescrita conta como cópia da base. Hoje as cópias
#: reais passam de 0,9 e a sobrescrita mais parecida que não é cópia (``cjsg_download`` do TJSP) fica em 0,62.
LIMIAR = 0.8
#: Linhas mínimas, para a docstring de uma linha igual à da base não contar como cópia.
LINHAS_MINIMAS = 10


class Acrescimo:
    """O que a cópia tem a mais ou diferente da base, e que o gate deixa de comparar."""

    def __init__(self, *, parametros: tuple[str, ...], excecoes: tuple[str, ...]) -> None:
        self.parametros = set(parametros)
        self.excecoes = set(excecoes)


#: ``(classe, método)`` da cópia -> o que ela acrescenta à docstring da base. O ``Examples:`` nunca é comparado:
#: cada tribunal escreve o dele.
COPIAS = {
    ("TJSPScraper", "cpopg"): Acrescimo(parametros=("method",), excecoes=("pydantic.ValidationError",)),
    ("TJSPScraper", "cpopg_download"): Acrescimo(parametros=("method",), excecoes=("pydantic.ValidationError",)),
}


def _par_de_copias() -> dict[tuple[str, str], tuple[type, type]]:
    """Sobrescritas publicadas quase iguais à docstring que sobrescrevem -> ``(classe, base)``."""
    list(modulos())  # importa o pacote inteiro, para a MRO ver todas as bases
    achadas = {}
    for classe in classes_publicadas():
        for nome, membro in vars(classe).items():
            doc = inspect.getdoc(membro) if callable(membro) and not nome.startswith("_") else None
            if not doc or doc.count("\n") + 1 < LINHAS_MINIMAS:
                continue
            base = next((b for b in classe.__mro__[1:] if nome in vars(b) and inspect.getdoc(vars(b)[nome])), None)
            if base is None:
                continue
            semelhanca = difflib.SequenceMatcher(
                None, doc.splitlines(), (inspect.getdoc(vars(base)[nome]) or "").splitlines()
            ).ratio()
            if semelhanca >= LIMIAR:
                achadas[(classe.__name__, nome)] = (classe, base)
    return achadas


def _secoes(classe: type, nome: str) -> list[griffe.DocstringSection]:
    doc = inspect.getdoc(vars(classe)[nome]) or ""
    registro = logging.getLogger("griffe")
    nivel = registro.level
    registro.setLevel(logging.ERROR)  # o ``**kwargs`` sem anotação gera um aviso a cada leitura
    try:
        return griffe.Docstring(doc, parent=pacote()).parse("google")
    finally:
        registro.setLevel(nivel)


def _conteudo(classe: type, nome: str, acrescimo: Acrescimo) -> dict[str, object]:
    """O que a referência publica da docstring, menos o ``Examples:`` e o que a cópia acrescenta."""
    conteudo: dict[str, object] = {"texto": [], "Args": {}, "Returns": [], "Raises": {}}
    for secao in _secoes(classe, nome):
        if secao.kind == griffe.DocstringSectionKind.text:
            conteudo["texto"].append(secao.value)  # type: ignore[attr-defined]
        elif secao.kind == griffe.DocstringSectionKind.parameters:
            conteudo["Args"] = {
                p.name: p.description for p in secao.value if p.name not in acrescimo.parametros
            }
        elif secao.kind == griffe.DocstringSectionKind.returns:
            conteudo["Returns"] = [r.description for r in secao.value]
        elif secao.kind == griffe.DocstringSectionKind.raises:
            conteudo["Raises"] = {
                str(e.annotation): e.description for e in secao.value if str(e.annotation) not in acrescimo.excecoes
            }
    return conteudo


def test_cada_copia_de_docstring_esta_registrada():
    achadas = _par_de_copias()
    assert achadas.keys() == COPIAS.keys(), (
        "Sobrescrita publicada com a docstring quase igual à da base (semelhança ≥ "
        f"{LIMIAR}): a cópia entra em COPIAS, com o que acrescenta, ou perde a docstring repetida. "
        f"Achadas: {sorted(achadas)}; registradas: {sorted(COPIAS)}."
    )


@pytest.mark.parametrize(("classe_nome", "metodo"), sorted(COPIAS), ids=str)
def test_copia_acompanha_a_docstring_da_base(classe_nome, metodo):
    classe, base = _par_de_copias()[(classe_nome, metodo)]
    acrescimo = COPIAS[(classe_nome, metodo)]
    copia, original = _conteudo(classe, metodo, acrescimo), _conteudo(base, metodo, acrescimo)
    divergencias = []
    for secao, valor in copia.items():
        if isinstance(valor, dict):  # Args e Raises: uma entrada por nome
            entradas = valor.keys() | original[secao].keys()  # type: ignore[attr-defined]
            divergencias += [
                f"{secao}.{entrada}: {valor.get(entrada)!r} != {original[secao].get(entrada)!r}"  # type: ignore[attr-defined]
                for entrada in sorted(entradas)
                if valor.get(entrada) != original[secao].get(entrada)  # type: ignore[attr-defined]
            ]
        elif valor != original[secao]:
            divergencias.append(f"{secao}: {valor!r} != {original[secao]!r}")
    assert not divergencias, (
        f"A docstring de {classe_nome}.{metodo} copia a de {base.__name__}.{metodo} e divergiu dela. "
        "Atualize a cópia (ou, se a diferença é nova e própria do tribunal, registre-a em COPIAS):\n"
        + "\n".join(divergencias)
    )
