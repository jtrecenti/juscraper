"""Gates de AST da matriz de falhas: os pontos que classificam, o ``except`` largo e a coleta parcial.

A tabela da matriz e o contrato em matriz (cada ponto roda o código real com cada amostra) ficam em
``tests/test_matriz_de_falhas.py``. Os gates:

- todo ``except`` que classifica está na tabela do contrato
  (:data:`~tests._matriz_de_falhas.PONTOS`), e toda entrada da tabela é um ``except`` que classifica;
- o ``except`` largo (``Exception``, ``BaseException``,
  ``ImportError``, ``requests.RequestException``) que não repassa sempre
  chama a classificação com a exceção capturada, salvo as
  :data:`EXCECOES_JUSTIFICADAS`;
- a coleta parcial: a cadeia do ``ColetaParcialError`` só por
  ``causa_original``, a nota das falhas anteriores só por
  ``anotar_falhas_anteriores`` e o harness sem função que só levanta a amostra.
"""
from __future__ import annotations

import ast
import importlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import requests

from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from tests._ast_do_pacote import (
    RAIZ_TESTES,
    Funcao,
    arvore_do_teste,
    arvores_do_pacote,
    getattr_de,
    nome_chamado,
    nome_de,
    nos_com_escopo,
    nos_da_arvore,
)
from tests._matriz_de_falhas import HARNESSES, PONTOS

CLASSIFICADORES = frozenset({"destino_da_falha", "falha_propaga", "falha_vira_linha", "repetir_resolve"})
"""As funções de ``core/failures.py`` que decidem pelo tipo; as que as chamam com um parâmetro contam também."""

CAPTURA_POR_ITEM = "capturar_falha_do_item"
"""O gerenciador de contexto de ``core/failures.py`` que faz o ``except`` por item e classifica pelo motivo."""

LARGOS: tuple[type[BaseException], ...] = (BaseException, Exception, ImportError, requests.RequestException)
"""As bases que, capturadas, pegam uma falha que propaga ou encerra (o 401, o ``ImportError``, o bloqueio).

O ``except OSError`` do disco e o ``except requests.HTTPError`` que trata um
status (o 404 de ausência, o 401 do captcha do TJMG) ficam fora: o primeiro
envolve a escrita e a leitura de arquivo, e o segundo passa pelo ``e_status``,
que tem gate próprio (``tests/test_falhas_fonte_unica.py``).
"""

EXCECOES_JUSTIFICADAS: dict[str, str] = {
    "aggregators/_pdpj_sso/login.py:_navegar": (
        "o erro do Playwright na abertura da consulta: sobe, salvo a classe tolerada passada por quem chama"
    ),
    "aggregators/_pdpj_sso/renovacao.py:renovar": (
        "a falha de rede do SSO vira SsoPdpjIndisponivelError, que propaga como falha de autenticação"
    ),
    "aggregators/_pdpj_sso/renovacao.py:revogar": (
        "a falha de rede do SSO no logout vira SsoPdpjIndisponivelError, que propaga do sair()"
    ),
    "aggregators/_pdpj_sso/offline.py:pedir_token_offline": (
        "a falha de rede do SSO vira TokenOfflineError, que o auth_govbr(manter_login=True) troca por aviso, "
        "porque o login do portal já deu certo"
    ),
    "core/exceptions.py:importando_extra": "traduz o ImportError do extra em ExtraAusenteError, que propaga",
    "utils/varios_tribunais.py:cjsg_em_varios": (
        "jus.cjsg: cada tribunal é um portal à parte, e a falha de um (também a que a matriz propaga ou encerra, "
        "como o extra ausente e o bloqueio anti-bot) não vale para os outros; todas sobem juntas no "
        "ColetaParcialError do fim, com o parcial"
    ),
    "utils/varios_tribunais.py:_parcial": (
        "jus.cjsg: a leitura do parcial de um tribunal que falha vira nota no erro dele e tabela vazia, para não "
        "levar as tabelas dos outros tribunais"
    ),
    "core/exceptions.py:ColetaParcialError._atributos_para_pickle": (
        "a cópia do pickle guarda a falha da leitura e a relança no acesso a .resultado"
    ),
    "core/failures.py:FalhaDoItem.__exit__": (
        "o gerenciador de contexto da captura por item: o motivo sai de motivo_do_item, que levanta a que propaga"
    ),
    "core/thread_interrompivel.py:_Pedido.rodar": (
        "o worker guarda qualquer erro, que a thread de quem chamou relança como veio"
    ),
    "core/tls.py:tls_navegador_disponivel": (
        "só pergunta se o extra carrega, para seguir sem ele; não é falha de pedido"
    ),
}
"""``except`` largos que não repassam sempre nem classificam, cada um com o motivo."""


