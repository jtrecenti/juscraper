"""Gate da docstring copiada entre a classe da família e a do tribunal.

Uma sobrescrita de método publicado com a docstring quase igual à da base (``LIMIAR`` de semelhança,
linha a linha) é uma cópia que diverge sem ninguém ver quando a família muda uma entrada de ``Args:``, o
retorno ou a descrição. A última, o ``cpopg`` do TJSP, que só acrescentava ``method``, saiu com o
parâmetro: hoje o tribunal herda o método da família, com a docstring dela. O gate que comparava a cópia
com a base, entrada por entrada, está no histórico deste arquivo, para quando uma cópia voltar a ser
necessária.
"""

import difflib
import inspect

from tests._helpers import classes_publicadas, modulos

#: Semelhança, de 0 a 1, a partir da qual a docstring da sobrescrita conta como cópia da base. As cópias que
#: houve passavam de 0,9, e a sobrescrita mais parecida que não é cópia (``cjsg_download`` do TJSP) fica em 0,62.
LIMIAR = 0.8
#: Linhas mínimas, para a docstring de uma linha igual à da base não contar como cópia.
LINHAS_MINIMAS = 10


def _copias() -> list[str]:
    """``"<Classe>.<método>"`` das sobrescritas publicadas quase iguais à docstring que sobrescrevem."""
    list(modulos())  # importa o pacote inteiro, para a MRO ver todas as bases
    achadas = []
    for classe in classes_publicadas():
        for nome, membro in vars(classe).items():
            doc = inspect.getdoc(membro) if callable(membro) and not nome.startswith("_") else None
            if not doc or doc.count("\n") + 1 < LINHAS_MINIMAS:
                continue
            base = next((b for b in classe.__mro__[1:] if nome in vars(b) and inspect.getdoc(vars(b)[nome])), None)
            if base is None:
                continue
            doc_da_base = inspect.getdoc(vars(base)[nome]) or ""
            semelhanca = difflib.SequenceMatcher(None, doc.splitlines(), doc_da_base.splitlines()).ratio()
            if semelhanca >= LIMIAR:
                achadas.append(f"{classe.__name__}.{nome}")
    return sorted(achadas)


def test_nenhuma_sobrescrita_copia_a_docstring_da_base():
    achadas = _copias()
    assert not achadas, (
        "Sobrescrita publicada com a docstring quase igual à da base (semelhança ≥ "
        f"{LIMIAR}): herde o método da família ou escreva uma docstring própria. Se a cópia for necessária, "
        f"recupere do histórico deste arquivo o gate que a compara com a base. Achadas: {achadas}."
    )
