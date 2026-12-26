"""Guarda do estado-alvo da integração: cada endpoint público tem teste ao vivo.

Endpoint público é o que a tabela de cobertura lista para o raspador
(``scripts/tabela_cobertura.py``): método de consulta de um raspador
registrado em ``jus.scraper()``, sem os auxiliares (``auth``, ``listar_classes``
e afins), sem as etapas ``*_download``/``*_parse`` e sem stub. Cada um precisa
ser chamado por algum teste ``integration`` de ``tests/<nome>/`` ou estar em
:data:`SEM_INTEGRACAO`, com o motivo (a chave vale para um método, ``"tjto.cjsg_ementa"``, ou para o raspador
inteiro, ``"jusbr"``). O teste ao vivo faz poucas requisições: uma página, filtro estreito e ``paginas`` explícito.
As etapas ``cjsg_download`` + ``cjsg_parse`` não contam pelo método público, que tem validação e embrulho próprios.

Cada filtro de seleção dos endpoints de busca também precisa de um teste ``integration`` que o passe por nome
(``scraper.cjsg(relator=...)``) ou estar em :data:`FILTROS_SEM_INTEGRACAO`, com o motivo: o filtro que o portal
ignora sem erro só aparece ao vivo (#1127). Filtro de seleção é o campo próprio do schema ``Input*`` de um endpoint de
busca, fora os campos das classes compartilhadas (termo, datas, páginas, retomada) e os que não escolhem resultados
(``_NAO_SELECAO``). Aqui conta também a etapa ``*_download``. O teste ao vivo deve contar a busca sem o filtro e com
ele e conferir a página 1 contra a coluna do filtro, com um valor real lido do portal; a chave de
:data:`FILTROS_SEM_INTEGRACAO` é ``"<nome>.<método>.<filtro>"`` (``"<nome>.<método>"`` vale para todos os
filtros do endpoint).

A leitura é pela árvore sintática, como em ``tests/test_codigo_morto.py``: conta
a chamada do método por atributo (``scraper.cjsg(...)``) dentro de um teste
marcado ``integration`` (no próprio teste, na classe ou no ``pytestmark`` do
módulo), dentro das fixtures e funções auxiliares que esse teste usa pelo nome
(do mesmo módulo, da mesma classe ou de um ``conftest.py`` do diretório), das
funções de módulo de ``tests/_*.py`` que ele importa pelo nome
(``conferir_relator_do_cjpg``) e das classes-base que ele herda desses módulos
(``CJSGComumEsaj``), que enxergam as funções do próprio módulo
(``conferir_lista_de_comarcas``). A função chamada também por ``self.f(...)``.
O que a chamada passa à função vale dentro dela: o método ligado
(``partial(scraper.cjsg, ...)``) conta quando ela o chama, o texto (``"relator"``)
vale como nome de filtro em ``**{filtro: ...}`` e o ``**filtros`` que ela recolhe
conta onde ela o repassa. Não contam o nome numa docstring, a referência sem
chamada, o teste offline e o teste desligado por ``xfail`` ou ``skip`` (na marca
direta ou num apelido do módulo), que roda sem dar sinal de regressão.

Limites: a guarda imita o pytest pela árvore, sem coletar os testes. Ficam de fora a fixture do ``tests/conftest.py`` da
raiz, a classe-base e a função importadas de módulo que não seja ``tests/_*.py``, o método ligado guardado numa
variável antes de passar à função, a marca dada por ``pytest.param(..., marks=...)`` ou por hook, e o filtro que vem de
um dicionário (``**FILTROS``); o teste ao vivo escrito assim não conta, e a guarda pede a exceção. Ela confere que o
endpoint é chamado ao vivo, não o que o teste afirma do resultado.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import NamedTuple

import pytest
from pydantic import BaseModel

from juscraper.schemas import DataJulgamentoMixin, SearchBase
from juscraper.schemas.cjsg import InstanciasMixin
from tests._ast_do_pacote import Funcao, arvore_do_teste, nome_chamado, nome_de, textos_dos_testes
from tests._tooling import carregar_script
from tests.schemas._registro import INPUT_SCHEMAS, resolve

RAIZ = Path(__file__).resolve().parents[1]
TESTES = RAIZ / "tests"
tabela_cobertura = carregar_script("tabela_cobertura", RAIZ / "scripts" / "tabela_cobertura.py")

SEM_INTEGRACAO: dict[str, str] = {
    "jusbr": (
        "o token sai do login no gov.br, que pede uma pessoa (senha e segundo fator); "
        "não há credencial de serviço para o teste ao vivo usar"
    ),
    "tjto.cjsg_ementa": (
        "o AWS WAF do TJTO bloqueia a 5ª requisição do mesmo IP, e a integração do TJTO "
        "já faz as 4 que cabem (ver o docstring de tests/tjto/test_cjsg.py); "
        "a ementa fica coberta offline"
    ),
    **dict.fromkeys(
        ("tjto.baixar_acordao", "tjto.baixar_acordaos"),
        "o mesmo limite do AWS WAF, que conta os documentos com as buscas (sondas de 24/12/2026: o 6º pedido "
        "do IP recebeu o desafio com 120 s entre eles, e o 7º com 3 s); o inteiro teor fica coberto offline, com "
        "o documento real em tests/tjto/samples/cjsg/",
    ),
}
"""Endpoints sem teste ao vivo, com o motivo: ``"<nome>"`` vale para o raspador inteiro, ``"<nome>.<método>"``
para um método."""

_DESLIGAM = frozenset({"xfail", "skip"})
_Escopo = dict[str, list[Funcao]]


def _atributos(no: ast.AST) -> set[str]:
    return {filho.attr for filho in ast.walk(no) if isinstance(filho, ast.Attribute)}


def _nomes_usados(no: ast.AST) -> Iterator[str]:
    for filho in ast.walk(no):
        if isinstance(filho, ast.Name):
            yield filho.id
        elif isinstance(filho, ast.arg):
            yield filho.arg


def _indexar(escopo: _Escopo, corpo: list[ast.stmt]) -> None:
    """Fixtures e funções auxiliares de ``corpo`` (as que não são teste), pelo nome."""
    for no in corpo:
        if isinstance(no, Funcao) and not no.name.startswith("test"):
            escopo.setdefault(no.name, []).append(no)


def _arvore_do_arquivo(arquivo: Path) -> ast.Module:
    if arquivo.is_relative_to(TESTES):
        return arvore_do_teste(arquivo.relative_to(TESTES).as_posix())
    return ast.parse(arquivo.read_text(encoding="utf-8"))


class _Modulo:
    """Um arquivo de teste: marcas do módulo, apelidos de marca e funções que não são teste."""

    def __init__(self, arquivo: Path) -> None:
        self.arvore = _arvore_do_arquivo(arquivo)
        self.apelidos: dict[str, set[str]] = {}
        self.marcas: set[str] = set()
        for no in self.arvore.body:
            alvos: list[ast.expr]
            if isinstance(no, ast.Assign):
                alvos, valor = no.targets, no.value
            elif isinstance(no, (ast.AnnAssign, ast.AugAssign)) and no.value is not None:
                alvos, valor = [no.target], no.value
            else:
                continue
            for alvo in alvos:
                if isinstance(alvo, ast.Name) and alvo.id == "pytestmark":
                    self.marcas |= _atributos(valor)
                elif isinstance(alvo, ast.Name):
                    self.apelidos[alvo.id] = _atributos(valor)
        self.funcoes: _Escopo = {}
        _indexar(self.funcoes, self.arvore.body)
        for no in self.arvore.body:
            if isinstance(no, ast.ClassDef):
                _indexar(self.funcoes, no.body)

    def marcas_de(self, decoradores: list[ast.expr]) -> set[str]:
        marcas: set[str] = set()
        for decorador in decoradores:
            marcas |= _atributos(decorador)
            if isinstance(decorador, ast.Name):
                marcas |= self.apelidos.get(decorador.id, set())
        return marcas


def _testes_ao_vivo(corpo: list[ast.stmt], marcas: set[str], modulo: _Modulo) -> Iterator[Funcao]:
    """Testes de ``corpo`` marcados ``integration`` (com as marcas herdadas) e não desligados."""
    for no in corpo:
        if isinstance(no, Funcao) and no.name.startswith("test"):
            todas = marcas | modulo.marcas_de(no.decorator_list)
            if "integration" in todas and not todas & _DESLIGAM:
                yield no


def _juntar(escopo: _Escopo, outro: _Escopo) -> None:
    for nome, funcoes in outro.items():
        lista = escopo.setdefault(nome, [])
        lista += [funcao for funcao in funcoes if funcao not in lista]


class _Auxiliares(NamedTuple):
    """O que os módulos auxiliares da raiz de ``tests/`` (``tests/_*.py``) oferecem aos testes."""

    classes: dict[str, ast.ClassDef]
    """As classes-base, pelo nome."""
    funcoes: dict[str, _Escopo]
    """As funções de cada módulo (as de módulo, não as das classes), pelo nome do módulo (``_cjsg_integracao``)."""
    escopo_de: dict[ast.AST, _Escopo]
    """As funções do módulo que define cada classe ou função: os nomes que o corpo dela enxerga."""


def _importadas(corpo: list[ast.stmt], auxiliares: dict[str, _Escopo]) -> _Escopo:
    """Funções de módulo de ``tests/_*.py`` que ``corpo`` importa pelo nome (``from tests._x import f``)."""
    escopo: _Escopo = {}
    for no in corpo:
        if isinstance(no, ast.ImportFrom) and no.module and no.module.startswith("tests."):
            funcoes = auxiliares.get(no.module.removeprefix("tests."), {})
            for apelido in no.names:
                escopo[apelido.asname or apelido.name] = funcoes.get(apelido.name, [])
    return escopo


@cache
def _auxiliares(raiz_testes: Path) -> _Auxiliares:
    corpos = {
        arquivo.stem: _arvore_do_arquivo(arquivo).body
        for arquivo in sorted(raiz_testes.glob("_*.py"))
    }
    funcoes: dict[str, _Escopo] = {}
    for nome, corpo in corpos.items():
        _indexar(funcoes.setdefault(nome, {}), corpo)
    classes: dict[str, ast.ClassDef] = {}
    escopo_de: dict[ast.AST, _Escopo] = {}
    for nome, corpo in corpos.items():
        proprias = [funcao for lista in funcoes[nome].values() for funcao in lista]
        # O módulo enxerga também o que importa de outro ``tests/_*.py``, depois de indexadas as próprias.
        escopo = {chave: list(lista) for chave, lista in funcoes[nome].items()}
        _juntar(escopo, _importadas(corpo, funcoes))
        do_modulo = [no for no in corpo if isinstance(no, ast.ClassDef)]
        escopo_de |= dict.fromkeys([*do_modulo, *proprias], escopo)
        classes |= {no.name: no for no in do_modulo}
    return _Auxiliares(classes, funcoes, escopo_de)


def _testes_da_classe(
    classe: ast.ClassDef, marcas: set[str], modulo: _Modulo, auxiliares: _Auxiliares
) -> Iterator[tuple[Funcao, _Escopo]]:
    """Testes ao vivo da classe e das bases auxiliares, cada um com o escopo de nomes que enxerga.

    A base auxiliar traz também as funções do módulo dela, que o corpo da base chama pelo nome.
    """
    cadeia = [classe]
    for elo in cadeia:  # cresce enquanto anda: as bases auxiliares da base também entram
        bases = [b.id for b in elo.bases if isinstance(b, ast.Name)]
        cadeia += [auxiliares.classes[base] for base in bases if base in auxiliares.classes]
    escopo: _Escopo = {nome: list(funcoes) for nome, funcoes in modulo.funcoes.items()}
    for elo in cadeia:
        _indexar(escopo, elo.body)
        _juntar(escopo, auxiliares.escopo_de.get(elo, {}))
    marcas = marcas | modulo.marcas_de(classe.decorator_list)
    for elo in cadeia:
        for no in _testes_ao_vivo(elo.body, marcas, modulo):
            yield no, escopo


class _Ligado(NamedTuple):
    """Método ligado passado como valor: ``partial(scraper.cjsg, campo=...)``."""

    metodo: str
    argumentos: frozenset[str]


_Valor = str | _Ligado | frozenset[str]
"""O que a guarda sabe de um parâmetro pela chamada que o liga: o texto literal (o nome de um filtro), o método
ligado ou, no ``**kwargs``, os nomes dos argumentos que ele recolhe."""
_Ligacoes = frozenset[tuple[str, _Valor]]


def _valor(no: ast.expr | None, valores: dict[str, _Valor]) -> _Valor | None:
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return no.value
    if isinstance(no, ast.Name):
        return valores.get(no.id)
    if isinstance(no, ast.Call) and nome_chamado(no) == "partial" and no.args and isinstance(no.args[0], ast.Attribute):
        return _Ligado(no.args[0].attr, frozenset(_argumentos_nomeados(no, valores)))
    return None


def _argumentos_nomeados(chamada: ast.Call, valores: dict[str, _Valor]) -> Iterator[str]:
    """Nomes dos argumentos de ``chamada``: ``campo=...``, as chaves de ``**{"campo": ...}`` e o ``**kwargs`` ligado.

    A chave de ``**{...}`` vale quando é texto literal ou parâmetro ligado a um texto (``**{filtro: valor}``).
    """
    for argumento in chamada.keywords:
        if argumento.arg is not None:
            yield argumento.arg
        elif isinstance(argumento.value, ast.Dict):
            yield from (c for c in (_valor(chave, valores) for chave in argumento.value.keys) if isinstance(c, str))
        elif isinstance(recolhidos := _valor(argumento.value, valores), frozenset):
            yield from recolhidos


def _chamadas_de(chamada: ast.Call, valores: dict[str, _Valor]) -> set[tuple[str, str | None]]:
    """``(método, argumento)`` de ``chamada``, por atributo ou pelo parâmetro ligado a um método.

    Por atributo, ``scraper.cjsg(...)``; pelo parâmetro, ``buscar(...)``, com ``buscar`` ligado a
    ``partial(scraper.cjsg, ...)``.
    """
    if isinstance(chamada.func, ast.Attribute):
        metodo, ja_postos = chamada.func.attr, frozenset[str]()
    elif isinstance(chamada.func, ast.Name) and isinstance(ligado := valores.get(chamada.func.id), _Ligado):
        metodo, ja_postos = ligado
    else:
        return set()
    return {(metodo, None)} | {(metodo, nome) for nome in ja_postos | set(_argumentos_nomeados(chamada, valores))}


def _recebe_o_objeto(definicao: Funcao) -> bool:
    """Método de instância ou de classe: o primeiro parâmetro, ``self`` ou ``cls``, não vem na chamada."""
    posicionais = [*definicao.args.posonlyargs, *definicao.args.args]
    return bool(posicionais) and posicionais[0].arg in ("self", "cls")


def _ligar(definicao: Funcao, chamada: ast.Call, valores: dict[str, _Valor]) -> _Ligacoes:
    """Os parâmetros de ``definicao`` com o que a guarda sabe dos argumentos que ``chamada`` passa."""
    args = definicao.args
    posicionais = [*args.posonlyargs, *args.args][_recebe_o_objeto(definicao) :]
    pares: list[tuple[str, ast.expr | None]] = []
    for parametro, argumento in zip(posicionais, chamada.args, strict=False):
        if isinstance(argumento, ast.Starred):
            break
        pares.append((parametro.arg, argumento))
    nomes = {parametro.arg for parametro in [*posicionais, *args.kwonlyargs]}
    pares += [(argumento.arg, argumento.value) for argumento in chamada.keywords if argumento.arg in nomes]
    ligacoes = {nome: valor for nome, no in pares if (valor := _valor(no, valores)) is not None}
    if args.kwarg is not None:
        ligacoes[args.kwarg.arg] = frozenset(set(_argumentos_nomeados(chamada, valores)) - nomes)
    return frozenset(ligacoes.items())


def _alvos(chamada: ast.Call, escopo: _Escopo) -> list[Funcao]:
    """Funções do escopo que ``chamada`` executa: a função em ``f(...)``, o método em ``self.f(...)``/``cls.f(...)``."""
    funcao = chamada.func
    if isinstance(funcao, ast.Name):
        return [definicao for definicao in escopo.get(funcao.id, []) if not _recebe_o_objeto(definicao)]
    if isinstance(funcao, ast.Attribute) and isinstance(funcao.value, ast.Name) and funcao.value.id in ("self", "cls"):
        return [
            definicao
            for definicao in escopo.get(funcao.attr, [])
            if _recebe_o_objeto(definicao) or any(nome_de(d) == "staticmethod" for d in definicao.decorator_list)
        ]
    return []


def _carregar_modulos(pasta: Path, nomes_bases: tuple[str, ...]) -> dict[Path, _Modulo]:
    textos_cache = textos_dos_testes() if pasta.is_relative_to(TESTES) else None
    modulos: dict[Path, _Modulo] = {}
    for arquivo in sorted(pasta.rglob("*.py")):
        if arquivo.name != "conftest.py":
            texto = (
                textos_cache[arquivo.relative_to(TESTES).as_posix()]
                if textos_cache is not None
                else arquivo.read_text(encoding="utf-8")
            )
            if "integration" not in texto and not any(base in texto for base in nomes_bases):
                continue
        modulos[arquivo] = _Modulo(arquivo)
    return modulos


def chamadas_ao_vivo(pasta: Path, raiz_testes: Path = TESTES) -> set[tuple[str, str | None]]:
    """``(método, argumento)`` das chamadas de método que os testes ``integration`` de ``pasta`` executam.

    Cada chamada entra como ``(método, None)`` e, para cada argumento nomeado, como ``(método, argumento)``.
    """
    auxiliares = _auxiliares(raiz_testes)
    modulos = _carregar_modulos(pasta, tuple(auxiliares.classes))
    for modulo in modulos.values():
        _juntar(modulo.funcoes, _importadas(modulo.arvore.body, auxiliares.funcoes))
    testes: list[tuple[ast.AST, _Escopo]] = []
    for arquivo, modulo in modulos.items():
        # O módulo enxerga as próprias funções e as dos ``conftest.py`` do diretório dele para cima, até ``pasta``.
        diretorios = [d for d in [arquivo.parent, *arquivo.parent.parents] if d.is_relative_to(pasta)]
        for conftest in (modulos.get(d / "conftest.py") for d in diretorios):
            if conftest is not None and conftest is not modulo:
                _juntar(modulo.funcoes, conftest.funcoes)
        for no in modulo.arvore.body:
            if isinstance(no, ast.ClassDef):
                testes += _testes_da_classe(no, modulo.marcas, modulo, auxiliares)
        testes += [(teste, modulo.funcoes) for teste in _testes_ao_vivo(modulo.arvore.body, modulo.marcas, modulo)]
    chamadas: set[tuple[str, str | None]] = set()
    vistos: set[tuple[ast.AST, _Ligacoes]] = set()
    # Cada função entra com as ligações dos parâmetros que a chamada lhe passa, e uma vez por ligação diferente.
    fila: list[tuple[ast.AST, _Escopo, _Ligacoes]] = [(no, escopo, frozenset()) for no, escopo in testes]
    while fila:
        atual, escopo, ligacoes = fila.pop()
        if (atual, ligacoes) in vistos:
            continue
        vistos.add((atual, ligacoes))
        valores = dict(ligacoes)
        # A função de ``tests/_*.py`` enxerga as do módulo dela; as demais, o escopo de quem as usa.
        escopo = auxiliares.escopo_de.get(atual, escopo)
        for filho in ast.walk(atual):
            if isinstance(filho, ast.Call):
                chamadas |= _chamadas_de(filho, valores)
                fila += [(definicao, escopo, _ligar(definicao, filho, valores)) for definicao in _alvos(filho, escopo)]
        fila += [(funcao, escopo, frozenset()) for nome in _nomes_usados(atual) for funcao in escopo.get(nome, [])]
    return chamadas


def metodos_chamados_ao_vivo(pasta: Path, raiz_testes: Path = TESTES) -> set[str]:
    """Métodos chamados no código que os testes ``integration`` de ``pasta`` executam."""
    return {metodo for metodo, _ in chamadas_ao_vivo(pasta, raiz_testes)}


@cache
def _chamadas(nome: str) -> set[tuple[str, str | None]]:
    return chamadas_ao_vivo(TESTES / nome)


def _chamados(nome: str) -> set[str]:
    return {metodo for metodo, argumento in _chamadas(nome) if argumento is None}


@cache
def _endpoints() -> list[tuple[str, str]]:
    return [
        (nome, metodo)
        for grupo in tabela_cobertura.cobertura().values()
        for nome, metodos in grupo.items()
        for metodo in metodos
    ]


def _isento(nome: str, metodo: str) -> bool:
    return nome in SEM_INTEGRACAO or f"{nome}.{metodo}" in SEM_INTEGRACAO


def test_todo_endpoint_publico_tem_integracao_ou_esta_nas_excecoes():
    faltando = [
        f"{nome}.{metodo}"
        for nome, metodo in _endpoints()
        if not _isento(nome, metodo) and metodo not in _chamados(nome)
    ]
    assert not faltando, (
        f"endpoints sem teste `integration` em tests/<nome>/: {faltando}. Escreva o teste ao vivo "
        "(uma página, filtro estreito, `paginas` explícito) ou ponha o endpoint em SEM_INTEGRACAO, com o motivo; "
        "o teste ao vivo precisa chamar o método por atributo num teste `integration`."
    )


def test_excecoes_existem_e_continuam_sem_integracao():
    """Exceção de endpoint que saiu ou que ganhou teste ao vivo sai da lista."""
    endpoints = _endpoints()
    for chave in SEM_INTEGRACAO:
        nome, _, metodo = chave.partition(".")
        alvo = [(n, m) for n, m in endpoints if n == nome and metodo in ("", m)]
        assert alvo, f"SEM_INTEGRACAO[{chave!r}] não é endpoint público de `jus.scraper()`"
        cobertos = [m for _, m in alvo if m in _chamados(nome)]
        assert not cobertos, f"SEM_INTEGRACAO[{chave!r}]: {cobertos} já têm teste ao vivo; tire a exceção"


# Filtros de seleção: cada um passado por um teste ao vivo, ou na lista de exceções.

_NAO_SELECAO = frozenset({
    "pesquisa",
    "campo_ordenacao", "order_by", "ordenacao", "ordenado_por", "sort_by", "sort_order",
    "itens_por_pagina", "tamanho_pagina",
    "max_passadas", "mostrar_movs", "tentativas_no_zero",
})
"""Campos próprios dos schemas de busca que não são filtro de seleção: o termo, a ordem, o tamanho da página, a forma
da saída e as novas tentativas."""

_PDPJ = (
    "sem JUSCRAPER_PDPJ_TOKEN, a auditoria de 17/12/2026 não conferiu estes filtros ao vivo, e o teste ao vivo "
    "do PDPJ só roda com o token de quem roda"
)
_TJTO = (
    "conferido ao vivo em 17/12/2026 (#1127), mas o AWS WAF do TJTO bloqueia a 5ª requisição do mesmo IP, "
    "e a integração do TJTO já faz as 4 que cabem"
)

FILTROS_SEM_INTEGRACAO: dict[str, str] = {
    **dict.fromkeys(("pdpj.pesquisa", "pdpj.contar"), _PDPJ),
    **dict.fromkeys(("tjto.cjsg", "tjto.cjpg"), _TJTO),
    **dict.fromkeys(
        ("datajud.contar_processos.query", "datajud.listar_processos.query"),
        "consulta crua do Elasticsearch, que vai como veio; não há campo do portal a conferir",
    ),
    **dict.fromkeys(
        (
            "tjsp.cjsg.baixar_sg", "tjgo.cjsg.id_instancia", "tjes.cjsg.jurisdicao",
            *(f"{nome}.cjsg.origem" for nome in ("tjac", "tjal", "tjam", "tjce", "tjms", "tjpa")),
        ),
        "nome antigo de segundo_grau e turmas_recursais, que têm teste ao vivo; o teste offline confere o mesmo corpo",
    ),
}
"""Filtros de seleção sem teste ao vivo, com o motivo, por ``"<nome>.<método>.<filtro>"``.

