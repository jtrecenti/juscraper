"""Regra contra limite de intervalo de data montado no código sem medição registrada.

O intervalo pedido em dias tem de cobrir o dia inteiro no backend, e isso
depende da precisão e do fuso de cada backend: no TJMT o fim em ``T23:59:59``
perdia o último segundo do dia (#858); no STM o índice guarda o instante em
UTC (#865). Quem monta no código a hora de um limite (``T23:59:59``,
``235959``) ou o ``lte`` de um ``range`` do Elasticsearch decide a cobertura
do dia sem que o portal decida por ele. Cada um desses pontos precisa da
medição ao vivo num comentário ao lado e entra em ``PERMITIDOS`` com a
referência dela.

O intervalo pedido em dias (``data_*_inicio``/``data_*_fim``) é fechado e cobre os dias inteiros no backend: o início
vale desde a meia-noite do primeiro dia e o fim inclui o último instante do último dia, na precisão (segundo,
milissegundo, 100 ns) e no fuso em que o backend guarda e compara a data; a busca dividida por data depende disso, e
duas janelas vizinhas não podem perder nem repetir um dia. Data sem hora (``DD/MM/AAAA`` ou ``AAAA-MM-DD``): quem
fecha o dia é o backend, e o raspador só a repassa. A medição do limite montado no código registra a soma dos dias
(com um dia útil movimentado ``D``, o total de ``D..D`` mais o de ``D+1..D+1`` é igual ao de ``D..D+1``, e nenhum é
zero), a precisão do instante guardado (há documento no último segundo, ou na última fração, do dia?) e o fuso (UTC
ou hora de Brasília, e se o dia em que o documento cai bate com a data que o portal mostra).
"""
from __future__ import annotations

import ast
import re

from tests._ast_do_pacote import RAIZ_PACOTE, arvores_do_pacote, nome_chamado, nos_com_escopo, nos_da_arvore

# Hora no limite (``T00:00``, `` 23:59:59``, ``T23:59:59.9999999``), forma compacta do
# DataJud (``000000``, ``235959``) e arredondamento de data do Elasticsearch (``||/d``).
_HORA_NO_LIMITE = re.compile(r"[T ]\d{2}:\d{2}:\d{2}|^T\d{2}:\d{2}|000000|235959|\|\|/")
# Chaves de ``range`` do Elasticsearch, inclusive o ``to`` da sintaxe antiga (o ``from`` é também a paginação).
_CHAVES_DE_RANGE = frozenset({"gte", "gt", "lte", "lt", "to"})

# (arquivo, função) -> onde está a medição; o código da função traz "medido em <data>".
PERMITIDOS = {
    ("aggregators/datajud/download.py", "_condicao_data_ajuizamento"): "comentário, medido em 29/11/2026",
    ("courts/stf/download.py", "_adicionar_filtro_data"): "comentário no lte, medido em 29/11/2026",
    ("courts/stm/download.py", "montar_consulta_avancada"): "#865 e comentário, medido em 29/11/2026",
    ("courts/tjba/download.py", "_to_iso"): "comentário, medido em 29/11/2026",
    ("courts/tjmt/download.py", "_to_end_of_day"): "#858, docstring de _to_end_of_day",
    # Não monta limite: lê na resposta a data que o portal grava sem hora.
    ("courts/tjrs/parse.py", "cjsg_parse_manager"): "comentário, medido em 26/12/2026",
}


def _docstrings(arvore: ast.Module) -> set[int]:
    tipos = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return {
        id(no.body[0].value)
        for no in nos_da_arvore(arvore)
        if isinstance(no, tipos) and no.body and isinstance(no.body[0], ast.Expr)
    }


