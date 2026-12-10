"""Chaves da retomada: a de cada item, como volta do índice, e as de janelas, partes e listas como nomes de pasta."""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Hashable
from typing import TYPE_CHECKING

from ..texto import para_ascii

if TYPE_CHECKING:
    from .conferencia import ItensDaPagina


LIMITE_DA_CHAVE = 128
"""Caracteres da chave canônica mais longa que fica como texto; a de mais caracteres vira o resumo dela."""


def chave_canonica(chave: Hashable) -> Hashable:
    """A chave de um item como ela volta do ``indice.jsonl``: inteiro e texto curto ficam; a longa vira o sha256 dela.

    A chave que não é inteiro nem texto vira texto JSON antes.

    A conferência de repetição e a retirada dos repetidos entre janelas
    comparam as chaves da página nova com as das páginas gravadas; as duas
    passam por aqui. O texto de mais de :data:`LIMITE_DA_CHAVE` caracteres
    (o documento inteiro, com a ementa, no TJPE) vira ``"sha256:<hex>"``, o
    resumo dele: o índice da pasta e as chaves lidas dele guardam 71
    caracteres por item, e não o texto. O resumo é estável entre processos (não é o
    ``hash()`` do Python) e passa por aqui igual, então a chave longa de uma
    pasta gravada antes desta regra, lida do índice, dá o mesmo resumo que a
    chave nova (:meth:`~._indice.PaginaGravada.do_registro`).
    """
    if chave is None or isinstance(chave, int):
        return chave
    texto = chave if isinstance(chave, str) else json.dumps(chave, ensure_ascii=False, sort_keys=True, default=str)
    if len(texto) <= LIMITE_DA_CHAVE:
        return texto
    return f"sha256:{hashlib.sha256(texto.encode('utf-8')).hexdigest()}"


def chaves_canonicas(lidos: ItensDaPagina | None) -> ItensDaPagina | None:
    """``(n_itens, chaves)`` com as chaves por :func:`chave_canonica`."""
    if lidos is None:
        return None
    n_itens, chaves = lidos
    return n_itens, [chave_canonica(chave) for chave in chaves]


def chave_da_janela(inicio: str | None, fim: str | None) -> str:
    """A janela de datas como nome de pasta e chave do índice: ``AAAA-MM-DD_AAAA-MM-DD``, vazio no limite aberto."""
    return f"{inicio or ''}_{fim or ''}"


def chave_da_parte(nome: str) -> str:
    """O nome de uma parte (lista do índice, meio de tramitação) como nome de pasta, em ASCII.

    Os acentos saem (``"Acórdãos"`` vira ``"Acordaos"``): o sistema de
    arquivos que grava o nome acentuado em outra forma Unicode (o HFS+ do
    Mac) devolveria, na listagem da pasta, um nome que o índice não acha. O
    que não é letra, dígito, ``.`` ou ``-`` vira ``_``; a barra separa as
    partes na chave, e não pode vir do nome.
    """
    return re.sub(r"[^A-Za-z0-9.-]+", "_", para_ascii(nome)).strip("_.") or "_"


def chaves_das_listas(nomes: list[str]) -> list[str]:
    """As chaves (:func:`chave_da_parte`) das listas de um índice, sem repetir.

    Nomes diferentes que dão a mesma chave (``"A/B"`` e ``"A_B"``) levam todos
    um sufixo tirado do nome, e não da posição: a ordem do índice pode mudar
    entre sessões, e cada lista tem de voltar à sua parte. Só o nome repetido
    igual leva a posição.
    """
    simples = [chave_da_parte(nome) for nome in nomes]
    nomes_por_chave: dict[str, set[str]] = {}
    for nome, chave in zip(nomes, simples, strict=True):
        nomes_por_chave.setdefault(chave, set()).add(nome)
    chaves: list[str] = []
    usadas: set[str] = set()
    for posicao, (nome, simples_do_nome) in enumerate(zip(nomes, simples, strict=True)):
        chave = simples_do_nome
        if len(nomes_por_chave[chave]) > 1:
            chave = f"{chave}-{hashlib.sha256(nome.encode('utf-8')).hexdigest()[:8]}"
        if chave in usadas:
            chave = f"{chave}-{posicao + 1}"
        usadas.add(chave)
        chaves.append(chave)
    return chaves
