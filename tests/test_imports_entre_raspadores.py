"""Nenhum raspador importa nome privado de outra família ou de outro tribunal.

Unidade é um diretório de ``courts/`` ou de ``aggregators/``: um tribunal
(``trf3``), um agregador (``jusbr``) ou uma família (``_trf``, ``_pje_api``).
Dentro da unidade, os módulos importam o que quiserem. De outra unidade, só
nomes públicos: nem ``_algo``, nem um módulo ``_algo`` dentro dela (o próprio
diretório da família, como ``_trf``, é o nome da unidade e não conta).

O nome privado é detalhe de quem o define, e o import entre unidades amarra as
duas sem que isso apareça: em 02/12/2026, o ``_pje_api`` usava o
``_check_bot_challenge`` do ``_trf``, e uma mudança nele não selecionava o TRF1
nem o TRF3 na integração. O que mais de uma unidade usa vai para ``core/`` ou
``utils/`` (ou fica público na família), conforme a regra de generalização.
"""

import ast

from tests._ast_do_pacote import arvores_do_pacote

FONTES = ("courts", "aggregators")


def _privado(nome: str) -> bool:
    return nome.startswith("_") and not nome.startswith("__")


def _modulos_importados(rel: str, no: ast.Import | ast.ImportFrom) -> list[tuple[list[str], str | None]]:
    """``(módulo absoluto, nome importado)`` de cada alvo do import; ``None`` no ``import x.y``."""
    if isinstance(no, ast.Import):
        return [(alias.name.split("."), None) for alias in no.names]
    if no.level:
        # ``rel`` é relativo a src/juscraper: courts/trf3/download.py fica no
        # pacote juscraper.courts.trf3, e cada ponto além do primeiro sobe um.
        pacote = ["juscraper", *rel.removesuffix(".py").split("/")[:-1]]
        base = pacote[: len(pacote) - no.level + 1]
        modulo = base + (no.module.split(".") if no.module else [])
    else:
        modulo = (no.module or "").split(".")
    return [(modulo, alias.name) for alias in no.names]


def _violacoes(rel: str, arvore: ast.Module) -> list[str]:
    unidade = rel.split("/")[:2]
    achadas = []
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Import | ast.ImportFrom):
            continue
        for modulo, nome in _modulos_importados(rel, no):
            if modulo[:1] != ["juscraper"] or len(modulo) < 3 or modulo[1] not in FONTES:
                continue
            if modulo[1:3] == unidade:
                continue
            privados = [parte for parte in modulo[3:] if _privado(parte)]
            if nome is not None and _privado(nome):
                privados.append(nome)
            if privados:
                achadas.append(f"{rel}:{no.lineno} importa {'.'.join(modulo)}: {', '.join(privados)}")
    return achadas


def test_raspador_nao_importa_nome_privado_de_outra_unidade():
    violacoes = [
        violacao
        for rel, arvore in arvores_do_pacote().items()
        if rel.split("/")[0] in FONTES and rel.count("/") >= 2
        for violacao in _violacoes(rel, arvore)
    ]

    assert not violacoes, (
        "Nome privado de outra família ou tribunal (mover para core/ ou utils/, ou torná-lo público na família):\n"
        + "\n".join(violacoes)
    )


def test_gate_reconhece_import_privado_relativo_e_absoluto():
    """O gate pega nome privado, módulo privado e as duas formas de import, e deixa passar o resto."""
    codigo = (
        "from .._trf.download import _check_bot_challenge\n"
        "from ..trf3._tls import montar_tls_navegador\n"
        "from juscraper.courts._esaj.parse import _parse_single_page as x\n"
        "import juscraper.aggregators.jusbr._interno\n"
        "from .._trf.download import BROWSER_HEADERS\n"
        "from ._local import _proprio\n"
        "from ...core.http import _interno_do_core\n"
        "from .. import _trf\n"
    )
    achadas = _violacoes("courts/_pje_api/download.py", ast.parse(codigo))

    assert [violacao.split(" importa ")[0] for violacao in achadas] == [
        "courts/_pje_api/download.py:1",
        "courts/_pje_api/download.py:2",
        "courts/_pje_api/download.py:3",
        "courts/_pje_api/download.py:4",
    ]
