"""Nome público de ``juscraper.utils`` e ``juscraper.core`` tem uso no pacote ou documentação.

Os dois subpacotes são a base comum dos raspadores: função, classe ou constante
pública deles que nenhum código do pacote referencia e que a documentação não
cita é código morto.

Uso é qualquer nome (``ast.Name``) ou atributo (``ast.Attribute``) em
``src/juscraper`` fora da própria definição; import e reexportação não contam
sozinhos, e uso só em testes também não. Documentação é um trecho de código
inteiro (``nome``, ``nome()``, ``modulo.nome`` ou ``@decorador``) em ``docs/`` ou no
``CONTRIBUTING.md``, onde ficam as ferramentas para mudanças futuras (os helpers
de ``utils/deprecacao.py``) e o guia de migração dos nomes deprecados: o nome
deprecado fica vivo por essa citação até o PR que o remove.

Limite conhecido: o teste confere a presença do nome, não de quem o chama. Um
nome homônimo em outro módulo (o atributo ``x.nome`` de outra classe) conta
como uso; os métodos das classes e os nomes definidos dentro de ``if`` ou
``try`` de módulo ficam de fora. O resto do pacote fica fora porque os modelos
de ``schemas.py`` entram no registro de testes sem que o código os referencie.
"""

import ast
import re

from tests._ast_do_pacote import RAIZ_PACOTE, arvores_do_pacote, nomes_publicos

RAIZ_REPO = RAIZ_PACOTE.parents[1]
SUBPACOTES = ("utils/", "core/")
# Trecho de código que é só um nome: ``nome``, ``nome()``, ``modulo.nome``, ``@decorador``.
_TRECHO_NOME = re.compile(r"`@?(?:[\w.]+\.)?(\w+)(?:\(\))?`")


def usados_no_pacote() -> set[str]:
    """Nomes referenciados em ``src/juscraper`` como nome ou atributo."""
    usados = set()
    for arvore in arvores_do_pacote().values():
        for no in ast.walk(arvore):
            if isinstance(no, ast.Name):
                usados.add(no.id)
            elif isinstance(no, ast.Attribute):
                usados.add(no.attr)
    return usados


def citados_na_documentacao() -> set[str]:
    """Nomes citados como trecho de código em ``docs/*.qmd`` e no ``CONTRIBUTING.md``."""
    arquivos = [*sorted((RAIZ_REPO / "docs").rglob("*.qmd")), RAIZ_REPO / "CONTRIBUTING.md"]
    return {nome for arquivo in arquivos for nome in _TRECHO_NOME.findall(arquivo.read_text(encoding="utf-8"))}


def test_nome_publico_de_utils_e_core_tem_uso_ou_documentacao():
    vivos = usados_no_pacote() | citados_na_documentacao()
    mortos = sorted(
        f"{rel}: {nome}"
        for rel, arvore in arvores_do_pacote().items()
        if rel.startswith(SUBPACOTES)
        for nome in nomes_publicos(arvore) - vivos
    )
    assert not mortos, (
        "Nome público sem uso em src/juscraper nem citação em docs/ ou no CONTRIBUTING.md. "
        "Remova ou deprecie pela Política de deprecação do CONTRIBUTING.md, com a entrada no "
        f"guia de migração de docs/api-conventions.qmd: {mortos}"
    )
