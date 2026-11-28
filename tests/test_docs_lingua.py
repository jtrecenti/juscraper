"""Gate da língua das docstrings da API publicada: português, com acento (refs #415).

As docstrings de ``src/`` são escritas em português (CLAUDE.md), e a referência
do quartodoc as publica como estão. Docstring em inglês, como a de várias
classes de tribunal ("TJAC uses the eSAJ platform"), ou sem acento ("nao",
"pagina", "decisao") sai assim no site. Este teste olha só o texto corrido: o
que está em código (````x````, ```x```, papel Sphinx, linhas ``>>>``) e os
títulos de seção ficam de fora.

Os stubs (corpo só com a docstring e ``raise NotImplementedError``) seguem um
formato só: o resumo diz que o endpoint não está implementado, e a seção
``Raises:`` lista o ``NotImplementedError``.

A lista de palavras é heurística: cobre o que já apareceu sem acento no pacote
e os sufixos que nunca se escrevem sem acento (``-ao``, ``-aos``, ``-oes``,
``-avel``, ``-ivel``, ``-aveis``, ``-iveis``, como em ``versao`` e
``possivel``; as exceções são ``caos`` e ``Laravel``). Palavra que existe com e
sem acento (``e``/``é``, ``esta``/``está``, ``publica``/``pública``) só conta
nos contextos de ``SEM_ACENTO_EM_CONTEXTO``, em que só a forma com acento cabe.
"""

import re

import griffe
import pytest

from tests._api_publicada import e_stub, objetos_publicados, rotulo, secoes

SEM_ACENTO = frozenset([
    "acordao", "acordaos", "ajustaveis", "alcada", "alem", "amigaveis", "apelacao", "apos", "arbitrarios",
    "area", "areas", "arvore", "ate", "automatica", "automatico", "automaticos", "basica", "basico",
    "binario", "binarios", "cabecalho", "camara", "camaras", "canonica", "canonicas", "canonico", "civeis",
    "civel", "codigo", "codigos", "colecao", "combinacao", "combinacoes", "competencia", "competencias",
    "comunicacao", "conexao", "configuracao", "contem", "conteudo", "conveniencia", "criterio", "decisao",
    "decisoes", "descricao", "diacritico", "diacriticos", "digito", "digitos", "diretorio",
    "disponibilizacao", "disponiveis", "disponivel", "dominio", "endereco", "enderecos", "entao",
    "especifico", "especificos", "excecao", "execucao", "explicita", "explicito", "explicitos", "expoe",
    "extraida", "familia", "fazendaria", "formatacao", "formulario", "generica", "generico", "ha",
    "heuristica", "heuristicas", "historico", "historicos", "impossivel", "indice", "indices", "inferencia",
    "inicio", "instancia", "instancias", "intermediaria", "intermediario", "invalida", "invalidas",
    "invalido", "invalidos", "ja", "judiciario", "jurisdicao", "jurisprudencia", "justica", "logica",
    "logico", "maiusculas", "maquina", "mascara", "maximo", "metodo", "metodos", "minimo", "minusculas",
    "monocratica", "monocraticas", "movimentacao", "movimentacoes", "mudanca", "nao", "normalizacao",
    "numericas", "numerico", "numericos", "numero", "numeros", "obrigatoria", "obrigatorias", "obrigatorio",
    "obrigatorios", "obtem", "opcao", "opcoes", "orgao", "orgaos", "padrao", "pagina", "paginacao", "paginas",
    "parametro", "parametros", "pecas", "pedacos", "permissao", "politica", "posicao", "precisao", "propria",
    "proprias", "proprio", "proprios", "proximos", "publicacao", "relevancia", "requisicao", "requisicoes",
    "saida", "sao", "secao", "semantica", "sentencas", "servicos", "sessao", "sinonimos", "sintetico",
    "sinteticos", "situacao", "so", "subdiretorio", "tambem", "temporaria", "temporario", "temporarios",
    "tipica", "tipico", "tramitacao", "tres", "ultima", "ultimas", "ultimo", "ultimos", "uniao", "unica",
    "unicas", "unico", "unicos", "usuario", "util", "valido", "vao", "varias", "varios", "verificacao",
    "virgula", "vocabulario",
])
"""Palavras que, sem acento, não existem em português."""

_SUFIXO_SEM_ACENTO = re.compile(r"(?:ao|aos|oes|avel|ivel|aveis|iveis)$")
_COM_SUFIXO_E_SEM_ACENTO = frozenset(["caos", "laravel"])

# Palavras que existem com e sem acento, nos contextos em que só a forma com acento cabe.
SEM_ACENTO_EM_CONTEXTO = re.compile(
    r"\bnão e\b|\bnão esta\b|\b(?:desconhecido|deprecado|adicional) e (?:passad|aceit)\w*"
    r"|\b(?:quando|que) e (?:um|uma|passad\w*|devolvid\w*)\b"
    r"|\besta (?:expirad|invertid|ocupad|instalad|disponível)\w*"
    r"|\b(?:API|especificação|busca|consulta|processual) publica\b"
    r"|\b(?:acórdãos|elas|eles|demais|citados) (?:vem|tem)\b",
    re.IGNORECASE,
)

INGLES = frozenset([
    "and", "are", "each", "from", "if", "is", "not", "of", "only", "raw", "returns", "should", "that", "the",
    "this", "which", "will", "with",
])
"""Palavras do inglês que não existem em português (``for`` fica de fora: "se for")."""

