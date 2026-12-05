"""Gates da conferência de páginas em ``src/juscraper/courts/`` e ``aggregators/``.

Regra (CONTRIBUTING > Contagem de páginas e resultados em HTML): toda
resposta é conferida como a página esperada antes de se ler algo dela;
contagem ausente levanta; página pedida dentro do total traz ao menos um item
e não repete outra. Os gates reprovam as formas mais comuns de quebrar a
regra:

* **Contagem com default.** ``x or 0``, ``x or 1``, ``.get("total", 0)``,
  ``n if n is not None else 0`` e ``if n is None: return 1`` transformam a
  página de erro, que não traz a contagem, em busca vazia ou página única, e
  o download para na primeira página sem aviso. A contagem ausente vai como
  ``None`` para :func:`~juscraper.utils.pagination.resolve_total_pages`, que
  levanta (no JSON, por :func:`~juscraper.utils.pagination.contagem_json`).
* **``baixar_paginas_pedidas`` sem ``itens_da_pagina=``.** Sem ele, a página 2..N que
  volta de outro tipo, vazia dentro do total ou repetindo a anterior entra no
  resultado sem erro.
* **``Contagem(..., n_resultados=None)``.** Sem o total de resultados, a página
  1 de uma busca de página única só precisa trazer item quando ``n_pags > 1``:
  a que volta sem itens (resposta de erro, markup novo) apesar da contagem
  positiva vira busca vazia. O mypy já exige ``n_resultados`` na
  :class:`~juscraper.utils.pagination.Contagem`; o gate pega o ``None``
  escrito, que só vale para o portal que não publica o total.
* **Índice de listas fora do ponto de entrada comum.** O portal cuja busca
  responde com um índice de listas (``listas_da_janela`` na ``BuscaComTeto``)
  chama ``baixar_com_teto``, que escolhe entre a divisão por data e o laço
  comum com as mesmas conferências. ``baixar_dividindo_por_data`` ou
  ``baixar_paginas_pedidas`` chamados no mesmo módulo são a decisão à mão
  entre os dois caminhos, cada um com a sua conferência.
* **Resposta JSON lida à mão.** O portal JSON declara a ``RespostaJson`` e
  lê contagem, itens e chaves só por ela (CONTRIBUTING > Seleção de páginas >
  **Definição de pronto da paginação**): ``contagem_json`` e ``itens_json`` chamados no
  raspador, e o leitor em ``lambda`` passado a ``BuscaComTeto`` (``itens``,
  ``contar_resultados``, ``chave``) ou a ``baixar_paginas_pedidas``
  (``itens_da_pagina``), são a leitura à mão que deixa a contagem e a
  conferência lerem caminhos diferentes.

Os achados de hoje ficam em ``EXCECOES``, com quantos são e o motivo; cada
sessão de adoção retira os seus. Exceção com número de achados diferente
reprova: achado novo num arquivo da lista também é pego, e o que foi corrigido
sai dela.

Fragilidades conhecidas: o gate de default reconhece só a constante 0 ou 1
literal (``or default``, ``max(n, 1)``, ``try/except: return 0`` e
``getattr(r, "total", 0)`` passam) e, no ``.get``, só as chaves de
``_CHAVES_DE_CONTAGEM``; ``or 0`` fora de contagem (soma de conferência)
entra em ``EXCECOES``. O gate de ``itens_da_pagina`` vê só a chamada pelo nome
``baixar_paginas_pedidas`` e só reprova o argumento ausente ou o ``None``
literal (``itens_da_pagina=lambda _: (1, ())`` passa); laço próprio usa
``ConferenciaDePaginas`` e fica fora. O gate de ``n_resultados`` vê só o
``None`` literal na chamada pelo nome ``Contagem`` (a variável que vale
``None`` passa, como o ``total`` do TJGO na busca vazia). O gate de leitura
JSON vê só as duas funções e o ``lambda`` escrito na chamada: o índice à mão
(``dados["hits"]["hits"]``) numa função com nome passa.
O que o AST não vê é coberto pelo gate de comportamento
(``test_conferencia_de_paginas_comportamento.py``), que roda a contagem ou o
download de cada raspador sobre um sample real sem a contagem.
"""
from __future__ import annotations