# ---------------------------------------------------------------------------
# AST: os pontos que classificam e o gate do except largo
# ---------------------------------------------------------------------------


def _chamadas_com(no: ast.AST, variaveis: set[str]) -> set[str]:
    """Funções que recebem alguma das variáveis como argumento posicional."""
    return {
        nome for filho in ast.walk(no)
        if isinstance(filho, ast.Call) and (nome := nome_chamado(filho)) is not None
        and any(isinstance(arg, ast.Name) and arg.id in variaveis for arg in filho.args)
    }


def _chamadas_com_parametro(arvores: Mapping[str, ast.Module]) -> dict[str, set[str]]:
    """Por função, os nomes que ela chama passando um parâmetro dela (todas as de mesmo nome)."""
    chamadas: dict[str, set[str]] = {}
    for arvore in arvores.values():
        for no in nos_da_arvore(arvore):
            if isinstance(no, Funcao):
                args = no.args
                parametros = {a.arg for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]}
                chamadas.setdefault(no.name, set()).update(_chamadas_com(no, parametros))
    return chamadas


def _classificadores(chamadas: Mapping[str, set[str]]) -> set[str]:
    """Inclui quem repassa o parâmetro a um classificador, até o ponto fixo."""
    nomes = set(CLASSIFICADORES)
    while novos := {nome for nome, destinos in chamadas.items() if destinos & nomes} - nomes:
        nomes.update(novos)
    return nomes


def _capturados(handler: ast.ExceptHandler, namespace: Mapping[str, Any]) -> tuple[type[BaseException], ...]:
    """As classes que o ``except`` captura; vazio quando o nome não se resolve no módulo (variável local)."""
    if handler.type is None:
        return (BaseException,)
    try:
        valor = eval(compile(ast.Expression(handler.type), "<except>", "eval"), dict(namespace))
    except (NameError, AttributeError):
        return ()
    return valor if isinstance(valor, tuple) else (valor,)


def _repassa_sempre(handler: ast.ExceptHandler) -> bool:
    """Se o ``except`` termina em ``raise`` da própria exceção e não sai antes (cleanup, ``add_note``)."""
    ultimo = handler.body[-1]
    relanca = isinstance(ultimo, ast.Raise) and (
        ultimo.exc is None or (isinstance(ultimo.exc, ast.Name) and ultimo.exc.id == handler.name)
    )
    saidas = (ast.Return, ast.Continue, ast.Break)
    corpo = ast.Module(body=handler.body, type_ignores=[])
    return relanca and not any(isinstance(no, saidas) for no in ast.walk(corpo))


def test_todo_ponto_que_classifica_esta_no_contrato(capturas):
    """O ``except`` que classifica entra em :data:`PONTOS` com um harness; a entrada sem ``except`` sai."""
    assert capturas.classificam == set(PONTOS), (
        "o except que classifica a falha pela matriz entra em PONTOS (tests/_pontos_de_falha_*.py) com um harness, "
        "e a entrada de PONTOS sem except que classifica sai"
    )
    assert len(PONTOS) == sum(len(modulo.PONTOS) for modulo in HARNESSES), "ponto repetido entre módulos"


