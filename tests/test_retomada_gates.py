"""Gate da retomada: todo método público que faz mais de uma requisição aceita ``retomada=``.

Regra (CONTRIBUTING > **Retomada (``retomada=``)**): uma regra para todos os
métodos que fazem mais de uma requisição, e um motor só
(``utils/pagination/retomada.py``). Cada regra tem o seu teste, e a
mensagem do ``assert`` diz o que fazer; as exceções ficam com o motivo em
``SEM_RETOMADA`` (endpoints), ``EXCECOES`` (chamadas do laço) e
``PASTA_PROPRIA`` (arquivos com pasta própria).

O método cujo download passa por um dos ``LACOS`` aceita ``retomada=`` e a
repassa ao laço. Sem o repasse, o parâmetro entra no schema e não tem efeito: a coleta longa
recomeça do zero sem aviso. O gate reprova a chamada sem o argumento
``retomada=``; as exceções ficam em ``EXCECOES``, com o número de chamadas e
o motivo.

A pasta se abre por ``baixar_com_retomada``, que devolve as páginas ou a
pasta: ``abrir_retomada`` e ``Retomada(...)`` à mão num raspador reprovam
(``test_a_pasta_se_abre_pelo_helper``), para o bloco de abrir, baixar e
devolver a pasta não voltar a se repetir em cada ``*_download``.

O parcial do ``ColetaParcialError`` se ajusta por ``ajustar_resultado``:
``erro.resultado = f(erro.resultado)`` leria a pasta da retomada antes do
acesso (``test_parcial_se_ajusta_sem_ler``).

Fragilidade: o gate vê só o argumento escrito na chamada pelo nome; o
``retomada=None`` literal passa. O do parcial vê só a atribuição simples
(``x.resultado = ...``): ``setattr`` e a atribuição anotada passam. O contrato de retomada de cada tipo de
portal (``tests/<sigla>/test_cjsg_retomada_contract.py``) confere o efeito.
"""
from __future__ import annotations

import ast
from collections.abc import Callable

from tests._ast_do_pacote import argumento_nomeado, arvores_do_pacote, importa_modulo, nome_chamado
from tests.schemas._registro import INPUT_SCHEMAS, resolve

PASTAS = ("courts", "aggregators")
LACOS = (
    "baixar_paginas_pedidas",
    "baixar_com_teto",
    "baixar_dividindo_por_data",
    "consultar_em_lote",
)
ABERTURA_A_MAO = ("abrir_retomada", "Retomada")

_ITEM = "item: lista de processos ou de documentos, ligada no PR de itens da série (#9)"
_FALCAO = "a pasta própria do Falcao migra para o motor comum no último PR da série (#9)"

# caminho -> (chamadas sem ``retomada=``, motivo)
EXCECOES: dict[str, tuple[int, str]] = {
    "aggregators/falcao/client.py": (1, _FALCAO),
    "courts/_pje_api/base.py": (1, _ITEM),
    "courts/_trf/base.py": (1, _ITEM),
    "courts/trf6/client.py": (1, _ITEM),
}

_UMA_REQUISICAO = "uma requisição só: não há coleta a retomar"
_LOGIN = "login, não coleta"
_CONTAGEM = "contagem: um número por alias, sem tabela a guardar; repetir custa uma requisição por alias"
_PAGINA_PROPRIA = "página: laço próprio, ligado no PR do eSAJ e do TJAP da série (#9)"
_CURSOR = "cursor: ligado no PR dos cursores da série (#9)"