import ast
import re
from collections.abc import Iterable

import pytest

from tests._ast_do_pacote import argumento_nomeado, arvores_do_pacote, nome_chamado, nos_da_arvore

PASTAS = ("courts", "aggregators")

_CHAVES_DE_CONTAGEM = re.compile(
    r"total|count|numFound|TotalDocs|pageCount|itemCount|totalPages|total_pages|last|value", re.IGNORECASE
)

# Caminho relativo a src/juscraper -> (achados, motivo).
EXCECOES_DEFAULT = {
    "courts/stf/_checkpoint.py": (1, "soma de conferência das janelas filhas, não default de contagem"),
    "courts/stf/_collection.py": (1, "soma de conferência das janelas filhas, não default de contagem"),
}

EXCECOES_ITENS_DA_PAGINA = {
    "courts/trf3/cjsg_download.py": (
        1,
        "conferência própria em buscar: com o total ilegível, o laço receberia como n_pags a maior página "
        "pedida, que não é total, e reprovaria o aviso de busca vazia além do fim real; a ConferenciaDePaginas "
        "da busca usa o total de documentos (n_resultados, None quando ilegível) e põe a URL na mensagem",
    ),
}

EXCECOES_N_RESULTADOS = {
    "courts/tjrr/download.py": (
        1,
        "o paginador de cada tabela (acórdãos e monocráticas) publica só o total de páginas, \"(1 of N)\", e não o "
        "de resultados; a busca vazia também traz \"(1 of 1)\", e por isso a página única sem linhas não se "
        "distingue dela",
    ),
}


EXCECOES_LEITURA_JSON = {
    "courts/tjro/download.py": (
        2,
        "a contagem vem em duas formas (o inteiro ou o objeto do Elasticsearch 7, hits.total.value), lidas por "
        "_total; itens e chave saem da RespostaJson",
    ),
    "courts/_pje_api/download.py": (
        2,
        "size e last do pageInfo (tamanho da página e última página, conferidos com a contagem), que não são a "
        "contagem nem a lista de itens; essas saem da RespostaJson",
    ),
}

EXCECOES_INDICE_FORA_DO_COMUM = {
    "courts/tjpe/download.py": (
        2,
        "a migração do cjsg para baixar_com_teto espera a sessão \"TJPE cjsg: fechamento\", que mexe no mesmo "
        "arquivo; sai daqui no PR seguinte",
    ),
}

#: Os laços que contornam ``baixar_com_teto`` no módulo que declara um índice de listas.
_LACOS_FORA_DO_COMUM = ("baixar_dividindo_por_data", "baixar_paginas_pedidas")

#: Os leitores que, passados como ``lambda``, são a resposta lida à mão.
_LEITORES = {"BuscaComTeto": ("itens", "contar_resultados", "chave"), "baixar_paginas_pedidas": ("itens_da_pagina",)}


def _zero_ou_um(no: ast.AST | None) -> bool:
    return isinstance(no, ast.Constant) and type(no.value) is int and no.value in (0, 1)


def _compara_com_none(no: ast.AST, operador: type[ast.cmpop]) -> bool:
    return (
        isinstance(no, ast.Compare)
        and any(isinstance(op, operador) for op in no.ops)
        and any(isinstance(c, ast.Constant) and c.value is None for c in no.comparators)
    )