def test_except_largo_classifica_ou_repassa(capturas):
    """O ``except`` largo que não repassa sempre chama ``destino_da_falha``, ``falha_propaga`` ou ``repetir_resolve``.

    Sem isso, a tupla local (``except (ImportError, ValueError)``) ou o
    ``except Exception`` que vira linha decide o destino por conta própria, e
    as listas de cada lugar divergem (o 401 que virava linha num lote e
    propagava no outro).
    """
    assert capturas.largos == set(EXCECOES_JUSTIFICADAS), (
        "except largo que não repassa sempre deve chamar destino_da_falha, falha_propaga, falha_vira_linha ou "
        "repetir_resolve com a exceção capturada; a exceção deliberada entra em EXCECOES_JUSTIFICADAS, com o motivo"
    )


def test_gate_do_except_largo_ve_cada_forma():
    """Prova de mutação: a tupla local e o ``except Exception`` que vira linha reprovam; o cleanup e o filtro passam."""
    codigo = '''
def tupla_local():
    try:
        pedir()
    except (ImportError, ValueError) as exc:
        return None

def vira_linha():
    try:
        pedir()
    except Exception as exc:
        return {"motivo": str(exc)}

def traduz():
    try:
        pedir()
    except requests.RequestException as exc:
        raise RuntimeError("caiu") from exc

def filtra():
    try:
        pedir()
    except Exception as exc:
        if falha_propaga(exc):
            raise
        return None

def limpa():
    try:
        pedir()
    except BaseException:
        fechar()
        raise

def estreito():
    try:
        pedir()
    except ValueError:
        return None

def com_captura():
    with capturar_falha_do_item() as falha:
        pedir()
'''
    arvores = {"x.py": ast.parse(codigo)}
    namespace = {"requests": requests, "__builtins__": __builtins__}
    reprovados = {"x.py:tupla_local", "x.py:vira_linha", "x.py:traduz"}
    resultado = _capturas(arvores, {"x.py": namespace})
    assert resultado.largos == reprovados
    assert resultado.classificam == {"x.py:filtra", "x.py:com_captura"}


# ---------------------------------------------------------------------------
# O except estreito que engole a coleta parcial ou a página inesperada
# ---------------------------------------------------------------------------

ENGOLIDOS: tuple[type[BaseException], ...] = (ColetaParcialError, PaginaInesperadaError)
"""As falhas que herdam de uma base estreita: ``RuntimeError`` (as duas) e ``ValueError`` (a página)."""

ENGOLE_JUSTIFICADO: dict[str, str] = {
    "aggregators/_pdpj_sso/cache.py:carregar_credencial_cache": (
        "lê o JSON do cache de credencial; o código chamado só monta o caminho"
    ),
    "courts/_esaj/cjpg_passadas.py:PassadasDoCjpg._abrir": (
        "a página 1 de uma nova passada que não é lida faz a passada não contar; a seguinte tenta de novo, "
        "a primeira já está na pasta, e o aviso das decisões que faltam cobra a diferença"
    ),
    "courts/stm/schemas.py:InputListarSessoesSTM._converter_datas": "validação de datas da entrada, antes de pedir",
    "utils/varios_tribunais.py:_conferir_nos_schemas": (
        "validação da chamada de jus.cjsg pelo schema de cada tribunal, antes de qualquer pedido"
    ),
}
"""``except`` estreitos que capturam uma base de :data:`ENGOLIDOS` em volta de código do pacote, com o motivo."""


def _nome_do_pacote(chamada: ast.Call) -> str | None:
    """O nome da função chamada pelo nome ou por ``self``/``cls``; ``None`` para método de outro objeto."""
    funcao = chamada.func
    de_outro_objeto = isinstance(funcao, ast.Attribute) and nome_de(funcao.value) not in {"self", "cls"}
    return None if de_outro_objeto else nome_de(funcao)


def _base_estreita_de_engolido(tipos: tuple[type[BaseException], ...]) -> bool:
    """Se algum tipo capturado é base de :data:`ENGOLIDOS` sem ser uma delas nem base larga (``Exception``)."""
    return any(
        issubclass(engolido, tipo) and not issubclass(tipo, engolido) and tipo not in LARGOS
        for tipo in tipos for engolido in ENGOLIDOS
    )


class _Capturas(NamedTuple):
    classificam: set[str]
    largos: set[str]
    estreitos: set[str]


