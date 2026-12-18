"""Guarda do estado-alvo da integração: cada endpoint público tem teste ao vivo.

Endpoint público é o que a tabela de cobertura lista para o raspador
(``scripts/tabela_cobertura.py``): método de consulta de um raspador
registrado em ``jus.scraper()``, sem os auxiliares (``auth``, ``listar_classes``
e afins), sem as etapas ``*_download``/``*_parse`` e sem stub. Cada um precisa
ser chamado por algum teste ``integration`` de ``tests/<nome>/`` ou estar em
:data:`SEM_INTEGRACAO`, com o motivo. A regra está em ``docs/_dev/integracao.md`` >
**Estado-alvo da integração e definição de pronto**.

Cada filtro de seleção dos endpoints de busca também precisa de um teste ``integration`` que o passe por nome
(``scraper.cjsg(relator=...)``) ou estar em :data:`FILTROS_SEM_INTEGRACAO`, com o motivo: o filtro que o portal
ignora sem erro só aparece ao vivo (#1127). A regra está em ``docs/_dev/integracao.md`` > **Filtros de seleção**.

A leitura é pela árvore sintática, como em ``tests/test_codigo_morto.py``: conta
a chamada do método por atributo (``scraper.cjsg(...)``) dentro de um teste
marcado ``integration`` (no próprio teste, na classe ou no ``pytestmark`` do
módulo), dentro das fixtures e funções auxiliares que esse teste usa pelo nome
(do mesmo módulo, da mesma classe ou de um ``conftest.py`` do diretório) e
dentro das classes-base que ele herda dos módulos auxiliares da raiz de
``tests/`` (``tests/_cjsg_integracao.py``). Não contam o nome numa docstring, a
referência sem chamada, o teste offline e o teste desligado por ``xfail`` ou
``skip`` (na marca direta ou num apelido do módulo), que roda sem dar sinal de
regressão.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest
from pydantic import BaseModel

from juscraper.schemas import DataJulgamentoMixin, SearchBase
from tests._ast_do_pacote import Funcao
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


class _Modulo:
    """Um arquivo de teste: marcas do módulo, apelidos de marca e funções que não são teste."""

    def __init__(self, arquivo: Path) -> None:
        self.arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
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


def _testes_da_classe(
    classe: ast.ClassDef, marcas: set[str], modulo: _Modulo, auxiliares: dict[str, ast.ClassDef]
) -> Iterator[tuple[Funcao, _Escopo]]:
    """Testes ao vivo da classe e das bases auxiliares, cada um com o escopo de nomes que enxerga."""
    cadeia = [classe]
    for elo in cadeia:  # cresce enquanto anda: as bases auxiliares da base também entram
        cadeia += [auxiliares[b.id] for b in elo.bases if isinstance(b, ast.Name) and b.id in auxiliares]
    escopo: _Escopo = {nome: list(funcoes) for nome, funcoes in modulo.funcoes.items()}
    for elo in cadeia:
        _indexar(escopo, elo.body)
    marcas = marcas | modulo.marcas_de(classe.decorator_list)
    for elo in cadeia:
        for no in _testes_ao_vivo(elo.body, marcas, modulo):
            yield no, escopo


@cache
def _classes_auxiliares(raiz_testes: Path) -> dict[str, ast.ClassDef]:
    return {
        no.name: no
        for arquivo in sorted(raiz_testes.glob("_*.py"))
        for no in ast.parse(arquivo.read_text(encoding="utf-8")).body
        if isinstance(no, ast.ClassDef)
    }


def _argumentos_nomeados(chamada: ast.Call) -> Iterator[str]:
    """Nomes dos argumentos de ``chamada``: ``campo=...`` e as chaves literais de ``**{"campo": ...}``."""
    for argumento in chamada.keywords:
        if argumento.arg is not None:
            yield argumento.arg
        elif isinstance(argumento.value, ast.Dict):
            chaves = argumento.value.keys
            yield from (c.value for c in chaves if isinstance(c, ast.Constant) and isinstance(c.value, str))


def chamadas_ao_vivo(pasta: Path, raiz_testes: Path = TESTES) -> set[tuple[str, str | None]]:
    """``(método, argumento)`` das chamadas por atributo que os testes ``integration`` de ``pasta`` executam.

    Cada chamada entra como ``(método, None)`` e, para cada argumento nomeado, como ``(método, argumento)``.
    """
    auxiliares = _classes_auxiliares(raiz_testes)
    modulos = {arquivo: _Modulo(arquivo) for arquivo in sorted(pasta.rglob("*.py"))}
    pendentes: list[tuple[ast.AST, _Escopo]] = []
    for arquivo, modulo in modulos.items():
        # O módulo enxerga as próprias funções e as dos ``conftest.py`` do diretório dele para cima, até ``pasta``.
        diretorios = [d for d in [arquivo.parent, *arquivo.parent.parents] if d.is_relative_to(pasta)]
        for conftest in (modulos.get(d / "conftest.py") for d in diretorios):
            if conftest is not None and conftest is not modulo:
                for nome, funcoes in conftest.funcoes.items():
                    modulo.funcoes.setdefault(nome, []).extend(funcoes)
        for no in modulo.arvore.body:
            if isinstance(no, ast.ClassDef):
                pendentes += _testes_da_classe(no, modulo.marcas, modulo, auxiliares)
        pendentes += [(teste, modulo.funcoes) for teste in _testes_ao_vivo(modulo.arvore.body, modulo.marcas, modulo)]
    chamadas: set[tuple[str, str | None]] = set()
    vistos: set[ast.AST] = set()
    while pendentes:
        atual, escopo = pendentes.pop()
        if atual in vistos:
            continue
        vistos.add(atual)
        for filho in ast.walk(atual):
            if isinstance(filho, ast.Call) and isinstance(filho.func, ast.Attribute):
                chamadas.add((filho.func.attr, None))
                chamadas |= {(filho.func.attr, argumento) for argumento in _argumentos_nomeados(filho)}
        pendentes += [(funcao, escopo) for nome in _nomes_usados(atual) for funcao in escopo.get(nome, [])]
    return chamadas


def metodos_chamados_ao_vivo(pasta: Path, raiz_testes: Path = TESTES) -> set[str]:
    """Métodos chamados por atributo no código que os testes ``integration`` de ``pasta`` executam."""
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
        "ver docs/_dev/integracao.md > Estado-alvo da integração e definição de pronto."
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

_ESAJ = "eSAJ: a auditoria dos filtros do eSAJ é da sessão do #1121, que escreve os testes ao vivo deles"
_PDPJ = (
    "sem JUSCRAPER_PDPJ_TOKEN, a auditoria de 17/12/2026 não conferiu estes filtros ao vivo, e o teste ao vivo "
    "do PDPJ só roda com o token de quem roda"
)
_TJTO = (
    "conferido ao vivo em 17/12/2026 (#1127), mas o AWS WAF do TJTO bloqueia a 5ª requisição do mesmo IP, "
    "e a integração do TJTO já faz as 4 que cabem"
)
_CONFERIDO = (
    "conferido ao vivo na auditoria de 17/12/2026 (#1127): total com e sem o filtro e a página 1 contra a coluna; "
    "falta o teste ao vivo"
)
_SO_TOTAL = (
    "conferido ao vivo na auditoria de 17/12/2026 (#1127) só pelo total, porque a resposta não traz coluna para "
    "conferir as linhas; falta o teste ao vivo"
)
_IGNORADO = "o servidor ignora o filtro (#1127); remover ou deprecar é decisão pendente (P4)"

FILTROS_SEM_INTEGRACAO: dict[str, str] = {
    **dict.fromkeys(
        ("tjac.cjsg", "tjal.cjsg", "tjam.cjsg", "tjce.cjsg", "tjms.cjsg", "tjms.cjpg", "tjsp.cjsg", "tjsp.cjpg"), _ESAJ
    ),
    **dict.fromkeys(("pdpj.pesquisa", "pdpj.contar"), _PDPJ),
    **dict.fromkeys(("tjto.cjsg", "tjto.cjpg"), _TJTO),
    **dict.fromkeys(
        (
            "datajud.contar_processos.ano_ajuizamento",
            "datajud.contar_processos.assunto",
            "datajud.contar_processos.classe",
            "datajud.contar_processos.data_ajuizamento_fim",
            "datajud.contar_processos.data_ajuizamento_inicio",
            "datajud.contar_processos.movimentos_codigo",
            "datajud.contar_processos.numero_processo",
            "datajud.contar_processos.orgao_julgador",
            "datajud.contar_processos.tribunal",
            "datajud.listar_processos.ano_ajuizamento",
            "datajud.listar_processos.assunto",
            "datajud.listar_processos.classe",
            "datajud.listar_processos.data_ajuizamento_fim",
            "datajud.listar_processos.data_ajuizamento_inicio",
            "datajud.listar_processos.movimentos_codigo",
            "datajud.listar_processos.tribunal",
            "falcao.listar_decisoes.fase_processual",
            "falcao.listar_decisoes.orgao_julgador",
            "falcao.listar_decisoes.prioridade",
            "falcao.listar_decisoes.relator",
            "stf.contar_decisoes.base",
            "stf.contar_decisoes.buscar_em",
            "stf.listar_decisoes.base",
            "stf.listar_decisoes.buscar_em",
            "stm.cjsg.relator",
            "stm.cjsg.relator_acordao",
            "stm.cjsg.revisor",
            "stm.listar_processos.assunto",
            "stm.listar_processos.classe",
            "stm.listar_processos.conselho",
            "stm.listar_processos.situacao",
            "tjba.cjsg.classe",
            "tjba.cjsg.orgaos",
            "tjba.cjsg.segundo_grau",
            "tjba.cjsg.tipo_acordaos",
            "tjba.cjsg.turmas_recursais",
            "tjes.cjpg.assunto",
            "tjes.cjpg.classe",
            "tjes.cjpg.orgao_julgador",
            "tjes.cjpg.relator",
            "tjes.cjsg.assunto",
            "tjes.cjsg.classe",
            "tjes.cjsg.jurisdicao",
            "tjes.cjsg.orgao_julgador",
            "tjmg.cjsg.pesquisar_por",
            "tjmt.cjsg.relator",
            "tjmt.cjsg.tipo_consulta",
            "tjmt.cjsg.tipo_processo",
            "tjpa.cjsg.assunto",
            "tjpa.cjsg.classe",
            "tjpa.cjsg.orgao_julgador_colegiado",
            "tjpa.cjsg.origem",
            "tjpa.cjsg.relator",
            "tjpa.cjsg.tipo",
            "tjpi.cjsg.classe",
            "tjpi.cjsg.orgao",
            "tjpi.cjsg.relator",
            "tjrj.cjsg.competencia",
            "tjrj.cjsg.orgao_codigo",
            "tjrj.cjsg.origem",
            "tjrj.cjsg.tipo_acordao",
            "tjrj.cjsg.tipo_monocratica",
            "tjrn.cjsg.numero_processo",
            "tjro.cjsg.orgao_julgador",
            "tjro.cjsg.orgao_julgador_colegiado",
            "tjro.cjsg.relator",
            "tjro.cjsg.tipo",
            "tjrr.cjsg.orgao_julgador",
            "tjrs.cjsg.assunto",
            "tjrs.cjsg.classe",
            "tjrs.cjsg.orgao_julgador",
            "tjrs.cjsg.relator",
            "tjrs.cjsg.tipo_processo",
            "tjsc.cjsg.buscar_em",
            "tjsc.cjsg.processo",
            "trf3.cjsg.classe",
            "trf3.cjsg.ementa",
            "trf3.cjsg.numero_processo",
        ),
        _CONFERIDO,
    ),
    **dict.fromkeys(
        (
            "datajud.contar_processos.tipos_movimentacao",
            "datajud.listar_processos.tipos_movimentacao",
            "stm.listar_processos.cjm",
            "tjdft.cjsg.buscar_em",
            "tjdft.cjsg.espelho",
            "tjdft.cjsg.sinonimos",
            "tjmt.cjsg.thesaurus",
            "tjpb.cjsg.decisoes",
            "tjpb.cjsg.id_classe",
            "tjpb.cjsg.id_orgao_julgador",
            "tjpb.cjsg.id_origem",
            "tjpb.cjsg.id_relator",
            "trf3.cjsg.indexacao",
        ),
        _SO_TOTAL,
    ),
    **dict.fromkeys(
        (
            "tjba.cjsg.tipo_decisoes_monocraticas",
            "tjpa.cjsg.buscar_em",
            "tjpa.cjsg.query_type",
        ),
        _IGNORADO,
    ),
    **dict.fromkeys(
        ("datajud.contar_processos.query", "datajud.listar_processos.query"),
        "consulta crua do Elasticsearch, que vai como veio; não há campo do portal a conferir",
    ),
    "tjes.cjpg.jurisdicao": (
        "o core pje1g não tem o campo, e o valor vira busca no texto (#1127); deprecar e expor `comarca` "
        "é decisão pendente (P4)"
    ),
    **dict.fromkeys(
        ("tjpe.cjsg.assunto", "tjpe.cjsg.relator"),
        "a pesquisa do portal respondeu \"Nenhum documento encontrado\" a toda busca na auditoria (madrugada de "
        "17/12/2026 e manhã de 18/12/2026, quando a integração do TJPE também falhou inteira); filtro não conferido",
    ),
    "tjpr.cjsg.incluir_corte_idh": (
        "filtra no parse, sem ir ao portal; conferido ao vivo em 17/12/2026 (#1127); falta o teste ao vivo"
    ),
    "tjro.cjsg.classe": (
        "suspeito na auditoria de 17/12/2026 (#1127): 1.944 de 2.029 com o filtro, como se casasse uma palavra só; "
        "o WAF do TJRO impediu conferir a cauda"
    ),
    "tjro.cjsg.instancia": "o WAF do TJRO impediu conferir na auditoria de 17/12/2026 (#1127)",
    "tjro.cjsg.termo_exato": (
        "dá 0 resultados na auditoria de 17/12/2026 (#1127), sem diagnóstico: o WAF do TJRO impediu ler o formulário"
    ),
    "tjrr.cjsg.especie": (
        "o formulário do portal não tem mais o campo, e o servidor o ignora (#1127); decisão pendente (P4)"
    ),
}
"""Filtros de seleção sem teste ao vivo, com o motivo, por ``"<nome>.<método>.<filtro>"``.