def _default_de_contagem(no: ast.expr | ast.stmt) -> str | None:
    """Descreve o default de contagem em ``no``, ou ``None``."""
    if isinstance(no, ast.BoolOp) and isinstance(no.op, ast.Or) and _zero_ou_um(no.values[-1]):
        return "or 0/1"
    if (
        isinstance(no, ast.Call)
        and isinstance(no.func, ast.Attribute)
        and no.func.attr == "get"
        and len(no.args) == 2
        and isinstance(no.args[0], ast.Constant)
        and isinstance(no.args[0].value, str)
        and _CHAVES_DE_CONTAGEM.fullmatch(no.args[0].value)
        and _zero_ou_um(no.args[1])
    ):
        return f".get({no.args[0].value!r}, 0/1)"
    if isinstance(no, ast.IfExp) and _zero_ou_um(no.orelse) and _compara_com_none(no.test, ast.IsNot):
        return "x if x is not None else 0/1"
    if (
        isinstance(no, ast.If)
        and _compara_com_none(no.test, ast.Is)
        and len(no.body) == 1
        and isinstance(no.body[0], ast.Return)
        and _zero_ou_um(no.body[0].value)
    ):
        return "if x is None: return 0/1"
    return None


def _nos(codigo: str | ast.AST) -> Iterable[ast.AST]:
    """Os nós do código: o metateste passa o texto; a varredura do pacote, a árvore de :func:`arvores_do_pacote`."""
    return ast.walk(ast.parse(codigo)) if isinstance(codigo, str) else nos_da_arvore(codigo)


def defaults_de_contagem(codigo: str | ast.AST) -> list[tuple[int, str]]:
    """Lista ``(linha, forma)`` de cada default de contagem no código."""
    nos = (no for no in _nos(codigo) if isinstance(no, ast.expr | ast.stmt))
    return sorted((no.lineno, forma) for no in nos if (forma := _default_de_contagem(no)))


def _chamadas(codigo: str | ast.AST, nome: str) -> list[ast.Call]:
    """As chamadas a ``nome`` (``nome(...)`` ou ``modulo.nome(...)``) no código."""
    return [no for no in _nos(codigo) if isinstance(no, ast.Call) and nome_chamado(no) == nome]


def _none(valor: ast.expr | None) -> bool:
    return isinstance(valor, ast.Constant) and valor.value is None


def baixar_sem_itens_da_pagina(codigo: str | ast.AST) -> list[int]:
    """Linhas das chamadas a ``baixar_paginas_pedidas`` sem ``itens_da_pagina=`` (ou com o ``None`` literal)."""
    return sorted(
        chamada.lineno
        for chamada in _chamadas(codigo, "baixar_paginas_pedidas")
        if (valor := argumento_nomeado(chamada, "itens_da_pagina")) is None or _none(valor)
    )


def contagem_sem_resultados(codigo: str | ast.AST) -> list[int]:
    """Linhas das chamadas a ``Contagem`` com ``n_resultados=None`` literal."""
    return sorted(
        chamada.lineno
        for chamada in _chamadas(codigo, "Contagem")
        if _none(argumento_nomeado(chamada, "n_resultados"))
    )


def indice_fora_do_comum(codigo: str | ast.AST) -> list[int]:
    """Linhas dos laços de :data:`_LACOS_FORA_DO_COMUM` no código que passa ``listas_da_janela=`` à ``BuscaComTeto``."""
    if not any(argumento_nomeado(chamada, "listas_da_janela") for chamada in _chamadas(codigo, "BuscaComTeto")):
        return []
    return sorted(chamada.lineno for nome in _LACOS_FORA_DO_COMUM for chamada in _chamadas(codigo, nome))


def _leitura_a_mao(chamada: ast.Call) -> int:
    """Quantas leituras à mão a chamada faz: 1 para ``contagem_json``/``itens_json``; os leitores em ``lambda``."""
    nome = nome_chamado(chamada) or ""
    if nome in ("contagem_json", "itens_json"):
        return 1
    return sum(isinstance(argumento_nomeado(chamada, leitor), ast.Lambda) for leitor in _LEITORES.get(nome, ()))


