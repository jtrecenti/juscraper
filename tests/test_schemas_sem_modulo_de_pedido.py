"""Gate: o ``schemas.py`` de um raspador não importa, do próprio pacote, módulo que faz pedido ou lê página.

O schema valida a entrada; a constante que ele confere (o teto de
``tamanho_pagina``, o default de ``max_passadas``, o piso da data) mora nele ou
num módulo leve, e o download a importa de lá. Antes, o ``_esaj/schemas.py``
importava ``cjpg_download`` e ``cjpg_passadas`` só por ``TENTATIVAS_NO_ZERO`` e
``MAX_PASSADAS``, e carregar o schema carregava o laço de páginas, o
``requests`` e o leitor de HTML; o Falcão, o STF, o STM e o TJDFT faziam o
mesmo com o ``download``/``modais`` deles.

Módulo leve é o que, fora do ``if TYPE_CHECKING``, não importa nenhum de
:data:`PESADOS` nem módulo irmão pesado. O gate olha só os imports relativos de
um ponto (o próprio pacote); ``core/`` e ``utils/`` o schema não alcança de jeito
nenhum (regra 7 de ``tests/test_grafo_de_camadas.py``).
"""
from __future__ import annotations

import ast

from tests._ast_do_pacote import arvores_do_pacote

PESADOS = (
    "requests",
    "httpx",
    "curl_cffi",
    "lxml",
    "bs4",
    "playwright",
    "websockets",
    "juscraper.core.http",
    "juscraper.core.sessao",
    "juscraper.core.html",
    "juscraper.core.download",
    "juscraper.utils.pagination",
)
"""Os módulos (e pacotes) que marcam o módulo que faz pedido, lê página ou percorre páginas."""


def _imports_de_topo(arvore: ast.Module) -> list[ast.Import | ast.ImportFrom]:
    """Os imports do módulo fora do ``if TYPE_CHECKING`` (e das funções, que importam tarde)."""
    achados: list[ast.Import | ast.ImportFrom] = []
    pendentes: list[ast.stmt] = list(arvore.body)
    while pendentes:
        no = pendentes.pop(0)
        if isinstance(no, ast.Import | ast.ImportFrom):
            achados.append(no)
        elif isinstance(no, ast.If) and "TYPE_CHECKING" not in ast.unparse(no.test):
            pendentes += no.body + no.orelse
        elif isinstance(no, ast.Try):
            pendentes += no.body + [linha for handler in no.handlers for linha in handler.body]
    return achados


def _absoluto(rel: str, no: ast.Import | ast.ImportFrom) -> list[str]:
    """Os módulos absolutos que ``no`` importa, com ``rel`` relativo a ``src/juscraper``."""
    if isinstance(no, ast.Import):
        return [alias.name for alias in no.names]
    if not no.level:
        return [no.module or ""]
    pacote = ["juscraper", *rel.removesuffix(".py").split("/")[:-1]]
    base = pacote[: len(pacote) - no.level + 1]
    if no.module:
        return [".".join([*base, no.module])]
    return [".".join([*base, alias.name]) for alias in no.names]


def _irmaos(rel: str, no: ast.Import | ast.ImportFrom) -> list[str]:
    """Os módulos do mesmo pacote que ``no`` importa (``from .x import ...`` ou ``from . import x``)."""
    if not isinstance(no, ast.ImportFrom) or no.level != 1:
        return []
    pasta = rel.rsplit("/", 1)[0]
    if no.module:
        return [f"{pasta}/{no.module.split('.')[0]}.py"]
    return [f"{pasta}/{alias.name}.py" for alias in no.names]


def _pesado(rel: str, arvores: dict[str, ast.Module], vistos: frozenset[str] = frozenset()) -> str | None:
    """O motivo de ``rel`` ser pesado (o import que o marca), ou ``None`` se ele é leve."""
    arvore = arvores.get(rel)
    if arvore is None or rel in vistos:
        return None
    for no in _imports_de_topo(arvore):
        for modulo in _absoluto(rel, no):
            if any(modulo == pesado or modulo.startswith(f"{pesado}.") for pesado in PESADOS):
                return f"{rel}:{no.lineno} importa {modulo}"
        for irmao in _irmaos(rel, no):
            if (motivo := _pesado(irmao, arvores, vistos | {rel})) is not None:
                return motivo
    return None


def _violacoes(arvores: dict[str, ast.Module]) -> list[str]:
    violacoes = []
    for rel, arvore in arvores.items():
        if not rel.endswith("/schemas.py") or rel.split("/")[0] not in {"courts", "aggregators"}:
            continue
        for no in _imports_de_topo(arvore):
            for irmao in _irmaos(rel, no):
                if irmao.endswith("/schemas.py"):
                    continue
                if (motivo := _pesado(irmao, arvores, frozenset({rel}))) is not None:
                    violacoes.append(f"{rel}:{no.lineno} importa {irmao} ({motivo})")
    return violacoes


def test_schema_nao_importa_modulo_de_pedido_do_proprio_pacote():
    violacoes = _violacoes(arvores_do_pacote())
    assert not violacoes, (
        "O schema importa módulo que faz pedido ou lê página; mova a constante para o schema (ou para um "
        "módulo leve) e importe-a de lá no download:\n" + "\n".join(violacoes)
    )


def test_gate_acha_o_modulo_pesado_por_irmao_e_ignora_o_type_checking():
    arvores = {
        "courts/x/schemas.py": ast.parse("from .download import LIMITE\nfrom .constantes import PISO\n"),
        "courts/x/download.py": ast.parse("from .parse import ler\nLIMITE = 1\n"),
        "courts/x/parse.py": ast.parse("from ...core.html import parse_html\n"),
        "courts/x/constantes.py": ast.parse(
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import requests\nPISO = 2\n"
        ),
    }
    assert _violacoes(arvores) == [
        "courts/x/schemas.py:1 importa courts/x/download.py (courts/x/parse.py:1 importa juscraper.core.html)"
    ]
