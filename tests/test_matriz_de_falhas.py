"""Matriz de falhas: a decisão pelo tipo da exceção sai só de ``core/failures.py``, e cada ponto a segue.

Regra e tabela em ``CONTRIBUTING.md`` > **Falhas HTTP, falhas por linha e
coleta parcial** > **Matriz de falhas**. As guardas:

- a tabela do ``CONTRIBUTING.md`` é lida e conferida contra
  :func:`~juscraper.core.failures.destino_da_falha` e
  :func:`~juscraper.core.failures.repetir_resolve`, com uma amostra de cada
  classe (``tests/_amostras_de_falha.py``);
- contrato em matriz: cada ponto que classifica roda o código real com cada
  amostra, e o esperado sai das duas funções, nunca escrito à mão por ponto
  (os harnesses ficam em ``tests/_pontos_de_falha_*.py``);
- AST: todo ``except`` que classifica está na tabela do contrato
  (:data:`PONTOS`), e toda entrada da tabela é um ``except`` que classifica;
- gate de AST: o ``except`` largo (``Exception``, ``BaseException``,
  ``ImportError``, ``requests.RequestException``) que não repassa sempre
  chama a classificação com a exceção capturada, salvo as
  :data:`EXCECOES_JUSTIFICADAS`.
"""
from __future__ import annotations

import ast
import functools
import importlib
import re
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
import requests

from juscraper.core import failures
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.core.failures import (
    MOTIVOS_QUE_ENCERRAM,
    Destino,
    destino_da_falha,
    motivo_falha_ou_inesperada,
    repetir_resolve,
)
from juscraper.core.pecas import PecasEncerradasError
from juscraper.courts._esaj.prazos import falha_de_transporte_passageira
from juscraper.courts.tjsp._tentativas import falha_passageira
from tests import _pontos_de_falha_agregadores, _pontos_de_falha_core, _pontos_de_falha_tribunais
from tests._amostras_de_falha import AMOSTRAS, Ponto, amostra
from tests._ast_do_pacote import arvores_do_pacote, nos_com_escopo, nos_da_arvore

CONTRIBUTING = Path(__file__).resolve().parents[1] / "CONTRIBUTING.md"

PONTOS: dict[str, Ponto] = {
    **_pontos_de_falha_core.PONTOS,
    **_pontos_de_falha_agregadores.PONTOS,
    **_pontos_de_falha_tribunais.PONTOS,
}
"""Cada ``except`` que classifica (``"<módulo>:<função qualificada>"``) e o harness dele."""

CLASSIFICADORES = frozenset(
    {"destino_da_falha", "falha_propaga", "falha_vira_linha", "repetir_resolve", "motivo_do_item"}
)
"""As funções de ``core/failures.py`` que decidem pelo tipo; as que as chamam com um parâmetro contam também.

``motivo_do_item`` entraria pelo ponto fixo de :func:`classificadores` (chama
``falha_propaga`` com o parâmetro); fica aqui por ser o ``except`` de item
que a regra recomenda.
"""

LARGOS: tuple[type[BaseException], ...] = (BaseException, Exception, ImportError, requests.RequestException)
"""As bases que, capturadas, pegam uma falha que propaga ou encerra (o 401, o ``ImportError``, o bloqueio).

O ``except OSError`` do disco e o ``except requests.HTTPError`` que trata um
status (o 404 de ausência, o 401 do captcha do TJMG) ficam fora: o primeiro
envolve a escrita e a leitura de arquivo, e o segundo passa pelo ``e_status``,
que tem gate próprio (``tests/test_falhas_fonte_unica.py``).
"""

