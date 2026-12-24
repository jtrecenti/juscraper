"""Gate da língua das docstrings da API publicada: português, com acento (refs #415).

As docstrings de ``src/`` são escritas em português (CONTRIBUTING.md), e a referência
do site as publica como estão. Docstring em inglês, como a de várias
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
from collections.abc import Iterable

import griffe
import pytest

from tests._api_publicada import e_stub, excecoes_em_raises, metodos_publicados, objetos_publicados, rotulo
from tests.schemas._registro import modulos_de_schemas, schemas_definidos

SEM_ACENTO = frozenset([
    "alcada", "alem", "apos", "arbitrarios", "area", "areas", "arvore", "ate", "automatica", "automatico",
    "automaticos", "basica", "basico", "binario", "binarios", "cabecalho", "camara", "camaras", "canonica",
    "canonicas", "canonico", "codigo", "codigos", "competencia", "competencias", "contem", "conteudo",
    "conveniencia", "criterio", "diacritico", "diacriticos", "digito", "digitos", "diretorio", "dominio",
    "endereco", "enderecos", "especifico", "especificos", "explicita", "explicito", "explicitos", "expoe",
    "extraida", "familia", "fazendaria", "formulario", "generica", "generico", "ha", "heuristica",
    "heuristicas", "historico", "historicos", "indice", "indices", "inferencia", "inicio", "instancia",
    "instancias", "intermediaria", "intermediario", "invalida", "invalidas", "invalido", "invalidos", "ja",
    "judiciario", "jurisprudencia", "justica", "logica", "logico", "maiusculas", "maquina", "mascara",
    "maximo", "metodo", "metodos", "minimo", "minusculas", "monocratica", "monocraticas", "mudanca",
    "numericas", "numerico", "numericos", "numero", "numeros", "obrigatoria", "obrigatorias", "obrigatorio",
    "obrigatorios", "obtem", "pagina", "paginas", "parametro", "parametros", "pecas", "pedacos", "politica",
    "propria", "proprias", "proprio", "proprios", "proximos", "relevancia", "saida", "semantica", "sentencas",
    "servicos", "sinonimos", "sintetico", "sinteticos", "so", "subdiretorio", "tambem", "temporaria",
    "temporario", "temporarios", "tipica", "tipico", "tres", "ultima", "ultimas", "ultimo", "ultimos",
    "unica", "unicas", "unico", "unicos", "usuario", "util", "valido", "varias", "varios", "virgula",
    "vocabulario",
])
"""Palavras que, sem acento, não existem em português e que o sufixo abaixo não pega."""

_SUFIXO_SEM_ACENTO = re.compile(r"(?:ao|aos|oes|avel|ivel|aveis|iveis)$")
_COM_SUFIXO_E_SEM_ACENTO: dict[str, str] = {
    "ao": "contração de a + o, sem acento",
    "aos": "contração de a + os, sem acento",
    "caos": "palavra sem acento que termina em -aos",
    "laravel": "nome do framework PHP do backend do TJPB e do TJRN",
}
"""Palavras que terminam num sufixo de :data:`_SUFIXO_SEM_ACENTO` e se escrevem sem acento -> motivo."""

# Palavras que existem com e sem acento, nos contextos em que só a forma com acento cabe.
# Não é regra geral (pediria análise sintática): são os casos já achados no pacote.
SEM_ACENTO_EM_CONTEXTO = re.compile(
    r"\bnão (?:e|esta)\b|\b(?:desconhecido|deprecado|adicional) e (?:passad|aceit)\w*"
    r"|\b(?:quando|que) e (?:uma?|passad\w*|devolvid\w*)\b"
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

# Código, papel Sphinx, URL, alvo de link Markdown (``](../api-conventions.md#filtros-pelo-nome-da-opcao)``),
# valor entre aspas e ``Literal[...]``: são nomes e valores, não texto.
_EM_CODIGO = re.compile(
    r"``.*?``|:\w+:`[^`]*`|`[^`]*`|https?://\S+|\]\([^)\s]*\)|\"[^\"]*\"|'[^']*'|Literal\[[^\]]*\]", re.DOTALL
)
_TITULO_DE_SECAO = re.compile(
    r"^\s*(?:Args|Returns|Raises|Examples|See Also|Note|Notes|Warning|Attributes|Aliases deprecados|Avisos):"
    r"(?:\s+\w+)?\s*$"
)
# Nome no começo de uma entrada de ``Args:``/``Raises:`` (``paginas:``, ``id_cnj (str):``).
_NOME_DA_ENTRADA = re.compile(r"^([ \t]+)\*{0,2}\w+(?:\s*\([^)]*\))?:(?=\s|$)", re.MULTILINE)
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
        suspeita = minuscula in SEM_ACENTO or minuscula in INGLES or (
            _SUFIXO_SEM_ACENTO.search(minuscula) is not None and minuscula not in _COM_SUFIXO_E_SEM_ACENTO
        )
        if suspeita and not _IDENTIFICADOR.match(palavra):
            suspeitas.append(palavra)
    return suspeitas + SEM_ACENTO_EM_CONTEXTO.findall(" ".join(texto.split()))


def _faltas(textos: Iterable[tuple[str, str]]) -> list[str]:
    """``onde: palavras`` de cada par ``(onde, texto)`` com palavra sem acento ou em inglês."""
    return [
        f"{onde}: {', '.join(dict.fromkeys(suspeitas))}"
        for onde, texto in textos
        if (suspeitas := palavras_suspeitas(texto))
    ]


def test_api_publicada_em_portugues_com_acento():
    faltas = _faltas((rotulo(objeto), objeto.docstring.value) for objeto in objetos_publicados() if objeto.docstring)
    assert faltas == [], "palavras sem acento ou em inglês na API publicada:\n" + "\n".join(faltas)


def test_schemas_em_portugues_com_acento():
    """Os schemas ficam fora da referência, mas as descrições dos campos saem na página de filtros."""
    textos = {mod.__doc__: f"módulo {mod.__name__}" for mod in modulos_de_schemas() if mod.__doc__}
    for schema in schemas_definidos():
        nome = f"{schema.__module__}.{schema.__name__}"
        textos.setdefault(vars(schema).get("__doc__") or "", nome)
        for campo, info in schema.model_fields.items():
            textos.setdefault(info.description or "", f"{nome}.{campo}")  # a descrição herdada, uma vez só
    faltas = _faltas((onde, texto) for texto, onde in textos.items())
    assert faltas == [], "palavras sem acento ou em inglês nos schemas:\n" + "\n".join(faltas)


def problema_do_stub(funcao: griffe.Function) -> str | None:
    """O que falta ao stub: resumo dizendo que não está implementado e ``Raises: NotImplementedError``."""
    resumo = (funcao.docstring.value if funcao.docstring else "").partition("\n")[0]
    if "não implementad" not in resumo:
        return f"resumo sem 'não implementada': {resumo!r}"
    if "NotImplementedError" not in excecoes_em_raises(funcao):
        return "sem NotImplementedError em Raises:"
    return None


def test_stubs_publicados_seguem_o_formato():
    faltas = [
        f"{rotulo(funcao)}: {problema}"
        for funcao in metodos_publicados()
        if e_stub(funcao) and (problema := problema_do_stub(funcao))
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