def leitura_json_a_mao(codigo: str | ast.AST) -> list[int]:
    """Linhas de ``contagem_json``/``itens_json`` e dos leitores em ``lambda`` de :data:`_LEITORES`, uma por leitura."""
    chamadas = (no for no in _nos(codigo) if isinstance(no, ast.Call))
    return sorted(chamada.lineno for chamada in chamadas for _ in range(_leitura_a_mao(chamada)))


def _achados(regra) -> dict[str, list]:
    return {
        caminho: encontrados
        for caminho, arvore in arvores_do_pacote().items()
        if caminho.split("/", 1)[0] in PASTAS and (encontrados := regra(arvore))
    }


def _divergencias(achados: dict[str, list], excecoes: dict[str, tuple[int, str]]) -> dict[str, str]:
    divergencias = {}
    for caminho in sorted(set(achados) | set(excecoes)):
        n_achados = len(achados.get(caminho, []))
        n_esperado = excecoes.get(caminho, (0, ""))[0]
        if n_achados != n_esperado:
            divergencias[caminho] = f"{n_achados} achado(s), EXCECOES espera {n_esperado}: {achados.get(caminho)}"
    return divergencias


def test_contagem_sem_default():
    divergencias = _divergencias(_achados(defaults_de_contagem), EXCECOES_DEFAULT)
    assert not divergencias, (
        "Contagem com default (or 0/1, .get(chave, 0/1), 'if x is None' com 0/1): passe a contagem "
        "ausente como None para resolve_total_pages, que levanta (no JSON, por contagem_json). "
        "Arquivo corrigido sai de EXCECOES_DEFAULT; o número de achados de cada exceção tem que bater. "
        f"Divergências: {divergencias}"
    )


def test_baixar_paginas_pedidas_com_itens_da_pagina():
    divergencias = _divergencias(_achados(baixar_sem_itens_da_pagina), EXCECOES_ITENS_DA_PAGINA)
    assert not divergencias, (
        "baixar_paginas_pedidas sem itens_da_pagina=: passe itens_da_pagina ((n_itens, chaves) da página, "
        "numa leitura só; None para página que não é de resultados). Arquivo corrigido sai de "
        f"EXCECOES_ITENS_DA_PAGINA. Divergências: {divergencias}"
    )


def test_contagem_com_n_resultados():
    divergencias = _divergencias(_achados(contagem_sem_resultados), EXCECOES_N_RESULTADOS)
    assert not divergencias, (
        "Contagem com n_resultados=None: passe o total de resultados da busca, lido na primeira resposta "
        "(contagem_pelos_resultados), para que a página única com contagem e sem itens levante. None só para "
        "o portal que não publica o total, em EXCECOES_N_RESULTADOS com o motivo. "
        f"Divergências: {divergencias}"
    )


def test_indice_de_listas_pelo_ponto_de_entrada_comum():
    divergencias = _divergencias(_achados(indice_fora_do_comum), EXCECOES_INDICE_FORA_DO_COMUM)
    assert not divergencias, (
        "Módulo com listas_da_janela na BuscaComTeto chama baixar_dividindo_por_data ou baixar_paginas_pedidas: "
        "chame baixar_com_teto(busca, paginas, inicio, fim, auto_chunk=, primeira=), que decide entre a divisão "
        "e o laço comum e segue o índice nos dois (CONTRIBUTING > Seleção de páginas). Arquivo corrigido sai de "
        f"EXCECOES_INDICE_FORA_DO_COMUM. Divergências: {divergencias}"
    )


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("b = BuscaComTeto(listas_da_janela=f)\nbaixar_dividindo_por_data(b, i, f)\n", [2]),
        ("b = BuscaComTeto(listas_da_janela=f)\nbaixar_paginas_pedidas(p, b, c)\n", [2]),
        ("b = BuscaComTeto(listas_da_janela=f)\nbaixar_com_teto(b, p, i, f, auto_chunk=a)\n", []),
        ("b = BuscaComTeto(itens=f)\nbaixar_dividindo_por_data(b, i, f)\n", []),
    ],
)
def test_indice_fora_do_comum(codigo, esperado):
    assert indice_fora_do_comum(codigo) == esperado