#: Endpoints do registro de schemas sem ``retomada``, com o motivo. Os pendentes citam o PR da série que os liga.
SEM_RETOMADA: dict[tuple[str, str], str] = {
    ("stf", "contar_decisoes"): _UMA_REQUISICAO,
    ("tjto", "cjsg_ementa"): _UMA_REQUISICAO,
    ("pdpj", "contar"): _UMA_REQUISICAO,
    ("datajud", "contar_processos"): _CONTAGEM,
    ("jusbr", "auth"): _LOGIN,
    ("jusbr", "auth_firefox"): _LOGIN,
    ("jusbr", "auth_govbr"): _LOGIN,
    ("pdpj", "auth"): _LOGIN,
    ("pdpj", "auth_govbr"): _LOGIN,
    **dict.fromkeys(
        [("tjac", "cjsg"), ("tjal", "cjsg"), ("tjam", "cjsg"), ("tjce", "cjsg"), ("tjms", "cjsg"), ("tjsp", "cjsg"),
         ("tjms", "cjpg"), ("tjsp", "cjpg"), ("tjap", "cjsg")],
        _PAGINA_PROPRIA,
    ),
    **dict.fromkeys([("datajud", "listar_processos"), ("pdpj", "pesquisa")], _CURSOR),
    **dict.fromkeys(
        [("tjac", "baixar_acordaos_por_processo"), ("tjsp", "baixar_acordaos_por_processo"),
         ("tjce", "baixar_acordaos"), ("tjms", "baixar_acordaos"), ("tjsp", "baixar_acordaos"),
         ("tjms", "baixar_sentencas"), ("tjsp", "baixar_sentencas"), ("tse", "baixar_inteiros_teores"),
         ("tjmg", "cposg"), ("tjpe", "cpopg"), ("tjsp", "cpopg"), ("tjsp", "cposg"), ("trf1", "cpopg"),
         ("trf1", "cposg"), ("trf3", "cpopg"), ("trf3", "cposg"), ("trf5", "cpopg"), ("trf6", "cpopg"),
         ("jusbr", "cpopg"), ("jusbr", "download_documents"), ("pdpj", "cpopg"), ("pdpj", "documentos"),
         ("pdpj", "movimentos"), ("pdpj", "partes"), ("pdpj", "existe"), ("pdpj", "download_documents")],
        _ITEM,
    ),
}

#: Arquivos com pasta de retomada própria, até a migração para o motor comum.
PASTA_PROPRIA: dict[str, str] = {
    "courts/stf/_checkpoint.py": "a pasta própria do STF migra para o motor comum no PR do STF da série (#9)",
    "aggregators/falcao/_checkpoint.py": _FALCAO,
}


def _sem_retomada(arvore: ast.AST) -> list[int]:
    return sorted(
        no.lineno
        for no in ast.walk(arvore)
        if isinstance(no, ast.Call) and nome_chamado(no) in LACOS and argumento_nomeado(no, "retomada") is None
    )


def _achados(regra: Callable[[ast.AST], list[int]], pastas: tuple[str, ...] = PASTAS) -> dict[str, list[int]]:
    """``{caminho: linhas}`` dos arquivos de ``pastas`` em que ``regra`` acha algo."""
    return {
        caminho: linhas
        for caminho, arvore in arvores_do_pacote().items()
        if caminho.split("/", 1)[0] in pastas and (linhas := regra(arvore))
    }


def test_todo_laco_comum_recebe_retomada():
    chamadas = {caminho: len(linhas) for caminho, linhas in _achados(_sem_retomada).items()}
    esperadas = {caminho: n for caminho, (n, _) in EXCECOES.items()}
    assert chamadas == esperadas, (
        "Laço comum sem retomada=: ligue a retomada no raspador (CONTRIBUTING > Retomada) "
        f"ou registre o motivo em EXCECOES. Chamadas sem retomada=: {chamadas}; em EXCECOES: {esperadas}"
    )


def test_o_gate_ve_a_chamada_sem_retomada():
    assert _sem_retomada(ast.parse("baixar_paginas_pedidas(p, b, c)\nbaixar_com_teto(b, p, retomada=r)")) == [1]


def _abre_a_pasta_a_mao(arvore: ast.AST) -> list[int]:
    chamadas = (no for no in ast.walk(arvore) if isinstance(no, ast.Call))
    return sorted(no.lineno for no in chamadas if nome_chamado(no) in ABERTURA_A_MAO)


def test_a_pasta_se_abre_pelo_helper():
    achados = _achados(_abre_a_pasta_a_mao)
    assert not achados, (
        "Raspador abre a pasta de retomada à mão: use baixar_com_retomada(inp, tribunal=..., metodo=..., "
        f"baixar=lambda retomada: ...), que devolve as páginas ou a pasta (CONTRIBUTING > Retomada). {achados}"
    )


def test_o_gate_ve_a_abertura_a_mao():
    codigo = "with abrir_retomada(inp, tribunal='X', metodo='cjsg') as r:\n    pass\nbaixar_com_retomada(inp)"
    assert _abre_a_pasta_a_mao(ast.parse(codigo)) == [1]