def _capturas(arvores: Mapping[str, ast.Module], namespaces: Mapping[str, Mapping[str, Any]]) -> _Capturas:
    """Classifica cada captura uma vez, com a mesma regra para os três contratos."""
    chamadas = _chamadas_com_parametro(arvores)
    nomes = _classificadores(chamadas)
    resultado = _Capturas(set(), set(), set())
    for modulo, arvore in arvores.items():
        for escopo, no, _funcao in nos_com_escopo(arvore):
            ponto = f"{modulo}:{escopo}"
            # ``with capturar_falha_do_item()`` é o ``except`` de captura por item, escrito uma vez em
            # ``FalhaDoItem.__exit__``: o ``with`` conta como o ponto que classifica.
            if isinstance(no, ast.With) and any(
                isinstance(item.context_expr, ast.Call) and nome_chamado(item.context_expr) == CAPTURA_POR_ITEM
                for item in no.items
            ):
                resultado.classificam.add(ponto)
            if not isinstance(no, ast.Try | ast.TryStar):
                continue
            for handler in no.handlers:
                corpo = ast.Module(body=handler.body, type_ignores=[])
                if handler.name and _chamadas_com(corpo, {handler.name}) & nomes:
                    resultado.classificam.add(ponto)
                    continue
                if _repassa_sempre(handler):
                    continue
                tipos = _capturados(handler, namespaces[modulo])
                if any(tipo in LARGOS for tipo in tipos):
                    resultado.largos.add(ponto)
                # Só o pacote levanta as duas falhas. Conversões como int() ficam fora.
                if _base_estreita_de_engolido(tipos) and any(
                    isinstance(filho, ast.Call) and _nome_do_pacote(filho) in chamadas
                    for filho in ast.walk(ast.Module(body=no.body, type_ignores=[]))
                ):
                    resultado.estreitos.add(ponto)
    return resultado


class _NamespacesDoPacote(Mapping[str, Mapping[str, Any]]):
    """Importa o módulo de ``src/juscraper`` só quando um ``except`` dele precisa resolver o tipo."""

    def __init__(self, modulos: Mapping[str, ast.Module]) -> None:
        self._modulos = modulos
        self._cache: dict[str, Mapping[str, Any]] = {}

    def __getitem__(self, modulo: str) -> Mapping[str, Any]:
        if modulo not in self._cache:
            self._cache[modulo] = vars(
                importlib.import_module("juscraper." + modulo.removesuffix(".py").replace("/", "."))
            )
        return self._cache[modulo]

    def __iter__(self):
        return iter(self._modulos)

    def __len__(self) -> int:
        return len(self._modulos)


@pytest.fixture(scope="module")
def capturas() -> _Capturas:
    arvores = arvores_do_pacote()
    return _capturas(arvores, _NamespacesDoPacote(arvores))


def test_except_estreito_nao_engole_coleta_parcial_nem_pagina_inesperada(capturas):
    """O ``except RuntimeError``/``ValueError`` em volta de código do pacote classifica, repassa ou é justificado.

    ``ColetaParcialError`` herda de ``RuntimeError``, e ``PaginaInesperadaError``
    de ``ValueError`` e ``RuntimeError``: o ``except`` estreito que trata outra
    falha (a tabela ausente do TJRR) as engoliria em silêncio.
    """
    assert capturas.estreitos == set(ENGOLE_JUSTIFICADO), (
        "except RuntimeError/ValueError em volta de código do pacote engole ColetaParcialError e "
        "PaginaInesperadaError: "
        "classifique pela matriz, repasse, ou justifique em ENGOLE_JUSTIFICADO"
    )


def test_gate_do_except_estreito_ve_cada_forma():
    """Prova de mutação: o ``except RuntimeError`` em volta do pacote reprova; a conversão e o filtro passam."""
    codigo = '''
def ler_tabela():
    pass

def engole():
    try:
        ler_tabela()
    except RuntimeError:
        return None

def converte():
    try:
        int("x")
    except ValueError:
        return None

def so_a_pagina():
    try:
        ler_tabela()
    except PaginaInesperadaError:
        return None

def repassa():
    try:
        ler_tabela()
    except ValueError as exc:
        exc.add_note("nota")
        raise
'''
    arvores = {"x.py": ast.parse(codigo)}
    namespace = {"PaginaInesperadaError": PaginaInesperadaError, "__builtins__": __builtins__}
    assert _capturas(arvores, {"x.py": namespace}).estreitos == {"x.py:engole"}