EXCECOES_JUSTIFICADAS: dict[str, str] = {
    "aggregators/_pdpj_sso/login.py:obter_credencial_govbr.trabalhar": (
        "a thread do login guarda qualquer erro, que a thread de quem chamou relança como veio"
    ),
    "aggregators/_pdpj_sso/login.py:_navegar": (
        "o erro do Playwright na abertura da consulta: sobe, salvo a classe tolerada passada por quem chama"
    ),
    "aggregators/_pdpj_sso/renovacao.py:renovar": (
        "a falha de rede do SSO vira SsoPdpjIndisponivelError, que propaga como falha de autenticação"
    ),
    "aggregators/jusbr/client.py:JusbrScraper.auth_firefox": "fora da área (#386): lê o token do Firefox local",
    "core/exceptions.py:importando_extra": "traduz o ImportError do extra em ExtraAusenteError, que propaga",
    "core/exceptions.py:ColetaParcialError.__reduce__": (
        "a cópia do pickle guarda a falha da leitura e a relança no acesso a .resultado"
    ),
    "core/tls_navegador.py:tls_navegador_disponivel": (
        "só pergunta se o extra carrega, para seguir sem ele; não é falha de pedido"
    ),
}
"""``except`` largos que não repassam sempre nem classificam, cada um com o motivo."""


# ---------------------------------------------------------------------------
# A tabela do CONTRIBUTING
# ---------------------------------------------------------------------------

_DESTINOS = {"propaga": Destino.PROPAGA, "encerra": Destino.ENCERRA, "linha": Destino.LINHA}
_REPETIR = {"sim": True, "não": False}


def _linhas_da_matriz() -> list[tuple[list[str], str, str]]:
    """``(classes, destino, repetir)`` de cada linha da tabela de **Matriz de falhas**, como escritas."""
    texto = CONTRIBUTING.read_text(encoding="utf-8")
    secao = texto.split("### Matriz de falhas", 1)[1]
    linhas: list[tuple[list[str], str, str]] = []
    for linha in secao.splitlines():
        if not linha.startswith("|"):
            if linhas:
                break
            continue
        celulas = [c.strip() for c in linha.strip("|").split("|")]
        if celulas[0] in {"Classe", ""} or set(celulas[0]) <= {"-", " "}:
            continue
        linhas.append((re.findall(r"`([^`]+)`", celulas[0]), celulas[1], celulas[2]))
    return linhas


def _primeira_palavra(celula: str) -> str:
    return celula.split(maxsplit=1)[0].strip(".,;:").lower()


def test_tabela_do_contributing_cobre_cada_amostra_uma_vez():
    classes = [nome for nomes, _, _ in _linhas_da_matriz() for nome in nomes]
    assert sorted(classes) == sorted(AMOSTRAS)


@pytest.mark.parametrize("linha", _linhas_da_matriz(), ids=lambda linha: ", ".join(linha[0]))
def test_tabela_do_contributing_e_a_do_codigo(linha):
    """Cada linha da tabela vale para a amostra de cada classe dela: o destino e se repetir resolve."""
    nomes, destino, repetir = linha
    for nome in nomes:
        exc = amostra(nome)
        assert destino_da_falha(exc) is _DESTINOS[_primeira_palavra(destino)], nome
        assert repetir_resolve(exc) is _REPETIR[_primeira_palavra(repetir)], nome


def test_motivo_de_quem_encerra_encerra_o_lote():
    """Os motivos das classes de ``Destino.ENCERRA`` encerram o lote, menos o das peças encerradas."""
    for nome in AMOSTRAS:
        exc = amostra(nome)
        if destino_da_falha(exc) is not Destino.ENCERRA:
            continue
        encerra = motivo_falha_ou_inesperada(exc) in MOTIVOS_QUE_ENCERRAM
        assert encerra is not isinstance(exc, PecasEncerradasError), nome


@pytest.mark.parametrize("regra", [falha_passageira, falha_de_transporte_passageira])
def test_tentativa_imediata_e_subconjunto_de_repetir_resolve(regra):
    """A nova tentativa imediata (D5) só aceita o que :func:`repetir_resolve` aceita e não propaga."""
    for nome in AMOSTRAS:
        exc = amostra(nome)
        if regra(exc):
            assert repetir_resolve(exc), nome
            assert destino_da_falha(exc) is not Destino.PROPAGA, nome


