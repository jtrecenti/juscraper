"""O ``sleep_time`` do construtor chega a quem faz as requisições (refs #801 e #847).

TJAP, TJBA, TJES, TJMT, TJPA, TJPB e TJPE fixavam 1 s no download, e TJPR e
TJRS não pausavam. Que o valor chega ao ``time.sleep`` está em
``tests/test_contrato_paginas_explicitas.py`` para TJBA, TJES, TJPA, TJPB e
TJRS; aqui ficam os demais, de busca em vários passos, e as regras que valem
para todos os raspadores: o TJPE criava a consulta pública do ``cpopg`` sem
repassar o ``sleep_time``, e o TJDFT nem o aceitava.
"""
import ast
import inspect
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


# Onde cada função ou classe que aceita ``sleep_time`` o recebe: a posição entre
# os argumentos posicionais (sem ``self``) ou ``None``, quando só por nome.
Alvos = dict[str, int | None]


def _registrar(alvos: Alvos, nome: str, posicionais: list[str], por_nome: list[str]) -> None:
    """Põe ``nome`` em ``alvos`` se ``sleep_time`` está entre os parâmetros."""
    posicionais = [p for p in posicionais if p not in ("self", "cls")]
    if "sleep_time" in posicionais:
        alvos[nome] = posicionais.index("sleep_time")
    elif "sleep_time" in por_nome:
        alvos[nome] = None


def _recebe_sleep_time(chamada: ast.Call, posicao: int | None) -> bool:
    if any(k.arg in ("sleep_time", None) for k in chamada.keywords):
        return True
    if any(isinstance(a, ast.Starred) for a in chamada.args):
        return True
    return posicao is not None and len(chamada.args) > posicao


def _nome_chamado(chamada: ast.Call) -> str | None:
    """Nome da função ou classe chamada, sem método de instância (``self.x(...)``)."""
    alvo = chamada.func
    if isinstance(alvo, ast.Name):
        return alvo.id
    if isinstance(alvo, ast.Attribute) and not (isinstance(alvo.value, ast.Name) and alvo.value.id in ("self", "cls")):
        return alvo.attr
    return None


def _classes_http() -> Alvos:
    """Cada raspador HTTP do pacote cujo construtor aceita ``sleep_time``."""
    for sigla in _SCRAPERS:
        jus.scraper(sigla)  # importa o módulo de cada raspador registrado
    pendentes: list[type[HTTPScraper]] = [HTTPScraper]
    alvos: Alvos = {}
    while pendentes:
        cls = pendentes.pop()
        pendentes += cls.__subclasses__()
        parametros = inspect.signature(cls.__init__).parameters.values()
        posicionais = [p.name for p in parametros if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        _registrar(alvos, cls.__name__, posicionais, [p.name for p in parametros if p.kind == p.KEYWORD_ONLY])
    return alvos


def _funcoes_e_dataclasses(arvore: ast.Module) -> Alvos:
    """Funções fora de classe com parâmetro ``sleep_time`` e classes com campo ``sleep_time``.

    O campo anotado no corpo da classe é o parâmetro do ``__init__`` de uma
    dataclass, como ``BuscaComTeto``.
    """
    metodos = {id(m) for c in ast.walk(arvore) if isinstance(c, ast.ClassDef) for m in c.body}
    alvos: Alvos = {}
    for no in ast.walk(arvore):
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)) and id(no) not in metodos:
            args = no.args
            posicionais = [a.arg for a in (*args.posonlyargs, *args.args)]
            _registrar(alvos, no.name, posicionais, [a.arg for a in args.kwonlyargs])
        elif isinstance(no, ast.ClassDef):
            campos = [c.target.id for c in no.body if isinstance(c, ast.AnnAssign) and isinstance(c.target, ast.Name)]
            _registrar(alvos, no.name, campos, [])
    return alvos


def _apelidos(arvore: ast.Module) -> dict[str, str]:
    """``{apelido: nome}`` de cada ``from ... import nome as apelido`` do módulo."""
    return {
        a.asname: a.name for no in ast.walk(arvore) if isinstance(no, ast.ImportFrom) for a in no.names if a.asname
    }


def test_funcoes_e_raspadores_internos_recebem_o_sleep_time_de_quem_chama():
    """Toda chamada, em ``src/juscraper``, a função de módulo ou raspador que aceita ``sleep_time`` o passa.

    Sem isso, vale o default da função ou do raspador interno, e não o
    ``sleep_time`` que o usuário deu ao construtor. A busca é pelo nome: uma
    função homônima, em outro módulo, também precisa passar ``sleep_time``.
    """
    arvores = {rel: ast.parse(arquivo.read_text(encoding="utf-8")) for arquivo, rel in arquivos_do_pacote()}
    alvos = _classes_http()
    for arvore in arvores.values():
        alvos.update(_funcoes_e_dataclasses(arvore))

    sem_sleep_time = []
    for rel, arvore in arvores.items():
        apelidos = _apelidos(arvore)
        for no in ast.walk(arvore):
            if not isinstance(no, ast.Call) or (nome := _nome_chamado(no)) is None:
                continue
            nome = apelidos.get(nome, nome)
            if nome in alvos and not _recebe_sleep_time(no, alvos[nome]):
                sem_sleep_time.append(f"{rel}:{no.lineno} {nome}(...)")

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
