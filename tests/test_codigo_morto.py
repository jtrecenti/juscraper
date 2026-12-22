"""Nome público de ``juscraper.utils`` e ``juscraper.core`` tem uso no pacote.

Os dois subpacotes são a base comum dos raspadores: função, classe ou constante
pública deles que nenhum código do pacote referencia é código morto.

Uso é qualquer nome (``ast.Name``) ou atributo (``ast.Attribute``) em
``src/juscraper`` fora da própria definição; import e reexportação não contam
sozinhos, e uso só em testes ou citação na documentação também não: o
``run_chunked_search`` passou por este teste sem chamador, só porque
``docs/api-conventions.md`` o citava. O nome que fica só durante o prazo de
uma deprecação entra como exceção nomeada aqui, com a versão da remoção.

Limite conhecido: o teste confere a presença do nome, não de quem o chama. Um
nome homônimo em outro módulo (o atributo ``x.nome`` de outra classe) conta
como uso; os métodos das classes e os nomes definidos dentro de ``if`` ou
``try`` de módulo ficam de fora. O resto do pacote fica fora porque os modelos
de ``schemas.py`` entram no registro de testes sem que o código os referencie.
"""

from tests._ast_do_pacote import arvores_do_pacote, nome_de, nomes_publicos, nos_da_arvore

SUBPACOTES = ("utils/", "core/")


def usados_no_pacote() -> set[str]:
    """Nomes referenciados em ``src/juscraper`` como nome ou atributo."""
    return {nome for arvore in arvores_do_pacote().values() for no in nos_da_arvore(arvore) if (nome := nome_de(no))}


def test_nome_publico_de_utils_e_core_tem_uso_no_pacote():
    usados = usados_no_pacote()
    mortos = sorted(
        f"{rel}: {nome}"
        for rel, arvore in arvores_do_pacote().items()
        if rel.startswith(SUBPACOTES)
        for nome in nomes_publicos(arvore) - usados
    )
    assert not mortos, (
        "Nome público sem uso em src/juscraper. Remova-o pela Política de deprecação do CONTRIBUTING.md, "
        f"com a entrada no guia de migração de docs/api-conventions.md: {mortos}"
    )