def test_portal_json_le_pela_resposta():
    divergencias = _divergencias(_achados(leitura_json_a_mao), EXCECOES_LEITURA_JSON)
    assert not divergencias, (
        "Resposta JSON lida à mão: declare _RESPOSTA = RespostaJson(caminho_da_contagem, caminho_dos_itens, chave) "
        "e leia por ela (_RESPOSTA.contagem, _RESPOSTA.itens_da_pagina, BuscaComTeto(**leitores_json(_RESPOSTA)), "
        "_RESPOSTA.lista na PaginaEsperada). Caso que ela não cobre vai para EXCECOES_LEITURA_JSON com o motivo. "
        f"Divergências: {divergencias}"
    )


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("n = contagem_json(d, 'total')\n", [1]),
        ("n = pagination.itens_json(d, 'docs')\n", [1]),
        ("b = BuscaComTeto(itens=lambda r: r['hits'], chave=lambda i: i['id'])\n", [1, 1]),
        ("b = BuscaComTeto(**leitores_json(_RESPOSTA), parse=lambda b: b)\n", []),
        ("b = BuscaComTeto(contar_resultados=_total, itens=_RESPOSTA.lista)\n", []),
        ("baixar_paginas_pedidas(p, b, c, itens_da_pagina=lambda d: (1, ()))\n", [1]),
        ("baixar_paginas_pedidas(p, b, lambda d: c, itens_da_pagina=_RESPOSTA.itens_da_pagina)\n", []),
        ("n = _RESPOSTA.n_resultados(d)\n", []),
    ],
)
def test_leitura_json_a_mao(codigo, esperado):
    assert leitura_json_a_mao(codigo) == esperado


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("Contagem(n_pags=1, n_resultados=None)\n", [1]),
        ("pagination.Contagem(n_pags=1, n_resultados=None)\n", [1]),
        ("Contagem(n_pags=1, n_resultados=total)\n", []),
        ("Contagem(n_pags=None, n_resultados=0)\n", []),
    ],
)
def test_contagem_sem_resultados(codigo, esperado):
    assert contagem_sem_resultados(codigo) == esperado


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("n = total or 0\n", [(1, "or 0/1")]),
        ("n = math.ceil(t / 20) or 1\n", [(1, "or 0/1")]),
        ("n = d.get('total', 0)\n", [(1, ".get('total', 0/1)")]),
        ("n = d['hits'].get('numFound', 0)\n", [(1, ".get('numFound', 0/1)")]),
        ("n = d.get('pageCount', 1)\n", [(1, ".get('pageCount', 0/1)")]),
        ("n = x if x is not None else 0\n", [(1, "x if x is not None else 0/1")]),
        ("def f(x):\n    if x is None:\n        return 1\n    return x\n", [(2, "if x is None: return 0/1")]),
        ("n = d.get('total')\n", []),
        ("n = d.get('nome', 0)\n", []),
        ("n = x or 2\n", []),
        ("n = x or default\n", []),
        ("n = x if x is not None else default\n", []),
        ("def f(x):\n    if x is None:\n        raise ValueError\n", []),
    ],
)
def test_defaults_de_contagem(codigo, esperado):
    assert defaults_de_contagem(codigo) == esperado


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("baixar_paginas_pedidas(p, b, c, tribunal='X')\n", [1]),
        ("pagination.baixar_paginas_pedidas(p, b, c, tribunal='X')\n", [1]),
        ("baixar_paginas_pedidas(p, b, c, tribunal='X', itens_da_pagina=f)\n", []),
        ("baixar_paginas_pedidas(p, b, c, tribunal='X', itens_da_pagina=None)\n", [1]),
        ("def baixar_paginas_pedidas(p, b, c):\n    pass\n", []),
    ],
)
def test_baixar_sem_itens_da_pagina(codigo, esperado):
    assert baixar_sem_itens_da_pagina(codigo) == esperado