# ---------------------------------------------------------------------------
# Contrato em matriz
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("nome", list(AMOSTRAS))
@pytest.mark.parametrize("ponto", sorted(PONTOS))
def test_cada_ponto_segue_a_matriz(ponto, nome, request, monkeypatch):
    """O ponto ``ponto`` com a amostra ``nome`` faz o que o destino e o "repetir resolve" dela mandam."""
    esperado = PONTOS[ponto].esperado(amostra(nome))
    observado = PONTOS[ponto].rodar(amostra(nome), request, monkeypatch)
    if isinstance(esperado, str):
        assert observado == esperado
    else:
        assert observado in esperado


def test_destino_trocado_num_ponto_reprova_a_matriz(request, monkeypatch):
    """Prova de mutação: o ``consultar_processo`` que deixa de propagar o ``ImportError`` reprova o contrato."""
    ponto = PONTOS["core/failures.py:consultar_processo"]
    monkeypatch.setattr(failures, "falha_propaga", lambda _exc: False)
    exc = amostra("ImportError")
    assert ponto.rodar(exc, request, monkeypatch) != ponto.esperado(amostra("ImportError"))


# ---------------------------------------------------------------------------
# AST: os pontos que classificam e o gate do except largo
# ---------------------------------------------------------------------------


def _nome_chamado(chamada: ast.Call) -> str | None:
    funcao = chamada.func
    if isinstance(funcao, ast.Name):
        return funcao.id
    if isinstance(funcao, ast.Attribute):
        return funcao.attr
    return None