def _resultado_lido_para_atribuir(arvore: ast.AST) -> list[int]:
    """Linhas de ``x.resultado = ...`` cujo valor lê algum ``.resultado``."""
    return sorted(
        no.lineno
        for no in ast.walk(arvore)
        if isinstance(no, ast.Assign)
        and any(isinstance(alvo, ast.Attribute) and alvo.attr == "resultado" for alvo in no.targets)
        and any(isinstance(lido, ast.Attribute) and lido.attr == "resultado" for lido in ast.walk(no.value))
    )


def test_parcial_se_ajusta_sem_ler():
    achados = _achados(_resultado_lido_para_atribuir, ("core", "courts", "aggregators", "utils"))
    achados.pop("core/exceptions.py", None)  # o próprio ajustar_resultado, com o valor já lido
    assert not achados, (
        "Ajuste do parcial que lê .resultado antes do acesso: use erro.ajustar_resultado(f), que espera a "
        f"leitura da pasta de retomada (CONTRIBUTING > Retomada > Coleta parcial). {achados}"
    )


def test_o_gate_ve_o_ajuste_que_le():
    codigo = "e.resultado = f(e.resultado)\ne.resultado = pd.concat(frames)\ne.ajustar_resultado(f)"
    assert _resultado_lido_para_atribuir(ast.parse(codigo)) == [1]


def test_todo_endpoint_que_faz_mais_de_uma_requisicao_aceita_retomada():
    sem = sorted(
        f"{sigla}.{endpoint}"
        for (sigla, endpoint), (modulo, classe) in INPUT_SCHEMAS.items()
        if "retomada" not in resolve(modulo, classe).model_fields and (sigla, endpoint) not in SEM_RETOMADA
    )
    assert not sem, (
        "Endpoint sem retomada=: herde RetomadaMixin no schema e ligue o download por baixar_com_retomada "
        f"(CONTRIBUTING > Retomada), ou registre o motivo em SEM_RETOMADA. {sem}"
    )
    ligados = sorted(
        f"{sigla}.{endpoint}"
        for (sigla, endpoint) in SEM_RETOMADA
        if (sigla, endpoint) in INPUT_SCHEMAS and "retomada" in resolve(*INPUT_SCHEMAS[(sigla, endpoint)]).model_fields
    )
    assert not ligados, f"Endpoint com retomada= ainda em SEM_RETOMADA: tire-o de lá. {ligados}"
    fora = sorted(f"{s}.{e}" for s, e in SEM_RETOMADA if (s, e) not in INPUT_SCHEMAS)
    assert not fora, f"SEM_RETOMADA com endpoint fora do registro de schemas: {fora}"


def _docstrings(arvore: ast.AST) -> set[int]:
    com_docstring = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    corpos = (no.body for no in ast.walk(arvore) if isinstance(no, com_docstring))
    return {
        id(corpo[0].value)
        for corpo in corpos
        if corpo and isinstance(corpo[0], ast.Expr) and isinstance(corpo[0].value, ast.Constant)
    }


def _pasta_a_mao(arvore: ast.AST) -> list[int]:
    """A trava (``fcntl``, ``msvcrt``) e o nome do manifesto fora de docstring: o que só o motor usa."""
    docstrings = _docstrings(arvore)
    return sorted(
        no.lineno
        for no in ast.walk(arvore)
        if importa_modulo(no, "fcntl")
        or importa_modulo(no, "msvcrt")
        or (isinstance(no, ast.Constant) and no.value == "manifest.json" and id(no) not in docstrings)
    )


def test_nenhum_raspador_tem_pasta_propria():
    """Trava e manifesto só no motor (``utils/pagination/retomada.py``): raspador com pasta própria reprova."""
    achados = sorted(_achados(_pasta_a_mao))
    assert achados == sorted(PASTA_PROPRIA), (
        "Pasta de retomada fora do motor comum: use baixar_com_retomada (CONTRIBUTING > Retomada); "
        f"a migração de uma pasta antiga tira o arquivo de PASTA_PROPRIA. Achados: {achados}"
    )


def test_o_gate_ve_a_pasta_propria():
    codigo = 'import fcntl\nfrom msvcrt import locking\nM = "manifest.json"\ndef f():\n    """Lê o manifest.json."""\n'
    assert _pasta_a_mao(ast.parse(codigo)) == [1, 2, 3]
    assert _pasta_a_mao(ast.parse('"""manifest.json"""\nfcntlx = 1')) == []