A chave ``"<nome>.<método>"`` vale para todos os filtros do endpoint, também os que vierem: só para o motivo que vale
para qualquer filtro dele (eSAJ, PDPJ, TJTO). O filtro conferido segue nomeado um a um, para que o filtro novo reprove.
"""


def _e_busca(metodo: str, schema: type[BaseModel]) -> bool:
    return "paginas" in schema.model_fields or metodo.startswith("contar")


def _campos_de_selecao(schema: type[BaseModel]) -> list[str]:
    """Campos do schema fora das classes compartilhadas de ``juscraper.schemas`` (busca, datas, paginação)."""
    compartilhados = {
        campo
        for base in schema.__mro__[1:]
        if base.__module__.startswith("juscraper.schemas") and issubclass(base, BaseModel)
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
        "FILTROS_SEM_INTEGRACAO, com o motivo; ver docs/_dev/integracao.md > Filtros de seleção."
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
class ComumAoVivo:
    def test_herdado(self, scraper):
        scraper.metodo_herdado()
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
        "import pytest\nclass TestA:\n    def dados(self, s):\n        return s.alvo()\n"
        "    @pytest.mark.integration\n    def test_a(self, dados):\n        assert dados\n",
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
        "import pytest\ndef dados(s):\n    return s.alvo()\ndef test_a(dados):\n    assert dados\n"
        "@pytest.mark.integration\ndef test_b(s):\n    s.outro()\n",
        "import pytest\nclass TestA:\n    def test_a(self, s):\n        s.alvo()\n"
        "    @pytest.mark.integration\n    def test_b(self, s):\n        s.outro()\n",
        _MARCADO + "@pytest.mark.xfail(reason='bloqueio permanente')\ndef test_a(s):\n    s.alvo()\n",
        "import pytest\nBLOQUEIO = pytest.mark.xfail(strict=True)\n"
        "@pytest.mark.integration\n@BLOQUEIO\ndef test_a(s):\n    s.alvo()\n",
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