def _monta_limite(no: ast.AST, docstrings: set[int]) -> bool:
    """Hora de limite num literal fora de docstring, chave de ``range`` ou ``time.max``/``hour=23``."""
    if isinstance(no, ast.Constant) and isinstance(no.value, str) and id(no) not in docstrings:
        return bool(_HORA_NO_LIMITE.search(no.value))
    if isinstance(no, ast.Dict):
        return any(isinstance(k, ast.Constant) and k.value in _CHAVES_DE_RANGE for k in no.keys)
    if isinstance(no, ast.Subscript) and isinstance(no.ctx, ast.Store):
        return isinstance(no.slice, ast.Constant) and no.slice.value in _CHAVES_DE_RANGE
    if isinstance(no, ast.keyword):
        return no.arg == "hour" and getattr(no.value, "value", None) == 23
    if isinstance(no, ast.Call) and nome_chamado(no) in {"dict", "update"}:
        # ``dict(lte=...)``/``faixa.update(lte=...)``; o ``gt=`` do ``Field`` do pydantic não conta.
        return any(kw.arg in _CHAVES_DE_RANGE for kw in no.keywords)
    return isinstance(no, ast.Attribute) and no.attr == "max" and getattr(no.value, "id", None) == "time"


def _achados(arvores: dict[str, ast.Module]) -> set[tuple[str, str]]:
    achados = set()
    for caminho, arvore in arvores.items():
        docstrings = _docstrings(arvore)
        for escopo, no, _ in nos_com_escopo(arvore):
            if _monta_limite(no, docstrings):
                achados.add((caminho, escopo))
    return achados


def test_limite_de_data_montado_no_codigo_tem_medicao_registrada():
    achados = _achados(arvores_do_pacote())
    novos = sorted(achados - PERMITIDOS.keys())
    assert novos == [], (
        "Limite de intervalo de data montado no código sem medição registrada. Meça ao vivo se o fim cobre "
        "o dia inteiro e se o início começa no início do dia, na precisão e no fuso do backend; registre a "
        "medição num comentário ao lado e inclua o ponto em PERMITIDOS (soma dos dias, precisão e fuso; "
        "ver a docstring deste arquivo):\n" + "\n".join(f"{caminho}: {escopo}" for caminho, escopo in novos)
    )
    # Ponto que deixou de montar limite sai da lista, para ela não guardar medição de código que não existe.
    assert sorted(PERMITIDOS.keys() - achados) == []


def test_ponto_permitido_traz_a_medicao_ao_lado():
    sem_medicao = []
    for caminho, funcao in PERMITIDOS:
        fonte = (RAIZ_PACOTE / caminho).read_text(encoding="utf-8")
        definicao = next(
            no for no in nos_da_arvore(arvores_do_pacote()[caminho])
            if isinstance(no, ast.FunctionDef) and no.name == funcao
        )
        if not re.search(r"medido em \d{2}/\d{2}/\d{4}", ast.get_source_segment(fonte, definicao) or "", re.I):
            sem_medicao.append(f"{caminho}: {funcao}")
    assert sem_medicao == [], "Ponto de PERMITIDOS sem 'medido em DD/MM/AAAA' no código:\n" + "\n".join(sem_medicao)


def test_regra_pega_as_formas_de_montar_limite():
    codigo = (
        'def a(d):\n    return f"{d}T23:59:59.000Z"\n'
        'def b(d):\n    return d.replace("-", "") + "235959"\n'
        'def c(d):\n    return {"range": {"x": {"lte": d}}}\n'
        'def e(faixa, d):\n    faixa["lt"] = d\n'
        'def f(d):\n    return d + "||/d"\n'
        'def g(r):\n    """Fim em T23:59:59."""\n    return r["lte"], r["relation"] == "gte", "2024-01-01"\n'
        'def h(d):\n    return {"range": {"x": {"to": f"{d} 23:59:59"}}}\n'
        'def i(d):\n    return datetime.combine(d, time.max)\n'
        'def j(d):\n    return d.replace(hour=23, minute=59)\n'
        'def k(faixa, d):\n    faixa.update(lte=d)\n'
        'def m(d):\n    return f"{d}235959Z"\n'
    )
    assert _achados({"x.py": ast.parse(codigo)}) == {("x.py", nome) for nome in "abcefhijkm"}
