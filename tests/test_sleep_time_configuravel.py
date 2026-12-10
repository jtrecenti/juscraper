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

import pytest

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.core.http import HTTPScraper
from tests._ast_do_pacote import arvores_do_pacote, nome_de, nos_da_arvore
from tests._helpers import classe_da_sigla, subclasses

SLEEP_TIME = 0.25


@pytest.mark.parametrize("sigla", ["tjap", "tjdft", "tjmt", "tjpe", "tjpr"])
def test_default_do_sleep_time(sigla):
    assert jus.scraper(sigla).sleep_time == 1.0


@pytest.mark.parametrize("sigla", list(_SCRAPERS))
def test_sleep_time_chega_aos_raspadores_internos(sigla):
    """O raspador e os raspadores guardados nele, como a consulta pública do TJPE, ficam com o ``sleep_time`` dado.

    Antes, o TJPE criava a consulta pública com o default de 1 s, e o TJDFT
    recusava ``sleep_time``. Quem delega cria o raspador interno no
    construtor: criado na primeira consulta, ele escaparia desta checagem.
    """
    scraper = jus.scraper(sigla, sleep_time=SLEEP_TIME)
    internos = [v for v in vars(scraper).values() if isinstance(v, HTTPScraper)]

    assert [s.sleep_time for s in (scraper, *internos)] == [SLEEP_TIME] * (1 + len(internos))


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
    if isinstance(alvo, ast.Attribute) and isinstance(alvo.value, ast.Name) and alvo.value.id in ("self", "cls"):
        return None
    return nome_de(alvo)


def _classes_http() -> Alvos:
    """Cada raspador HTTP do pacote cujo construtor aceita ``sleep_time``."""
    for sigla in _SCRAPERS:
        classe_da_sigla(sigla)  # importa o módulo de cada raspador registrado
    alvos: Alvos = {}
    for cls in subclasses(HTTPScraper):
        parametros = inspect.signature(cls).parameters.values()
        posicionais = [p.name for p in parametros if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        _registrar(alvos, cls.__name__, posicionais, [p.name for p in parametros if p.kind == p.KEYWORD_ONLY])
    return alvos


def _funcoes_e_dataclasses(arvore: ast.Module) -> Alvos:
    """Funções fora de classe com parâmetro ``sleep_time`` e classes com campo ``sleep_time``.

    O campo anotado no corpo da classe é o parâmetro do ``__init__`` de uma
    dataclass, como ``BuscaComTeto``.
    """
    metodos = {id(m) for c in nos_da_arvore(arvore) if isinstance(c, ast.ClassDef) for m in c.body}
    alvos: Alvos = {}
    for no in nos_da_arvore(arvore):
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
        a.asname: a.name for no in nos_da_arvore(arvore) if isinstance(no, ast.ImportFrom) for a in no.names if a.asname
    }


def test_funcoes_e_raspadores_internos_recebem_o_sleep_time_de_quem_chama():
    """Toda chamada, em ``src/juscraper``, a função de módulo ou raspador que aceita ``sleep_time`` o passa.

    Sem isso, vale o default da função ou do raspador interno, e não o
    ``sleep_time`` que o usuário deu ao construtor. Só vê o parâmetro com esse
    nome (uma pausa com outro nome, como o ``intervalo`` do STF, fica de fora),
    e a busca é pelo nome da função: uma homônima, em outro módulo, também
    precisa passar ``sleep_time``.
    """
    arvores = arvores_do_pacote()
    alvos = _classes_http()
    for arvore in arvores.values():
        alvos.update(_funcoes_e_dataclasses(arvore))

    sem_sleep_time = []
    for rel, arvore in arvores.items():
        apelidos = _apelidos(arvore)
        for no in nos_da_arvore(arvore):
            if not isinstance(no, ast.Call) or (nome := _nome_chamado(no)) is None:
                continue
            nome = apelidos.get(nome, nome)
            if nome in alvos and not _recebe_sleep_time(no, alvos[nome]):
                sem_sleep_time.append(f"{rel}:{no.lineno} {nome}(...)")

    assert sem_sleep_time == []


def test_time_sleep_sem_literal():
    """A pausa vem do ``sleep_time``, não de um número fixo no código.

    Tropeço, não garantia: a constante nomeada passa, e serve para a espera
    que não é requisição ao portal, como a leitura de arquivo local no login
    do PDPJ. Onde o ``time.sleep`` pode aparecer está no gate de
    ``tests/core/test_pausa_entre_pedidos.py``; este confere só o literal.
    """
    literais = [
        f"{rel}:{no.lineno}"
        for rel, arvore in arvores_do_pacote().items()
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.Call)
        and isinstance(no.func, ast.Attribute)
        and no.func.attr == "sleep"
        and no.args
        and isinstance(no.args[0], ast.Constant)
    ]

    assert literais == []