# Código, papel Sphinx, URL, valor entre aspas e ``Literal[...]``: são nomes e valores, não texto.
_EM_CODIGO = re.compile(r"``.*?``|:\w+:`[^`]*`|`[^`]*`|https?://\S+|\"[^\"]*\"|'[^']*'|Literal\[[^\]]*\]", re.DOTALL)
_TITULO_DE_SECAO = re.compile(
    r"^\s*(?:Args|Returns|Raises|Examples|See Also|Note|Notes|Warning|Attributes|Aliases deprecados|Avisos):"
    r"(?:\s+\w+)?\s*$"
)
# Nome no começo de uma entrada de ``Args:``/``Raises:`` (``paginas:``, ``id_cnj (str):``).
_NOME_DA_ENTRADA = re.compile(r"^([ \t]+)\*{0,2}\w+(\s*\([^)]*\))?:(?=\s|$)", re.MULTILINE)
# Identificador ou sigla escritos sem crases: com sublinhado, dígito, maiúscula no meio
# (``dataHoraAtualizacao``) ou duas maiúsculas (``TREs``, que não é ``três``).
_IDENTIFICADOR = re.compile(r"^\w*(?:_|\d|[a-z][A-Z]|[A-Z]\w*[A-Z])\w*$")


def texto_corrido(docstring: str) -> str:
    """O texto da docstring fora de código, exemplos, títulos de seção e nomes de entrada."""
    linhas = [
        linha
        for linha in docstring.splitlines()
        if not linha.lstrip().startswith((">>>", "...")) and not _TITULO_DE_SECAO.match(linha)
    ]
    sem_nomes = _NOME_DA_ENTRADA.sub(r"\1", "\n".join(linhas))
    return _EM_CODIGO.sub(" ", sem_nomes)


def palavras_suspeitas(docstring: str) -> list[str]:
    """Palavras sem acento ou em inglês no texto corrido, na ordem em que aparecem.

    Os trechos de :data:`SEM_ACENTO_EM_CONTEXTO` vêm no fim, como foram achados.
    """
    texto = texto_corrido(docstring)
    suspeitas = []
    for palavra in re.findall(r"\w+", texto):
        minuscula = palavra.lower()
        if _IDENTIFICADOR.match(palavra):
            continue
        if minuscula in SEM_ACENTO or minuscula in INGLES or (
            _SUFIXO_SEM_ACENTO.search(minuscula)
            and minuscula.isascii()
            and len(minuscula) > 3
            and minuscula not in _COM_SUFIXO_E_SEM_ACENTO
        ):
            suspeitas.append(palavra)
    return suspeitas + SEM_ACENTO_EM_CONTEXTO.findall(" ".join(texto.split()))


def test_api_publicada_em_portugues_com_acento():
    faltas = [
        f"{rotulo(objeto)}: {', '.join(dict.fromkeys(suspeitas))}"
        for objeto in objetos_publicados()
        if objeto.docstring and (suspeitas := palavras_suspeitas(objeto.docstring.value))
    ]
    assert faltas == [], "palavras sem acento ou em inglês na API publicada:\n" + "\n".join(faltas)


def problema_do_stub(funcao: griffe.Function) -> str | None:
    """O que falta ao stub: resumo dizendo que não está implementado e ``Raises: NotImplementedError``."""
    resumo = funcao.docstring.value.splitlines()[0] if funcao.docstring else ""
    if "não implementad" not in resumo:
        return f"resumo sem 'não implementada': {resumo!r}"
    excecoes = [
        str(excecao.annotation)
        for secao in secoes(funcao)
        if isinstance(secao, griffe.DocstringSectionRaises)
        for excecao in secao.value
    ]
    if "NotImplementedError" not in excecoes:
        return "sem NotImplementedError em Raises:"
    return None


def test_stubs_publicados_seguem_o_formato():
    faltas = [
        f"{rotulo(objeto)}: {problema}"
        for objeto in objetos_publicados()
        if isinstance(objeto, griffe.Function) and e_stub(objeto) and (problema := problema_do_stub(objeto))
    ]
    assert faltas == [], "stubs fora do formato:\n" + "\n".join(faltas)


@pytest.mark.parametrize(
    ("docstring", "esperado"),
    [
        ("Baixa a pagina e a decisao.", ["pagina", "decisao"]),
        ("Download raw pages from the court.", ["raw", "from", "the"]),
        ("Converte a paginacao.\n\nArgs:\n    x: Nao usado.", ["paginacao", "Nao"]),
        ("Página e decisão; ``pagina`` em código e :meth:`nao` também.", []),
        ("Se for preciso, e está aqui.\n\nReturns:\n    O total.", []),
        ("Exemplo.\n\nExamples: Exemplo\n    >>> f(pagina=1)  # nao", []),
        ("Kwarg desconhecido e passado; o token não esta\n    disponível na API publica.", [
            "desconhecido e passado", "não esta", "API publica",
        ]),
        ("O tribunal o publica, e ``x`` e passado.", []),
        ("Args:\n    paginas: Páginas.\n    diretorio (str): Pasta.", []),
        ("Os TREs, conferi-la e o Laravel.", []),
        ("Se possivel, use o padrão.\n\nPadrao: nao", ["possivel", "Padrao", "nao"]),
        ("Os acórdãos tem ementa.", ["acórdãos tem"]),
    ],
    ids=[
        "sem-acento", "ingles", "secao-e-sufixo", "codigo", "ambiguas-e-titulo", "exemplo",
        "contexto", "contexto-fora", "nome-da-entrada", "sigla-enclise-e-nome", "sufixo-e-falso-titulo",
        "plural",
    ],
)
def test_palavras_suspeitas(docstring, esperado):
    assert palavras_suspeitas(docstring) == esperado