def _parametros(funcao: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    argumentos = funcao.args
    return {a.arg for a in [*argumentos.posonlyargs, *argumentos.args, *argumentos.kwonlyargs]}


def _chama_com(no: ast.AST, nomes: frozenset[str], variaveis: set[str]) -> bool:
    """Se ``no`` chama uma função de ``nomes`` passando, na posição, uma das ``variaveis``."""
    return any(
        isinstance(filho, ast.Call)
        and _nome_chamado(filho) in nomes
        and any(isinstance(arg, ast.Name) and arg.id in variaveis for arg in filho.args)
        for filho in ast.walk(no)
    )


def _chamadas_com_parametro(arvores: Mapping[str, ast.Module]) -> dict[str, set[str]]:
    """Por nome de função, os nomes que ela chama passando um parâmetro dela na posição (todas as de mesmo nome)."""
    chamadas: dict[str, set[str]] = {}
    for arvore in arvores.values():
        for no in nos_da_arvore(arvore):
            if not isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            parametros = _parametros(no)
            chamadas.setdefault(no.name, set()).update(
                nome for filho in ast.walk(no)
                if isinstance(filho, ast.Call) and (nome := _nome_chamado(filho)) is not None
                and any(isinstance(arg, ast.Name) and arg.id in parametros for arg in filho.args)
            )
    return chamadas


def classificadores(arvores: Mapping[str, ast.Module]) -> frozenset[str]:
    """:data:`CLASSIFICADORES` e as funções que chamam uma delas com um parâmetro, até o ponto fixo."""
    chamadas = _chamadas_com_parametro(arvores)
    nomes = set(CLASSIFICADORES)
    mudou = True
    while mudou:
        novos = {nome for nome, chamados in chamadas.items() if nome not in nomes and chamados & nomes}
        nomes |= novos
        mudou = bool(novos)
    return frozenset(nomes)


@functools.cache
def _classificadores_do_pacote() -> frozenset[str]:
    """:func:`classificadores` do pacote, calculado uma vez para os dois gates."""
    return classificadores(arvores_do_pacote())


def _handlers(arvore: ast.Module) -> Iterator[tuple[str, ast.ExceptHandler]]:
    for escopo, no, _funcao in nos_com_escopo(arvore):
        if isinstance(no, ast.ExceptHandler):
            yield escopo, no


def _classifica(handler: ast.ExceptHandler, nomes: frozenset[str]) -> bool:
    corpo = ast.Module(body=handler.body, type_ignores=[])
    return handler.name is not None and _chama_com(corpo, nomes, {handler.name})


def pontos_que_classificam(arvores: Mapping[str, ast.Module], nomes: frozenset[str] | None = None) -> set[str]:
    """``"<módulo>:<função>"`` de cada ``except`` que chama a classificação com a exceção capturada."""
    nomes = classificadores(arvores) if nomes is None else nomes
    return {
        f"{modulo}:{escopo}" for modulo, arvore in arvores.items()
        for escopo, handler in _handlers(arvore) if _classifica(handler, nomes)
    }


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


def largos_sem_classificacao(
    arvores: Mapping[str, ast.Module],
    namespaces: Mapping[str, Mapping[str, Any]],
    nomes: frozenset[str] | None = None,
) -> set[str]:
    """``"<módulo>:<função>"`` de cada ``except`` largo que não repassa sempre nem classifica."""
    nomes = classificadores(arvores) if nomes is None else nomes
    achados = set()
    for modulo, arvore in arvores.items():
        for escopo, handler in _handlers(arvore):
            largo = any(tipo in LARGOS for tipo in _capturados(handler, namespaces[modulo]))
            if largo and not _repassa_sempre(handler) and not _classifica(handler, nomes):
                achados.add(f"{modulo}:{escopo}")
    return achados


def _namespace(modulo: str) -> dict[str, Any]:
    return vars(importlib.import_module("juscraper." + modulo.removesuffix(".py").replace("/", ".")))


def test_todo_ponto_que_classifica_esta_no_contrato():
    """O ``except`` que classifica entra em :data:`PONTOS` com um harness; a entrada sem ``except`` sai."""
    no_codigo = pontos_que_classificam(arvores_do_pacote(), _classificadores_do_pacote())
    assert sorted(no_codigo - set(PONTOS)) == [], "ponto sem harness"
    assert sorted(set(PONTOS) - no_codigo) == [], "harness de ponto que não existe mais"


def test_except_largo_classifica_ou_repassa():
    """O ``except`` largo que não repassa sempre chama ``destino_da_falha``, ``falha_propaga`` ou ``repetir_resolve``.

    Sem isso, a tupla local (``except (ImportError, ValueError)``) ou o
    ``except Exception`` que vira linha decide o destino por conta própria, e
    as listas de cada lugar divergem (o 401 que virava linha num lote e
    propagava no outro).
    """
    arvores = arvores_do_pacote()
    namespaces = {modulo: _namespace(modulo) for modulo in arvores}
    achados = largos_sem_classificacao(arvores, namespaces, _classificadores_do_pacote())
    assert sorted(achados - set(EXCECOES_JUSTIFICADAS)) == []
    assert sorted(set(EXCECOES_JUSTIFICADAS) - achados) == [], "exceção justificada que não existe mais"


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
'''
    arvores = {"x.py": ast.parse(codigo)}
    namespace = {"requests": requests, "__builtins__": __builtins__}
    reprovados = {"x.py:tupla_local", "x.py:vira_linha", "x.py:traduz"}
    assert largos_sem_classificacao(arvores, {"x.py": namespace}) == reprovados
    assert pontos_que_classificam(arvores) == {"x.py:filtra"}


# ---------------------------------------------------------------------------
# O except estreito que engole a coleta parcial ou a página inesperada
# ---------------------------------------------------------------------------

ENGOLIDOS: tuple[type[BaseException], ...] = (ColetaParcialError, PaginaInesperadaError)
"""As falhas que herdam de uma base estreita: ``RuntimeError`` (as duas) e ``ValueError`` (a página)."""

ENGOLE_JUSTIFICADO: dict[str, str] = {
    "aggregators/_pdpj_sso/cache.py:carregar_credencial_cache": (
        "lê o JSON do cache de credencial; o código chamado só monta o caminho"
    ),
    "courts/_esaj/cjpg_download.py:_conferida": (
        "a página recusada, PaginaInesperadaError inclusive, vira a marca que o parse leva ao ColetaParcialError"
    ),
    "courts/stf/_checkpoint.py:Checkpoint._open": "lê o manifesto da pasta; não pede página",
    "courts/stm/schemas.py:InputListarSessoesSTM._converter_datas": "validação de datas da entrada, antes de pedir",
}
"""``except`` estreitos que capturam uma base de :data:`ENGOLIDOS` em volta de código do pacote, com o motivo."""


def _nome_do_pacote(chamada: ast.Call) -> str | None:
    """O nome da função chamada pelo nome ou por ``self``/``cls``; ``None`` para método de outro objeto."""
    funcao = chamada.func
    if isinstance(funcao, ast.Name):
        return funcao.id
    if isinstance(funcao, ast.Attribute) and isinstance(funcao.value, ast.Name) and funcao.value.id in {"self", "cls"}:
        return funcao.attr
    return None


def _base_estreita_de_engolido(tipos: tuple[type[BaseException], ...]) -> bool:
    """Se algum tipo capturado é base de :data:`ENGOLIDOS` sem ser uma delas nem base larga (``Exception``)."""
    return any(
        issubclass(engolido, tipo) and not issubclass(tipo, engolido) and tipo not in LARGOS
        for tipo in tipos for engolido in ENGOLIDOS
    )


def estreitos_que_engolem(
    arvores: Mapping[str, ast.Module], namespaces: Mapping[str, Mapping[str, Any]], nomes: frozenset[str]
) -> set[str]:
    """``"<módulo>:<função>"`` do ``except`` estreito que pode engolir :data:`ENGOLIDOS` vindo do pacote.

    É o ``except RuntimeError`` ou ``except ValueError`` que não repassa
    sempre nem classifica, em volta de um ``try`` que chama uma função do
    pacote pelo nome (ou ``self``/``cls``): só o código do pacote levanta as
    duas. Conversões da biblioteca padrão (``int``, ``json.loads``) ficam fora.
    """
    funcoes = {
        no.name for arvore in arvores.values() for no in nos_da_arvore(arvore)
        if isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    achados = set()
    for modulo, arvore in arvores.items():
        for escopo, no, _funcao in nos_com_escopo(arvore):
            if not isinstance(no, ast.Try):
                continue
            chama = any(
                isinstance(filho, ast.Call) and _nome_do_pacote(filho) in funcoes
                for filho in ast.walk(ast.Module(body=no.body, type_ignores=[]))
            )
            for handler in no.handlers:
                engole = _base_estreita_de_engolido(_capturados(handler, namespaces[modulo]))
                if chama and engole and not _repassa_sempre(handler) and not _classifica(handler, nomes):
                    achados.add(f"{modulo}:{escopo}")
    return achados


def test_except_estreito_nao_engole_coleta_parcial_nem_pagina_inesperada():
    """O ``except RuntimeError``/``ValueError`` em volta de código do pacote classifica, repassa ou é justificado.

    ``ColetaParcialError`` herda de ``RuntimeError``, e ``PaginaInesperadaError``
    de ``ValueError`` e ``RuntimeError``: o ``except`` estreito que trata outra
    falha (a tabela ausente do TJRR) as engoliria em silêncio.
    """
    arvores = arvores_do_pacote()
    namespaces = {modulo: _namespace(modulo) for modulo in arvores}
    achados = estreitos_que_engolem(arvores, namespaces, _classificadores_do_pacote())
    assert sorted(achados - set(ENGOLE_JUSTIFICADO)) == []
    assert sorted(set(ENGOLE_JUSTIFICADO) - achados) == [], "justificativa de except que não existe mais"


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
    assert estreitos_que_engolem(arvores, {"x.py": namespace}, CLASSIFICADORES) == {"x.py:engole"}