# ---------------------------------------------------------------------------
# A cadeia do ColetaParcialError só por causa_original
# ---------------------------------------------------------------------------

LEITURAS_DE_CAUSE_JUSTIFICADAS: dict[str, str] = {
    "core/exceptions.py:causa_original": "a leitura da cadeia que as outras usam",
    "core/exceptions.py:_RecriaSemInit.__reduce__": "a cópia do pickle leva a cadeia como veio, sem lê-la",
    "courts/_esaj/falhas_processo.py:motivo_do_processo": (
        "o último erro de TentativasEsgotadasError, que não é ColetaParcialError nem entra numa cadeia de parciais"
    ),
}
"""Leituras de ``__cause__`` em ``src/`` fora de :func:`~juscraper.core.exceptions.causa_original`, com o motivo."""


def leituras_de_cause(arvores: Mapping[str, ast.Module]) -> set[str]:
    """``modulo:escopo`` de cada leitura de ``__cause__`` (``x.__cause__`` ou ``getattr(x, "__cause__")``).

    O tipo do objeto lido não se resolve pela AST; por isso o gate reprova
    toda leitura, e a que não é de ``ColetaParcialError`` entra na lista
    justificada. A gravação (``erro.__cause__ = causa``) passa.
    """
    achados = set()
    for modulo, arvore in arvores.items():
        for escopo, no, _funcao in nos_com_escopo(arvore):
            lido = isinstance(no, ast.Attribute) and no.attr == "__cause__" and isinstance(no.ctx, ast.Load)
            if lido or getattr_de(no, "__cause__") is not None:
                achados.add(f"{modulo}:{escopo}")
    return achados


def test_cadeia_do_parcial_so_por_causa_original():
    """A falha original de um ``ColetaParcialError`` sai de ``causa_original``, nunca de ``erro.__cause__``.

    O parcial de uma etapa que vira o de outra (o alias do
    DataJud, a pasta do Falcão, a janela do auto-chunk) tem outro parcial no
    ``__cause__``, e o parcial sem ``__cause__`` guarda a falha em
    ``falhas[0]``: a leitura de um nível só não acha o bloqueio nem a página
    reprovada (``juntar_janelas`` e ``BuscaNoCheckpoint.descartar_reprovada``,
    até o PR do fechamento da área).
    """
    achados = leituras_de_cause(arvores_do_pacote())
    assert achados == set(LEITURAS_DE_CAUSE_JUSTIFICADAS), (
        "a falha original de um ColetaParcialError se lê por core.exceptions.causa_original, e não por __cause__; "
        "a leitura de outro erro entra em LEITURAS_DE_CAUSE_JUSTIFICADAS"
    )


def test_gate_da_cadeia_ve_cada_forma():
    """Prova de mutação: a leitura de um nível e o ``getattr`` reprovam; a gravação e ``causa_original`` passam."""
    codigo = '''
def um_nivel(erro):
    return erro.__cause__ if isinstance(erro, ColetaParcialError) else erro

def por_getattr(erro):
    return getattr(erro, "__cause__", None)

def grava(erro, causa):
    erro.__cause__ = causa

def pela_cadeia(erro):
    return causa_original(erro)
'''
    assert leituras_de_cause({"x.py": ast.parse(codigo)}) == {"x.py:um_nivel", "x.py:por_getattr"}


# ---------------------------------------------------------------------------
# Os harnesses do contrato em matriz
# ---------------------------------------------------------------------------

def funcoes_que_so_levantam(arvores: Mapping[str, ast.Module]) -> set[str]:
    """``modulo:nome`` de cada função cujo corpo, fora a docstring, é só ``raise <nome>``: o caso de ``levantar``."""
    achados = set()
    for modulo, arvore in arvores.items():
        for no in ast.walk(arvore):  # árvores dos harnesses e da prova, fora do cache de ``nos_da_arvore``
            if not isinstance(no, Funcao):
                continue
            corpo = no.body[1:] if ast.get_docstring(no) is not None else no.body
            if len(corpo) == 1 and isinstance(corpo[0], ast.Raise) and isinstance(corpo[0].exc, ast.Name):
                achados.add(f"{modulo}:{no.name}")
    return achados