A chave ``"<nome>.<método>"`` vale para todos os filtros do endpoint, também os que vierem: só para o motivo que vale
para qualquer filtro dele (PDPJ, TJTO). O filtro conferido segue nomeado um a um, para que o filtro novo reprove.
"""


def _e_busca(metodo: str, schema: type[BaseModel]) -> bool:
    return "paginas" in schema.model_fields or metodo.startswith("contar")


def _campos_de_selecao(schema: type[BaseModel]) -> list[str]:
    """Campos do schema fora das classes compartilhadas de ``juscraper.schemas`` (busca, datas, paginação).

    O ``InstanciasMixin`` é compartilhado e escolhe resultados: os campos dele contam.
    """
    compartilhados = {
        campo
        for base in schema.__mro__[1:]
        if base.__module__.startswith("juscraper.schemas") and issubclass(base, BaseModel)
        and base is not InstanciasMixin
        for campo in base.model_fields
    }
    return [campo for campo in schema.model_fields if campo not in compartilhados and campo not in _NAO_SELECAO]


@cache
def _filtros_de_selecao() -> list[tuple[str, str, str]]:
    """``(nome, método, filtro)`` de cada filtro de seleção dos endpoints de busca."""
    endpoints = set(_endpoints())
    filtros = []
    for (nome, metodo), (modulo, classe) in sorted(INPUT_SCHEMAS.items()):
        schema = resolve(modulo, classe)
        if (nome, metodo) in endpoints and not _isento(nome, metodo) and _e_busca(metodo, schema):
            filtros += [(nome, metodo, campo) for campo in _campos_de_selecao(schema)]
    return filtros


def _chave_da_excecao(nome: str, metodo: str, filtro: str) -> str | None:
    """A chave de :data:`FILTROS_SEM_INTEGRACAO` que cobre o filtro: a do filtro, senão a do endpoint."""
    return next(
        (chave for chave in (f"{nome}.{metodo}.{filtro}", f"{nome}.{metodo}") if chave in FILTROS_SEM_INTEGRACAO),
        None,
    )


def _filtros_sem_integracao() -> list[tuple[str, str, str]]:
    return [
        (nome, metodo, filtro)
        for nome, metodo, filtro in _filtros_de_selecao()
        # A etapa ``*_download`` manda o filtro no mesmo pedido que o método público.
        if not {(metodo, filtro), (f"{metodo}_download", filtro)} & _chamadas(nome)
    ]


def test_todo_filtro_de_selecao_tem_integracao_ou_esta_nas_excecoes():
    """O filtro que o portal ignora sem erro só aparece ao vivo: cada um precisa de teste que o passe (#1127)."""
    faltando = [".".join(filtro) for filtro in _filtros_sem_integracao() if _chave_da_excecao(*filtro) is None]
    assert not faltando, (
        f"filtros de seleção sem teste `integration` que os passe em tests/<nome>/: {faltando}. Escreva o teste "
        "ao vivo (conte sem e com o filtro, confira a página 1 contra a coluna) ou ponha o filtro em "
        "FILTROS_SEM_INTEGRACAO, com o motivo."
    )


def test_excecoes_de_filtro_existem_e_continuam_sem_integracao():
    """Exceção de filtro que saiu ou que ganhou teste ao vivo sai da lista."""
    filtros = {".".join(filtro) for filtro in _filtros_de_selecao()}
    endpoints = {chave.rsplit(".", 1)[0] for chave in filtros}
    usadas = {_chave_da_excecao(*filtro) for filtro in _filtros_sem_integracao()}
    for chave in FILTROS_SEM_INTEGRACAO:
        assert chave in filtros or chave in endpoints, (
            f"FILTROS_SEM_INTEGRACAO[{chave!r}] não é filtro de seleção de endpoint de busca"
        )
        assert chave in usadas, (
            f"FILTROS_SEM_INTEGRACAO[{chave!r}]: o que ela cobre já tem teste ao vivo; tire a exceção"
        )


def test_campos_que_nao_sao_de_selecao_existem():
    campos = {campo for mapeado in INPUT_SCHEMAS.values() for campo in resolve(*mapeado).model_fields}
    assert not _NAO_SELECAO - campos, f"_NAO_SELECAO cita campos que nenhum schema tem: {_NAO_SELECAO - campos}"


# Prova do detector, em diretórios montados no tmp_path.

_AUXILIAR = '''
from tests._outro import conferir_de_fora

class ComumAoVivo:
    def test_herdado(self, scraper):
        scraper.metodo_herdado()

    def test_pela_funcao_do_modulo(self, scraper):
        conferir_na_base(scraper)

def conferir_na_base(scraper):
    scraper.metodo_da_funcao_da_base()

def conferir(scraper):
    conferir_por_dentro(scraper)

def conferir_por_dentro(scraper):
    scraper.metodo_da_funcao()
    conferir_de_fora(scraper)

def nao_importada(scraper):
    scraper.metodo_nao_importado()

def conferir_filtro(buscar, filtro):
    buscar(**{filtro: 1}, count_only=True)

def contar(scraper, **filtros):
    return scraper.contado(**filtros)
'''


def _detectar_chamadas(tmp_path: Path, **arquivos: str) -> set[tuple[str, str | None]]:
    (tmp_path / "_auxiliar.py").write_text(_AUXILIAR, encoding="utf-8")
    pasta = tmp_path / "sigla"
    pasta.mkdir()
    for nome, fonte in arquivos.items():
        (pasta / f"{nome}.py").write_text(fonte, encoding="utf-8")
    return chamadas_ao_vivo(pasta, raiz_testes=tmp_path)


def _detectar(tmp_path: Path, **arquivos: str) -> set[str]:
    return {metodo for metodo, _ in _detectar_chamadas(tmp_path, **arquivos)}


_MARCA = "@pytest.mark.integration\n"
_MARCADO = "import pytest\n" + _MARCA


@pytest.mark.parametrize(
    "fonte",
    [
        "import pytest\npytestmark = [pytest.mark.integration]\ndef test_a(s):\n    s.alvo()\n",
        "import pytest\npytestmark: list = [pytest.mark.integration]\ndef test_a(s):\n    s.alvo()\n",
        _MARCADO + "def test_a(s):\n    s.alvo()\n",
        _MARCADO + "class TestA:\n    def test_a(self, s):\n        s.alvo()\n",
        "import pytest\nclass TestA:\n    @pytest.mark.integration\n    def test_a(self, s):\n        s.alvo()\n",
        "import pytest\ndef dados(s):\n    return s.alvo()\n" + _MARCA
        + "def test_a(dados):\n    assert dados\n",
        ("import pytest\nclass TestA:\n    def dados(self, s):\n        return s.alvo()\n"
        "    @pytest.mark.integration\n    def test_a(self, dados):\n        assert dados\n"),
    ],
    ids=[
        "pytestmark", "pytestmark_anotado", "funcao_marcada", "classe_marcada", "metodo_marcado",
        "fixture_usada", "fixture_da_classe_sem_marca",
    ],
)
def test_detector_conta_o_codigo_ao_vivo(tmp_path, fonte):
    assert "alvo" in _detectar(tmp_path, test_a=fonte)


@pytest.mark.parametrize(
    "fonte",
    [
        'def test_a(s):\n    """Chama s.alvo()."""\n    s.outro()\n',
        _MARCADO + "def test_a(s):\n    metodo = s.alvo\n    s.outro()\n",
        "import pytest\ndef test_a(s):\n    s.alvo()\n@pytest.mark.integration\ndef test_b(s):\n    s.outro()\n",
        ("import pytest\ndef dados(s):\n    return s.alvo()\ndef test_a(dados):\n    assert dados\n"
        "@pytest.mark.integration\ndef test_b(s):\n    s.outro()\n"),
        ("import pytest\nclass TestA:\n    def test_a(self, s):\n        s.alvo()\n"
        "    @pytest.mark.integration\n    def test_b(self, s):\n        s.outro()\n"),
        _MARCADO + "@pytest.mark.xfail(reason='bloqueio permanente')\ndef test_a(s):\n    s.alvo()\n",
        ("import pytest\nBLOQUEIO = pytest.mark.xfail(strict=True)\n"
        "@pytest.mark.integration\n@BLOQUEIO\ndef test_a(s):\n    s.alvo()\n"),
        _MARCADO + "@pytest.mark.skip\nclass TestA:\n    def test_a(self, s):\n        s.alvo()\n",
        "import pytest\npytestmark = [pytest.mark.integration, pytest.mark.xfail]\ndef test_a(s):\n    s.alvo()\n",
    ],
    ids=[
        "docstring", "referencia_sem_chamada", "teste_offline", "fixture_so_do_offline",
        "metodo_offline_em_classe_mista", "xfail", "xfail_por_apelido", "classe_com_skip", "pytestmark_com_xfail",
    ],
)
def test_detector_ignora_o_codigo_que_nao_roda_ao_vivo(tmp_path, fonte):
    assert "alvo" not in _detectar(tmp_path, test_a=fonte)


def test_detector_nao_mistura_fixtures_de_mesmo_nome_entre_arquivos(tmp_path):
    """A fixture offline ``scraper`` de outro arquivo não é a que o teste ao vivo usa."""
    chamados = _detectar(
        tmp_path,
        test_a="import pytest\ndef scraper(s):\n    return s.outro()\n" + _MARCA
        + "def test_a(scraper):\n    assert scraper\n",
        test_b="def scraper(s):\n    return s.alvo()\ndef test_b(scraper):\n    assert scraper\n",
    )
    assert "alvo" not in chamados


def test_detector_segue_a_classe_base_auxiliar_e_a_fixture_do_conftest(tmp_path):
    chamados = _detectar(
        tmp_path,
        conftest="def scraper(s):\n    return s.metodo_da_fixture()\n",
        test_a=(
            "import pytest\nfrom tests._auxiliar import ComumAoVivo\n"
            "@pytest.mark.integration\nclass TestA(ComumAoVivo):\n    pass\n"
        ),
    )
    assert {"metodo_herdado", "metodo_da_fixture"} <= chamados


def test_detector_segue_as_funcoes_de_modulo_auxiliar(tmp_path):
    """A função de ``tests/_*.py`` conta quando o teste ao vivo a importa pelo nome ou herda a base que a chama.

    Também a que ela chama no próprio módulo ou importa de outro ``tests/_*.py``; a que o teste não importa nem a
    base chama não conta.
    """
    (tmp_path / "_outro.py").write_text("def conferir_de_fora(s):\n    s.metodo_de_outro_modulo()\n", encoding="utf-8")
    chamados = _detectar(
        tmp_path,
        test_a=(
            "import pytest\nfrom tests._auxiliar import ComumAoVivo, conferir\n"
            "@pytest.mark.integration\nclass TestA(ComumAoVivo):\n    pass\n"
            "@pytest.mark.integration\ndef test_b(s):\n    conferir(s)\n"
        ),
        test_c="import pytest\n@pytest.mark.integration\ndef test_c(s):\n    nao_importada(s)\n",
    )
    assert {"metodo_da_funcao_da_base", "metodo_da_funcao", "metodo_de_outro_modulo"} <= chamados
    assert "metodo_nao_importado" not in chamados


def test_detector_segue_o_metodo_e_o_filtro_passados_a_funcao(tmp_path):
    """O método ligado e o nome do filtro em texto, passados a uma função, contam quando ela os usa.

    O método ligado é ``partial(s.alvo, ...)``; o ``**filtros`` que a função recolhe e repassa também conta, como no
    ``self._contar(...)`` de uma classe.
    """
    chamadas = _detectar_chamadas(
        tmp_path,
        test_a=(
            "import pytest\nfrom functools import partial\nfrom tests._auxiliar import conferir_filtro, contar\n"
            "@pytest.mark.integration\nclass TestA:\n"
            "    @staticmethod\n    def _contar(s, **filtros):\n        return s.alvo(**filtros)\n"
            "    def test_a(self, s):\n"
            "        conferir_filtro(partial(s.alvo, 'termo', janela=1), 'relator')\n"
            "        self._contar(s, classe=2)\n"
            "        contar(s, orgao=3)\n"
        ),
        # O método ligado que ninguém chama e a referência sem ``partial`` seguem sem contar.
        test_b=(
            "import pytest\nfrom functools import partial\nfrom tests._auxiliar import conferir_filtro\n"
            + _MARCA
            + "def test_b(s):\n    partial(s.outro, relator=1)\n    conferir_filtro(s.outro, 'classe')\n"
        ),
    )
    assert {
        ("alvo", None), ("alvo", "janela"), ("alvo", "relator"), ("alvo", "count_only"), ("alvo", "classe"),
        ("contado", "orgao"),
    } <= chamadas
    assert not {("outro", None), ("outro", "relator"), ("outro", "classe")} & chamadas


def test_detector_conta_os_filtros_passados_ao_vivo(tmp_path):
    """O filtro conta pelo nome do argumento, também na chave literal de ``**{...}``; o do teste offline não."""
    chamadas = _detectar_chamadas(
        tmp_path,
        test_a=_MARCADO + "def test_a(s):\n    s.alvo(relator='X', **{'classe': 1}, **DATAS)\n"
        "def test_b(s):\n    s.alvo(orgao='Y')\n",
    )
    assert {("alvo", None), ("alvo", "relator"), ("alvo", "classe")} <= chamadas
    assert ("alvo", "orgao") not in chamadas


def test_filtro_de_selecao_e_o_campo_proprio_do_schema():
    """Os campos das classes compartilhadas (termo, datas, páginas) e os de ordem e tamanho não são filtro."""

    class InputFicticio(SearchBase, DataJulgamentoMixin):
        relator: str | None = None
        tamanho_pagina: int = 10

    assert _campos_de_selecao(InputFicticio) == ["relator"]
