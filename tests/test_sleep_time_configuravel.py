"""O ``sleep_time`` do construtor chega a quem faz as requisições (refs #801 e #847).

TJAP, TJBA, TJES, TJMT, TJPA, TJPB e TJPE fixavam 1 s no download, e TJPR e
TJRS não pausavam. Que o valor chega ao ``time.sleep`` está em
``tests/test_contrato_paginas_explicitas.py`` para TJBA, TJES, TJPA, TJPB e
TJRS; aqui ficam os demais, de busca em vários passos, e as regras que valem
para todos os raspadores: o TJPE criava a consulta pública do ``cpopg`` sem
repassar o ``sleep_time``, e o TJDFT nem o aceitava.
"""
import ast
from typing import Any

import pytest

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.core.http import HTTPScraper
from tests._ast_do_pacote import arquivos_do_pacote

SLEEP_TIME = 0.25


@pytest.mark.parametrize("sigla", ["tjap", "tjmt", "tjpe", "tjpr"])
def test_construtor_aceita_sleep_time(sigla):
    assert jus.scraper(sigla).sleep_time == 1.0
    assert jus.scraper(sigla, sleep_time=0.25).sleep_time == 0.25


def _com_sleep_time(objeto: Any, caminho: str, vistos: set[int]) -> list[tuple[str, float]]:
    """``(caminho, sleep_time)`` de ``objeto`` e dos objetos do juscraper guardados nele, em qualquer nível."""
    if id(objeto) in vistos:
        return []
    vistos.add(id(objeto))
    if isinstance(objeto, (list, tuple)):
        filhos = {f"[{i}]": v for i, v in enumerate(objeto)}
    elif isinstance(objeto, dict):
        filhos = {f"[{k!r}]": v for k, v in objeto.items()}
    elif type(objeto).__module__.startswith("juscraper."):
        filhos = {f".{k}": v for k, v in vars(objeto).items()} if hasattr(objeto, "__dict__") else {}
    else:
        return []
    achados = [(caminho, objeto.sleep_time)] if hasattr(objeto, "sleep_time") else []
    for nome, filho in filhos.items():
        achados += _com_sleep_time(filho, caminho + nome, vistos)
    return achados


@pytest.mark.parametrize("sigla", list(_SCRAPERS))
def test_sleep_time_chega_aos_objetos_que_fazem_as_requisicoes(sigla):
    """Raspadores internos, como a consulta pública do TJPE, ficam com o ``sleep_time`` do construtor.

    Antes, o TJPE criava a consulta pública com o default de 1 s. Quem delega
    cria o raspador interno no construtor: criado na primeira consulta, ele
    escaparia desta checagem.
    """
    scraper = jus.scraper(sigla, sleep_time=SLEEP_TIME)

    achados = _com_sleep_time(scraper, sigla, set())

    assert achados[0] == (sigla, SLEEP_TIME)
    assert [a for a in achados if a[1] != SLEEP_TIME] == []


def _parametros(funcao: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    args = funcao.args
    return [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]


def _recebe_sleep_time(chamada: ast.Call, parametros: list[str]) -> bool:
    if any(k.arg in ("sleep_time", None) for k in chamada.keywords):
        return True
    posicionais = [p for p in parametros if p not in ("self", "cls")]
    if any(isinstance(a, ast.Starred) for a in chamada.args):
        return True
    return "sleep_time" in posicionais and len(chamada.args) > posicionais.index("sleep_time")


def _nome_chamado(chamada: ast.Call) -> str | None:
    """Nome da função ou classe chamada, sem método de instância (``self.x(...)``)."""
    alvo = chamada.func
    if isinstance(alvo, ast.Name):
        return alvo.id
    if isinstance(alvo, ast.Attribute) and not (isinstance(alvo.value, ast.Name) and alvo.value.id in ("self", "cls")):
        return alvo.attr
    return None


def _classes_http() -> dict[str, list[str]]:
    """Nome de cada raspador HTTP do pacote e os parâmetros do construtor."""
    for sigla in _SCRAPERS:
        jus.scraper(sigla)  # importa o módulo de cada raspador registrado
    pendentes, classes = [HTTPScraper], {}
    while pendentes:
        cls = pendentes.pop()
        pendentes += cls.__subclasses__()
        if cls.__module__.startswith("juscraper."):
            classes[cls.__name__] = list(cls.__init__.__code__.co_varnames[: cls.__init__.__code__.co_argcount])
    return classes


def _funcoes_e_dataclasses_com_sleep_time(arvore: ast.Module) -> dict[str, list[str]]:
    """Funções fora de classe com parâmetro ``sleep_time`` e classes com campo ``sleep_time``, e seus parâmetros.

    O campo anotado no corpo da classe é o parâmetro do ``__init__`` de uma
    dataclass, como ``BuscaComTeto``.
    """
    metodos = {id(m) for c in ast.walk(arvore) if isinstance(c, ast.ClassDef) for m in c.body}
    alvos = {}
    for no in ast.walk(arvore):
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)) and id(no) not in metodos:
            alvos[no.name] = _parametros(no)
        elif isinstance(no, ast.ClassDef):
            campos = [c.target.id for c in no.body if isinstance(c, ast.AnnAssign) and isinstance(c.target, ast.Name)]
            alvos[no.name] = campos
    return {nome: parametros for nome, parametros in alvos.items() if "sleep_time" in parametros}


def test_funcoes_e_raspadores_internos_recebem_o_sleep_time_de_quem_chama():
    """Toda chamada, em ``src/juscraper``, a função de módulo ou raspador que aceita ``sleep_time`` o passa.

    Sem isso, vale o default da função ou do raspador interno, e não o
    ``sleep_time`` que o usuário deu ao construtor.
    """
    arvores = {rel: ast.parse(arquivo.read_text(encoding="utf-8")) for arquivo, rel in arquivos_do_pacote()}
    alvos = _classes_http()
    for arvore in arvores.values():
        alvos.update(_funcoes_e_dataclasses_com_sleep_time(arvore))

    sem_sleep_time = [
        f"{rel}:{no.lineno} {nome}(...)"
        for rel, arvore in arvores.items()
        for no in ast.walk(arvore)
        if isinstance(no, ast.Call)
        and (nome := _nome_chamado(no)) in alvos
        and "sleep_time" in alvos[nome]
        and not _recebe_sleep_time(no, alvos[nome])
    ]

    assert sem_sleep_time == []


def test_time_sleep_sem_literal():
    """A pausa vem do ``sleep_time`` (ou de constante nomeada), não de um número fixo no código."""
    literais = [
        f"{rel}:{no.lineno}"
        for arquivo, rel in arquivos_do_pacote()
        for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8")))
        if isinstance(no, ast.Call)
        and isinstance(no.func, ast.Attribute)
        and no.func.attr == "sleep"
        and no.args
        and isinstance(no.args[0], ast.Constant)
    ]

    assert literais == []