def test_harness_usa_levantar_em_vez_de_funcao_que_so_levanta():
    """O pedido ou o parse trocado que só levanta a amostra é ``levantar(exc)`` (``tests/_amostras_de_falha.py``)."""
    arvores = {
        Path(modulo.__file__ or "").name: arvore_do_teste(
            Path(modulo.__file__ or "").resolve().relative_to(RAIZ_TESTES).as_posix()
        )
        for modulo in HARNESSES
    }
    assert sorted(funcoes_que_so_levantam(arvores)) == [], (
        "no harness, o pedido ou o parse trocado que só levanta a amostra é levantar(exc), "
        "de tests/_amostras_de_falha.py"
    )


def test_gate_do_harness_ve_cada_forma():
    """Prova de mutação: a função que só levanta reprova, com ou sem docstring; a condicional passa."""
    codigo = '''
def pedir():
    raise exc

def gravar(_conteudo, _destino):
    """Grava."""
    raise exc

def buscar(pagina):
    if pagina == 2:
        raise exc
    return {}
'''
    assert funcoes_que_so_levantam({"x.py": ast.parse(codigo)}) == {"x.py:pedir", "x.py:gravar"}


# ---------------------------------------------------------------------------
# A nota das falhas anteriores ao erro que interrompe o lote
# ---------------------------------------------------------------------------


def _inicio_do_texto(no: ast.AST) -> str | None:
    """O começo literal de um texto (``"..."``, f-string, soma de textos); ``None`` se não começa por literal."""
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return no.value
    if isinstance(no, ast.JoinedStr) and no.values:
        return _inicio_do_texto(no.values[0])
    if isinstance(no, ast.BinOp) and isinstance(no.op, ast.Add):
        return _inicio_do_texto(no.left)
    return None


def notas_de_falhas_anteriores_a_mao(arvores: Mapping[str, ast.Module]) -> set[str]:
    """``modulo:escopo`` de cada ``add_note`` com texto que começa por "Antes ": a nota que só o helper monta."""
    achados = set()
    for modulo, arvore in arvores.items():
        for escopo, no, _funcao in nos_com_escopo(arvore):
            if isinstance(no, ast.Call) and nome_chamado(no) == "add_note" and no.args:
                inicio = _inicio_do_texto(no.args[0])
                if inicio is not None and inicio.startswith("Antes "):
                    achados.add(f"{modulo}:{escopo}")
    return achados


def test_nota_das_falhas_anteriores_so_pelo_helper():
    """A nota "Antes do 401, ..." sai só de ``anotar_falhas_anteriores``, com o mesmo resumo em todo lote.

    Até o fechamento da área, o DataJud ``listar_processos`` a montava à mão
    ("Antes do 401: " e o texto inteiro de cada parcial), e o SSO do PJe tinha
    uma cópia do helper.
    """
    achados = notas_de_falhas_anteriores_a_mao(arvores_do_pacote())
    assert sorted(achados) == ["core/failures.py:anotar_falhas_anteriores"], (
        "a nota \"Antes ...\" das falhas anteriores sai só de core/failures.py::anotar_falhas_anteriores"
    )


def test_gate_da_nota_ve_cada_forma():
    """Prova de mutação: a nota à mão reprova em literal, f-string e soma; a nota de outro texto passa."""
    codigo = '''
def soma(exc, textos):
    exc.add_note("Antes do 401: " + "; ".join(textos))

def formatada(exc, resumo):
    exc.add_note(f"Antes da falha do SSO, {resumo}")

def outra(exc, pasta):
    exc.add_note(f"Os arquivos ficaram em {pasta}.")
'''
    assert notas_de_falhas_anteriores_a_mao({"x.py": ast.parse(codigo)}) == {"x.py:soma", "x.py:formatada"}
