"""Reprova seção de docstring com o nome em português, como ``Argumentos:``.

A referência do site lê as docstrings no estilo Google (o parser do griffe e o
napoleon, do Sphinx), que reconhece a seção pelo nome em inglês (``Args``,
``Returns``, ``Raises``, ``Examples``, ``Attributes``). Com o nome traduzido,
o griffe lê o bloco como admonition de texto livre: a referência perde a
tabela de parâmetros, o tipo de retorno e a lista de exceções, e nada avisa
no build. O texto dentro da seção continua em português; só o nome da seção fica em inglês.

``Avisos:`` e ``Aliases deprecados:`` ficam fora da lista de propósito: são
texto livre (``docs/conf.py`` as declara em ``napoleon_custom_sections``), e não há
seção Google para aliases.
"""

import ast
import inspect

import griffe
import pytest

from juscraper.common.texto import para_ascii
from tests._ast_do_pacote import arvores_do_pacote, nos_da_arvore

# Nome em português, sem acento e em minúsculas, -> cabeçalho que o griffe reconhece.
SECOES_TRADUZIDAS = {
    "argumentos": "Args:",
    "argumento": "Args:",
    "parametros": "Args:",
    "parametro": "Args:",
    "retorno": "Returns:",
    "retornos": "Returns:",
    "retorna": "Returns:",
    "excecoes": "Raises:",
    "excecao": "Raises:",
    "levanta": "Raises:",
    "exemplos": "Examples: Exemplo",
    "exemplo": "Examples: Exemplo",
    "atributos": "Attributes:",
}


def _recuo(linha: str) -> int:
    return len(linha) - len(linha.lstrip())


def _normalizar(nome: str) -> str:
    return para_ascii(nome).strip().lower()


def problemas_da_docstring(texto: str) -> list[tuple[int, str]]:
    """Lista ``(deslocamento, motivo)`` para cada cabeçalho traduzido.

    Conta como cabeçalho a linha ``Nome:``, com o dois-pontos colado ao nome,
    sozinha ou seguida de título quando a linha seguinte é mais recuada, que é
    a forma de seção do parser Google. A frase ``Retorna: o DataFrame.`` no
    meio de um parágrafo e o resumo ``Levanta :class:`Erro` quando...`` não
    contam.
    """
    linhas = inspect.cleandoc(texto).splitlines()
    problemas = []
    for i, linha in enumerate(linhas):
        nome, dois_pontos, resto = linha.strip().partition(":")
        correta = SECOES_TRADUZIDAS.get(_normalizar(nome))
        if not dois_pontos or nome != nome.rstrip() or correta is None:
            continue
        seguinte = next((proxima for proxima in linhas[i + 1 :] if proxima.strip()), "")
        if resto.strip() and _recuo(seguinte) <= _recuo(linha):
            continue
        problemas.append((i, f"seção {nome!r}: usar {correta!r}"))
    return problemas


def _violacoes_do_pacote() -> list[str]:
    violacoes = []
    for relativo, arvore in arvores_do_pacote().items():
        for no in nos_da_arvore(arvore):
            if isinstance(no, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                for _, motivo in problemas_da_docstring(ast.get_docstring(no, clean=False) or ""):
                    violacoes.append(f"src/juscraper/{relativo}:{no.body[0].lineno}: {motivo}")
    return violacoes


def test_secoes_do_pacote_tem_nome_em_ingles():
    assert _violacoes_do_pacote() == []


@pytest.mark.parametrize(
    "docstring",
    [
        "Resumo.\n\n    Argumentos:\n        x: Valor.\n    ",
        "Resumo.\n\n    Parâmetros:\n        x: Valor.\n    ",
        "Resumo.\n\n    Retorno:\n        pd.DataFrame: Resultado.\n    ",
        "Resumo.\n\n    Retorna:\n        pd.DataFrame: Resultado.\n    ",
        "Resumo.\n\n    Exceções:\n        TypeError: Quando falta x.\n    ",
        "Resumo.\n\n    Exemplos:\n        Chamar com x=1.\n    ",
        "Resumo.\n\n    Atributos:\n        x: Valor.\n    ",
        "Resumo.\n\n    RETORNO:\n        pd.DataFrame: Resultado.\n    ",
        "Resumo.\n\n    Exemplos: uso básico\n        Chamar com x=1.\n    ",
        "Resumo.\n\n    Argumentos:\n\n        x: Valor.\n    ",
    ],
    ids=[
        "argumentos",
        "parametros-com-acento",
        "retorno",
        "retorna",
        "excecoes-com-acento",
        "exemplos",
        "atributos",
        "maiusculas",
        "exemplos-com-titulo",
        "linha-em-branco-abaixo",
    ],
)
def test_cabecalho_traduzido_e_reprovado(docstring):
    assert problemas_da_docstring(docstring)


def test_secoes_em_ingles_texto_livre_e_frase_com_dois_pontos_passam():
    docstring = (
        "Resumo.\n\n"
        "    Retorna: o DataFrame com uma linha por processo.\n"
        "    A frase acima é texto, não seção.\n\n"
        "    Args:\n"
        "        x: Valor.\n\n"
        "    Returns:\n"
        "        pd.DataFrame: Resultado.\n\n"
        "    Raises:\n"
        "        TypeError: Quando falta x.\n\n"
        "    Avisos:\n"
        "        ``UserWarning``: Quando uma página falha.\n\n"
        "    Aliases deprecados:\n"
        "        * ``query`` -> ``pesquisa``.\n\n"
        "    Examples: Exemplo\n"
        "        >>> f(x=1)\n    "
    )
    assert problemas_da_docstring(docstring) == []


def test_resumo_que_comeca_com_verbo_e_papel_sphinx_passa():
    docstring = "Levanta :class:`BotChallengeBlockedError` no 403.\n\n    Só esse formato.\n    "
    assert problemas_da_docstring(docstring) == []


def test_griffe_le_secao_traduzida_como_texto_livre():
    """Amarra a premissa do teste ao parser Google real do griffe."""
    secoes = griffe.Docstring("Resumo.\n\nArgumentos:\n    x: Valor.\n", parser="google").parsed
    assert not any(isinstance(secao, griffe.DocstringSectionParameters) for secao in secoes)
    secoes = griffe.Docstring("Resumo.\n\nArgs:\n    x: Valor.\n", parser="google").parsed
    assert any(isinstance(secao, griffe.DocstringSectionParameters) for secao in secoes)
